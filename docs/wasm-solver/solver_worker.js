// Web Worker hosting the compiled Rust/WASM b-inary/postflop-solver engine.
// Runs DCFR iterations off the main thread so the page stays 100% responsive.

import init, { BrowserSolver } from './poker_wasm_solver.js?v=3';

let wasmReady = false;
let solver = null;
let stopRequested = false;
let running = false;
let runSeq = 0;

async function ensureWasm() {
  if (!wasmReady) {
    await init(new URL('./poker_wasm_solver_bg.wasm?v=3', import.meta.url));
    wasmReady = true;
  }
  if (!solver) {
    solver = new BrowserSolver();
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
      // Cancel any prior loop
      stopRequested = true;
      const mySeq = ++runSeq;
      // Yield once so any running loop sees stopRequested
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
      const batchSize = street === 'river' ? 20 : street === 'turn' ? 10 : 4;

      const t0 = performance.now();
      const initInfo = JSON.parse(solver.init_game(JSON.stringify(config)));
      self.postMessage({
        type: 'inited',
        seq: mySeq,
        info: initInfo,
        elapsedMs: Math.round(performance.now() - t0),
      });

      // Emit initial root state preview right away
      self.postMessage({
        type: 'node',
        seq: mySeq,
        state: getNodeStateSafe(heroCards, heroPlayer, -1),
      });

      let lastIter = 0;
      let lastExplPct = initInfo.initial_exploitability_pct;
      let lastPreviewAt = performance.now();

      const stepLoop = () => {
        if (mySeq !== runSeq) {
          running = false;
          return;
        }
        try {
          if (stopRequested || lastIter >= maxIters || (lastIter >= 8 && lastExplPct <= targetExplPct)) {
            solver.finalize_game();
            const elapsedMs = Math.round(performance.now() - t0);
            const finalState = getNodeStateSafe(heroCards, heroPlayer, -1);
            running = false;
            self.postMessage({
              type: 'done',
              seq: mySeq,
              iteration: lastIter,
              exploitability_pct: lastExplPct,
              stoppedByUser: stopRequested,
              elapsedMs,
            });
            self.postMessage({ type: 'node', seq: mySeq, state: finalState });
            return;
          }

          const remaining = maxIters - lastIter;
          const stepN = Math.min(batchSize, remaining);
          const st = JSON.parse(solver.step(stepN));
          lastIter = st.iteration;
          lastExplPct = st.exploitability_pct;

          const now = performance.now();
          self.postMessage({
            type: 'progress',
            seq: mySeq,
            iteration: lastIter,
            maxIters,
            exploitability_pct: lastExplPct,
            targetExplPct,
            elapsedMs: Math.round(now - t0),
          });

          // Stream live matrix updates ~every 700ms so user watches convergence live
          if (now - lastPreviewAt >= 700) {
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
