// Keeps the app's own files, so it opens with no signal. The newest wins when online.
// The weather itself is kept by app.js, not here.
const CACHE = 'weather-pro-__VERSION__';
const SHELL = ['./', 'app.js', 'main.js', 'map.js', 'words.js', 'icons.js', 'leaflet.js', 'leaflet.css',
  'manifest.webmanifest', 'icon-192.png', 'icon-180.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith('weather-pro-') && name !== CACHE) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || !url.href.startsWith(self.registration.scope)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const kept = () => cache.match(event.request, { ignoreSearch: true });
    try {
      // A weak signal can hang for a minute, so do not wait long when a copy is here.
      const signal = (await kept()) ? AbortSignal.timeout(4000) : undefined;
      const answer = await fetch(event.request.url, { signal, cache: 'no-cache' });
      if (answer.ok && !url.search) await cache.put(event.request.url, answer.clone());
      return answer;
    } catch (error) {
      const copy = await kept();
      if (copy) return copy;
      throw error;
    }
  })());
});
