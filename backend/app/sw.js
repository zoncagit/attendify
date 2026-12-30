// Keeps the pages on the device, so that opening one doesn't wait for the
// network. Data always comes from the API. The server fills in the two
// constants, and a new version replaces everything as soon as it is deployed.
const CACHE = 'attendify-__VERSION__';
const FILES = __FILES__;

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    await cache.addAll(FILES.map((file) => new Request(file, { cache: 'no-cache' })));
    await self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((name) => name !== CACHE).map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const { origin, pathname } = new URL(event.request.url);
  const file = pathname === '/' ? '/index.html' : pathname;
  if (event.request.method !== 'GET' || origin !== self.location.origin || !FILES.includes(file)) return;
  event.respondWith((async () => (await caches.match(file, { cacheName: CACHE })) || fetch(event.request))());
});
