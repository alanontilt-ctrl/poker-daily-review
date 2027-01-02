/*! Cross-Origin Isolation Service Worker for GitHub Pages (MIT)
 * Enables SharedArrayBuffer + multi-threaded WASM Rayon on static hosting
 * by injecting COOP: same-origin & COEP: require-corp headers.
 * Gracefully degrades to single-thread SIMD in environments without SW support
 * (e.g., WeChat WebView, private mode, or insecure contexts).
 */
if (typeof window === 'undefined') {
  self.addEventListener('install', () => self.skipWaiting());
  self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

  self.addEventListener('fetch', (event) => {
    const r = event.request;
    if (r.cache === 'only-if-cached' && r.mode !== 'same-origin') return;
    if (!r.url.startsWith('http://') && !r.url.startsWith('https://')) return;

    event.respondWith(
      fetch(r)
        .then((response) => {
          if (!response || response.status === 0 || response.type === 'opaque') {
            return response;
          }
          const headers = new Headers(response.headers);
          headers.set('Cross-Origin-Embedder-Policy', 'require-corp');
          headers.set('Cross-Origin-Opener-Policy', 'same-origin');
          headers.set('Cross-Origin-Resource-Policy', 'cross-origin');
          return new Response(response.body, {
            status: response.status,
            statusText: response.statusText,
            headers,
          });
        })
        .catch(() => fetch(r))
    );
  });
} else {
  (() => {
    // Already cross-origin isolated or browser has no SharedArrayBuffer/COI support
    if (window.crossOriginIsolated !== false) return;
    if (!window.isSecureContext || !('serviceWorker' in navigator)) return;

    const GUARD_KEY = 'pdr_coi_reload_at';
    const lastReloadAt = Number(sessionStorage.getItem(GUARD_KEY) || 0);
    const recentlyReloaded = Date.now() - lastReloadAt < 15000;
    if (recentlyReloaded) return;

    let reloading = false;
    const reloadOnce = () => {
      if (reloading || window.crossOriginIsolated) return;
      reloading = true;
      try {
        sessionStorage.setItem(GUARD_KEY, String(Date.now()));
      } catch (_) {}
      window.location.reload();
    };

    const swSrc =
      (document.currentScript && document.currentScript.src) ||
      new URL('coi-serviceworker.js', window.location.href).href;

    navigator.serviceWorker.addEventListener('controllerchange', reloadOnce, { once: true });

    navigator.serviceWorker
      .register(swSrc)
      .then((reg) => {
        // If SW is already active from a previous visit but not yet controlling this tab, reload once
        if (reg.active && !navigator.serviceWorker.controller) {
          reloadOnce();
        }
      })
      .catch(() => {
        // Silently degrade to single-thread SIMD solver (e.g., private mode / restricted WebView)
      });
  })();
}
