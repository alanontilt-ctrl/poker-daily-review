// Web Worker hosting the compiled Rust/WASM b-inary/postflop-solver engine.
// 3-Tier Auto-Acceleration:
//   1) Multi-Thread Rayon + 128-bit SIMD (requires crossOriginIsolated + SharedArrayBuffer)
//   2) Single-Thread 128-bit SIMD (automatic fallback for non-COI / WeChat WebView)
//   3) Scalar fallback (legacy browsers without WASM SIMD)

const WASM_VER = '14';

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

function supportsWasmThreads() {
  try {
    if (self.crossOriginIsolated !== true) return false;
    if (typeof SharedArrayBuffer === 'undefined' || typeof Atomics === 'undefined') return false;
    if (!supportsWasmSimd()) return false;
    const hw = Number(navigator.hardwareConcurrency || 1);
    if (hw < 2) return false;
    const mem = new WebAssembly.Memory({ initial: 1, maximum: 1, shared: true });
    return mem.buffer instanceof SharedArrayBuffer;
  } catch (_) {
    return false;
  }
}

function withTimeout(promise, ms, errMsg) {
  let timer = null;
  return Promise.race([
    promise.finally(() => {
      if (timer) clearTimeout(timer);
    }),
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(errMsg)), ms);
    }),
  ]);
}

let wasmReady = false;
let simdActive = false;
let threadsActive = 1;
let solver = null;
let stopRequested = false;
let running = false;
let runSeq = 0;

async function ensureWasm(isMobileHint) {
  if (wasmReady) return;

  // Tier 1: Multi-Thread Rayon + 128-bit SIMD
  if (supportsWasmThreads()) {
    try {
      const hw = Number(navigator.hardwareConcurrency || 4);
      const maxThreads = isMobileHint ? 4 : 8;
      const targetThreads = Math.max(2, Math.min(maxThreads, hw));
      const mod = await import(`./mt/poker_wasm_solver_mt.js?v=${WASM_VER}`);
      await mod.default({
        module_or_path: new URL(`./mt/poker_wasm_solver_mt_bg.wasm?v=${WASM_VER}`, import.meta.url),
      });
      if (typeof mod.initThreadPool === 'function') {
        await withTimeout(
          mod.initThreadPool(targetThreads),
          8000,
          'WASM multi-thread pool init timed out'
        );
      }
      solver = new mod.BrowserSolver();
      simdActive = typeof mod.has_simd === 'function' ? !!mod.has_simd() : true;
      threadsActive = typeof mod.has_threads === 'function' && mod.has_threads() ? targetThreads : 1;
      wasmReady = true;
      return;
    } catch (e) {
      console.warn('[WASM Solver] Multi-thread SIMD init failed, falling back to single-thread SIMD:', e);
    }
  }

  // Tier 2: Single-Thread 128-bit SIMD
  if (supportsWasmSimd()) {
    try {
      const mod = await import(`./poker_wasm_solver_simd.js?v=${WASM_VER}`);
      await mod.default({
        module_or_path: new URL(`./poker_wasm_solver_simd_bg.wasm?v=${WASM_VER}`, import.meta.url),
      });
      solver = new mod.BrowserSolver();
      simdActive = typeof mod.has_simd === 'function' ? !!mod.has_simd() : true;
      threadsActive = 1;
      wasmReady = true;
      return;
    } catch (e) {
      console.warn('[WASM Solver] SIMD build load failed, falling back to scalar:', e);
    }
  }

  // Tier 3: Scalar fallback
  const mod = await import(`./poker_wasm_solver.js?v=${WASM_VER}`);
  await mod.default({
    module_or_path: new URL(`./poker_wasm_solver_bg.wasm?v=${WASM_VER}`, import.meta.url),
  });
  solver = new mod.BrowserSolver();
  simdActive = false;
  threadsActive = 1;
  wasmReady = true;
}

function getNodeStateSafe(heroCards, heroPlayer, viewPlayer) {
  const raw = solver.get_node_state(
    heroCards || '',
    Number.isInteger(heroPlayer) ? heroPlayer : -1,
    Number.isInteger(viewPlayer) ? viewPlayer : -1
  );
  return JSON.parse(raw);
}

function nextCheckIter(street, prevCheck) {
  if (street === 'flop') {
    const stops = [8, 16, 28, 40, 56, 72, 88, 96];
    for (let i = 0; i < stops.length; i++) {
      if (stops[i] > prevCheck) return stops[i];
    }
    return prevCheck + 16;
  }
  return prevCheck + 20;
}

function runDcfrLoop({ mySeq, street, heroCards, heroPlayer, targetExplPct, maxIters, t0, isExploitResolve, returnHistory }) {
  const batchSize = street === 'river' ? 20 : street === 'turn' ? 10 : 4;
  let lastIter = 0;
  let nextCheck = nextCheckIter(street, 0);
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
        if (Array.isArray(returnHistory) && returnHistory.length > 0) {
          try {
            solver.jump_to_history(JSON.stringify(returnHistory));
          } catch (_) {
            solver.reset_to_root();
          }
        }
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
          isExploitResolve: !!isExploitResolve,
          hasLocks: !!(finInfo && finInfo.has_locks),
          simd: simdActive,
          threads: threadsActive,
          elapsedMs,
        });
        self.postMessage({ type: 'node', seq: mySeq, state: finalState });
        return;
      }

      const remaining = maxIters - lastIter;
      const stepN = Math.min(batchSize, remaining);
      const nextIter = lastIter + stepN;
      const checkExpl = nextIter >= maxIters || nextIter >= nextCheck;
      while (nextIter >= nextCheck) {
        nextCheck = nextCheckIter(street, nextCheck);
      }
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
        isExploitResolve: !!isExploitResolve,
        simd: simdActive,
        threads: threadsActive,
        elapsedMs: Math.round(now - t0),
      });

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
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  const cmd = msg.type;

  if (cmd === 'stop') {
    stopRequested = true;
    return;
  }

  try {
    await ensureWasm(!!msg.isMobile);

    if (cmd === 'solve') {
      stopRequested = true;
      const mySeq = ++runSeq;
      if (running) await new Promise((r) => setTimeout(r, 20));
      if (mySeq !== runSeq) return;

      stopRequested = false;
      running = true;

      const config = msg.config || {};
      const heroCards = msg.heroCards || '';
      const heroPlayer = Number.isInteger(msg.heroPlayer) ? msg.heroPlayer : -1;
      const targetExplPct = Number(msg.targetExplPct) > 0 ? Number(msg.targetExplPct) : 0.5;
      const maxIters = Math.max(10, Math.min(1000, Number(msg.maxIters) || 120));
      const street = String(config.street || 'flop').toLowerCase();

      const t0 = performance.now();
      const initInfo = JSON.parse(solver.init_game(JSON.stringify(config)));
      initInfo.simd = simdActive;
      initInfo.threads = initInfo.threads > 1 ? initInfo.threads : threadsActive;
      threadsActive = initInfo.threads;
      self.postMessage({
        type: 'inited',
        seq: mySeq,
        info: initInfo,
        elapsedMs: Math.round(performance.now() - t0),
      });

      self.postMessage({
        type: 'node',
        seq: mySeq,
        state: getNodeStateSafe(heroCards, heroPlayer, -1),
      });

      runDcfrLoop({
        mySeq,
        street,
        heroCards,
        heroPlayer,
        targetExplPct,
        maxIters,
        t0,
        isExploitResolve: false,
        returnHistory: null,
      });
      return;
    }

    if (cmd === 'preview_lock') {
      const preview = JSON.parse(
        solver.preview_lock_preset(msg.presetKey || 'existing_or_gto', msg.customJson || '')
      );
      self.postMessage({ type: 'lock_preview', seq: runSeq, preview });
      return;
    }

    if (cmd === 'paint_lock') {
      const preview = JSON.parse(
        solver.paint_lock_hand(Number(msg.handIdx), JSON.stringify(msg.actionFreqs))
      );
      self.postMessage({ type: 'lock_preview', seq: runSeq, preview });
      return;
    }

    if (cmd === 'commit_lock_resolve' || cmd === 'remove_lock_resolve' || cmd === 'clear_locks_resolve') {
      stopRequested = true;
      const mySeq = ++runSeq;
      if (running) await new Promise((r) => setTimeout(r, 20));
      if (mySeq !== runSeq) return;

      stopRequested = false;
      running = true;
      const t0 = performance.now();

      let lockRes;
      if (cmd === 'commit_lock_resolve') {
        lockRes = JSON.parse(solver.commit_lock_and_reset(msg.label || '自定义锁定'));
      } else if (cmd === 'remove_lock_resolve') {
        lockRes = JSON.parse(solver.remove_lock_and_reset(Number(msg.lockIdx)));
      } else {
        lockRes = JSON.parse(solver.clear_all_locks_and_reset());
      }

      self.postMessage({
        type: 'lock_resolving',
        seq: mySeq,
        info: lockRes,
        simd: simdActive,
        threads: threadsActive,
      });

      const street = String(msg.street || 'flop').toLowerCase();
      const targetExplPct = Number(msg.targetExplPct) > 0 ? Number(msg.targetExplPct) : 0.6;
      const maxIters = Math.max(16, Math.min(300, Number(msg.maxIters) || (street === 'flop' ? 64 : 100)));

      runDcfrLoop({
        mySeq,
        street,
        heroCards: msg.heroCards || '',
        heroPlayer: Number.isInteger(msg.heroPlayer) ? msg.heroPlayer : -1,
        targetExplPct,
        maxIters,
        t0,
        isExploitResolve: !!(lockRes && lockRes.has_locks),
        returnHistory: Array.isArray(msg.returnHistory) ? msg.returnHistory : null,
      });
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

    if (cmd === 'jump_history') {
      solver.jump_to_history(JSON.stringify(msg.history || []));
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
