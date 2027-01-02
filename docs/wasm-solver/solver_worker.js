// Web Worker hosting the compiled Rust/WASM b-inary/postflop-solver engine.
// Automatically loads the 128-bit WASM SIMD build on modern mobile & desktop browsers
// (2-3x faster on Apple Silicon / ARM NEON / x86 AVX) with seamless scalar fallback.

const WASM_VER = '5';

// Minimal valid WASM module using a v128 SIMD opcode (i32x4.splat + v128.any_true)
const SIMD_TEST_BYTES = new Uint8Array([
  0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11,
]);

function supportsWasmSimd() {
  try {
    return typeof WebAssembly !== 'undefined' && WebAssembly.validate(SIMD_TEST_BYTES);
  } catch (_) {
    return false;
  }
}

let wasmReady = false;
let simdActive = false;
let solver = null;
let stopRequested = false;
let running = false;
let runSeq = 0;

async function ensureWasm() {
  if (!wasmReady) {
    const useSimd = supportsWasmSimd();
    try {
      if (useSimd) {
        const mod = await import(`./poker_wasm_solver_simd.js?v=${WASM_VER}`);
        await mod.default(new URL(`./poker_wasm_solver_simd_bg.wasm?v=${WASM_VER}`, import.meta.url));
        solver = new mod.BrowserSolver();
        simdActive = typeof mod.has_simd === 'function' ? !!mod.has_simd() : true;
        wasmReady = true;
        return;
      }
    } catch (e) {
      console.warn('[WASM Solver] SIMD build load failed, falling back to scalar:', e);
    }

    const mod = await import(`./poker_wasm_solver.js?v=${WASM_VER}`);
    await mod.default(new URL(`./poker_wasm_solver_bg.wasm?v=${WASM_VER}`, import.meta.url));
    solver = new mod.BrowserSolver();
    simdActive = false;
    wasmReady = true;
  }
}

function getNodeStateSafe(heroCards, heroPlayer, viewPlayer) {
  const raw = solver.get_node_state(
    heroCards || '',
    Number.isInteger(heroPlayer) ? heroPlayer : -1,
    Number.isInteger(viewPlayer) ? viewPlayer : -1
  );
  return JSON.parse(raw);
}

// Check exploitability sparsely (especially for raked Flop trees where each check = 4 tree traversals)
function shouldCheckExploitability(iter, maxIters, street) {
  if (iter >= maxIters) return true;
  if (street === 'flop') {
    return iter === 8 || iter === 16 || iter === 28 || iter === 40 || iter === 56 || (iter > 56 && iter % 16 === 0);
  }
  return iter % 20 === 0;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  const cmd = msg.type;

  if (cmd === 'stop') {
    stopRequested = true;
    return;
  }

  try {
    await ensureWasm();

    if (cmd === 'solve') {
      stopRequested = true;
      const mySeq = ++runSeq;
      if (running) {
        await new Promise((r) => setTimeout(r, 20));
      }
      if (mySeq !== runSeq) return;

      stopRequested = false;
      running = true;

      const config = msg.config || {};
      const heroCards = msg.heroCards || '';
      const heroPlayer = Number.isInteger(msg.heroPlayer) ? msg.heroPlayer : -1;
      const targetExplPct = Number(msg.targetExplPct) > 0 ? Number(msg.targetExplPct) : 0.5;
      const maxIters = Math.max(10, Math.min(1000, Number(msg.maxIters) || 120));
      const street = String(config.street || 'flop').toLowerCase();
      // Flop chunks of 4 keep stop button snappy while skipping 75% of raked exploitability checks
      const batchSize = street === 'river' ? 20 : street === 'turn' ? 10 : 4;

      const t0 = performance.now();
      const initInfo = JSON.parse(solver.init_game(JSON.stringify(config)));
      initInfo.simd = simdActive;
      self.postMessage({
        type: 'inited',
        seq: mySeq,
        info: initInfo,
        elapsedMs: Math.round(performance.now() - t0),
      });

      // Emit initial root state preview right away (also warms root equity cache once)
      self.postMessage({
        type: 'node',
        seq: mySeq,
        state: getNodeStateSafe(heroCards, heroPlayer, -1),
      });

      let lastIter = 0;
      let lastExplPct = null;
      let lastPreviewAt = performance.now();

      const stepLoop = () => {
        if (mySeq !== runSeq) {
          running = false;
          return;
        }
        try {
          const converged = lastExplPct != null && lastIter >= 8 && lastExplPct <= targetExplPct;
          if (stopRequested || lastIter >= maxIters || converged) {
            const finInfo = JSON.parse(solver.finalize_game());
            const elapsedMs = Math.round(performance.now() - t0);
            const finalState = getNodeStateSafe(heroCards, heroPlayer, -1);
            const finalExpl =
              finInfo && typeof finInfo.exploitability_pct === 'number'
                ? finInfo.exploitability_pct
                : lastExplPct || 0;
            running = false;
            self.postMessage({
              type: 'done',
              seq: mySeq,
              iteration: lastIter,
              exploitability_pct: finalExpl,
              stoppedByUser: stopRequested,
              simd: simdActive,
              elapsedMs,
            });
            self.postMessage({ type: 'node', seq: mySeq, state: finalState });
            return;
          }

          const remaining = maxIters - lastIter;
          const stepN = Math.min(batchSize, remaining);
          const nextIter = lastIter + stepN;
          const checkExpl = shouldCheckExploitability(nextIter, maxIters, street);
          const st = JSON.parse(solver.step_fast(stepN, checkExpl));
          lastIter = st.iteration;
          if (typeof st.exploitability_pct === 'number') {
            lastExplPct = st.exploitability_pct;
          }

          const now = performance.now();
          self.postMessage({
            type: 'progress',
            seq: mySeq,
            iteration: lastIter,
            maxIters,
            exploitability_pct: lastExplPct,
            targetExplPct,
            simd: simdActive,
            elapsedMs: Math.round(now - t0),
          });

          // Stream live matrix updates ~every 900ms (root equity is now cached, <1ms!)
          if (now - lastPreviewAt >= 900) {
            lastPreviewAt = now;
            self.postMessage({
              type: 'node',
              seq: mySeq,
              state: getNodeStateSafe(heroCards, heroPlayer, -1),
            });
          }

          setTimeout(stepLoop, 0);
        } catch (err) {
          running = false;
          self.postMessage({
            type: 'error',
            seq: mySeq,
            message: err instanceof Error ? err.message : String(err),
          });
        }
      };

      setTimeout(stepLoop, 0);
      return;
    }

    if (cmd === 'play') {
      solver.play_action(Number(msg.actionIdx));
      self.postMessage({
        type: 'node',
        seq: runSeq,
        state: getNodeStateSafe(msg.heroCards, msg.heroPlayer, msg.viewPlayer),
      });
      return;
    }

    if (cmd === 'back') {
      solver.step_back();
      self.postMessage({
        type: 'node',
        seq: runSeq,
        state: getNodeStateSafe(msg.heroCards, msg.heroPlayer, msg.viewPlayer),
      });
      return;
    }

    if (cmd === 'root') {
      solver.reset_to_root();
      self.postMessage({
        type: 'node',
        seq: runSeq,
        state: getNodeStateSafe(msg.heroCards, msg.heroPlayer, msg.viewPlayer),
      });
      return;
    }

    if (cmd === 'refresh') {
      self.postMessage({
        type: 'node',
        seq: runSeq,
        state: getNodeStateSafe(msg.heroCards, msg.heroPlayer, msg.viewPlayer),
      });
      return;
    }
  } catch (err) {
    running = false;
    self.postMessage({
      type: 'error',
      seq: runSeq,
      message: err instanceof Error ? err.message : String(err),
    });
  }
};
