// Solo guarda la página de aviso sin conexión. Ningún dato de las personas queda en el dispositivo.
const CAJA = 'talento-v16';
const FIJOS = ['/static/sin-conexion.html', '/static/estilo.css', '/static/logo.svg'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CAJA).then(c => c.addAll(FIJOS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CAJA).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).catch(() => caches.match('/static/sin-conexion.html')));
  } else if (new URL(e.request.url).pathname === '/static/estilo.css' || new URL(e.request.url).pathname === '/static/logo.svg') {
    e.respondWith(fetch(e.request).catch(() => caches.match(new URL(e.request.url).pathname)));
  }
});
