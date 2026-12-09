// GeoWatch service worker: makes the app installable, opens offline with the last data,
// and shows push notifications on the phone/desktop even when the app is closed.
const VERSION = 'gw-v1';
const SHELL = ['/', '/index.html', '/manifest.json', '/icons/icon-192.png', '/icons/badge-96.png'];
const CDN = 'https://cdnjs.cloudflare.com/';

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function networkFirst(req) {
  const cache = await caches.open(VERSION);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req, {ignoreSearch: req.mode === 'navigate'});
    if (hit) return hit;
    if (req.mode === 'navigate') return cache.match('/index.html');
    throw err;
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(VERSION);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok || res.type === 'opaque') cache.put(req, res.clone());
  return res;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.href.startsWith(CDN)) return e.respondWith(cacheFirst(req));          // pinned library versions
  if (url.origin !== location.origin) return;                                     // map tiles etc.: browser default
  if (url.pathname.startsWith('/api/runs/') && url.pathname.includes('/files/'))  // run images never change
    return e.respondWith(cacheFirst(req));
  if (url.pathname.startsWith('/api/events') || url.pathname === '/api/aois' ||
      req.mode === 'navigate' || SHELL.includes(url.pathname))
    return e.respondWith(networkFirst(req));                                      // fresh when online, last copy offline
});

self.addEventListener('push', e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = {body: e.data && e.data.text()}; }
  e.waitUntil(self.registration.showNotification(d.title || 'GeoWatch alert', {
    body: d.body || '',
    tag: d.tag || undefined,
    renotify: !!d.tag,
    requireInteraction: d.level === 'red',
    icon: '/icons/icon-192.png',
    badge: '/icons/badge-96.png',
    data: {url: d.url || '/?view=live'},
  }));
});

self.addEventListener('notificationclick', e => {
  e.notification.close();
  const target = new URL(e.notification.data?.url || '/', self.location.origin).href;
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    for (const c of list) if (new URL(c.url).origin === self.location.origin) {
      c.postMessage({type: 'open', url: target});
      return c.focus();
    }
    return clients.openWindow(target);
  }));
});
