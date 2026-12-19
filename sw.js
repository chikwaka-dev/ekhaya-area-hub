/* eKhaya Area Hub service worker: keeps the app and its data files for offline use. */
const CACHE = 'ekhaya-area-hub-v10';
const SHELL = ['./', './index.html', './manifest.webmanifest', './icon.svg', './areas.json', './reference.json'];

self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).catch(() => {})); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== CACHE).map(x => caches.delete(x)))));
  self.clients.claim();
});

// Same-site files only. Live data from other services is stored by the app itself.
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin || e.request.method !== 'GET') return;
  const key = u.origin + u.pathname; // ignore ?t= so the newest copy is always the one kept
  e.respondWith(
    fetch(e.request).then(r => {
      if (r.ok) { const c = r.clone(); caches.open(CACHE).then(x => x.put(key, c)); }
      return r;
    }).catch(() => caches.match(key).then(m => m || caches.match('./index.html')))
  );
});

// On phones that allow it (Chrome on Android, app installed), refresh the hub's data files in the background.
self.addEventListener('periodicsync', e => {
  if (e.tag !== 'area-data') return;
  e.waitUntil((async () => {
    const c = await caches.open(CACHE);
    try {
      const idx = await (await fetch('./data/index.json', { cache: 'no-store' })).json();
      for (const a of [...(idx.areas || []), { id: 'markets' }]) {
        const url = new URL('./data/' + a.id + '.json', location.href).href;
        const r = await fetch(url, { cache: 'no-store' });
        if (r.ok) await c.put(url, r);
      }
    } catch {}
  })());
});
