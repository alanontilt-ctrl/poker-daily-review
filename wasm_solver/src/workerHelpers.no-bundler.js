/*
 * Copyright 2022 Google Inc. All Rights Reserved.
 * Licensed under the Apache License, Version 2.0 (Apache-2.0)
 * Bundlerless ES-module worker bootstrap for Rayon WASM thread pool.
 */

function waitForMsgType(target, type) {
  return new Promise((resolve) => {
    target.addEventListener('message', function onMsg({ data }) {
      if (data?.type !== type) return;
      target.removeEventListener('message', onMsg);
      resolve(data);
    });
  });
}

if (name === 'wasm_bindgen_worker') {
  waitForMsgType(self, 'wasm_bindgen_worker_init').then(async (data) => {
    const pkg = await import(data.mainJS);
    await pkg.initSync(data.init);
    postMessage({ type: 'wasm_bindgen_worker_ready' });
    pkg.wbg_rayon_start_worker(data.receiver);
  });
}

// Retain worker references to prevent Firefox GC (Mozilla bug #1702191)
const _rayonWorkers = [];

export async function startWorkers(module, memory, builder) {
  const workerInit = {
    type: 'wasm_bindgen_worker_init',
    init: { module, memory },
    receiver: builder.receiver(),
    mainJS: builder.mainJS(),
  };

  const scriptBlob = await fetch(import.meta.url).then((r) => r.blob());
  const url = URL.createObjectURL(scriptBlob);

  try {
    const spawned = await Promise.all(
      Array.from({ length: builder.numThreads() }, async () => {
        const worker = new Worker(url, {
          type: 'module',
          name: 'wasm_bindgen_worker',
        });
        worker.postMessage(workerInit);
        await waitForMsgType(worker, 'wasm_bindgen_worker_ready');
        return worker;
      })
    );
    _rayonWorkers.push(...spawned);
  } finally {
    URL.revokeObjectURL(url);
  }
  builder.build();
}
