// ShopCut service worker – caches the app shell so the PWA opens offline.
// Videos are cached on first play (network first, cache fallback).
const CACHE = 'shopcut-v4';
const SHELL = ['./', './index.html', './editor/index.html', './editor/edits.json', './manifest.webmanifest',
  './icons/icon-192.png', './icons/icon-512.png',
  './a/dm-sans-latin-400-normal.woff2', './a/dm-sans-latin-500-normal.woff2', './a/dm-sans-latin-700-normal.woff2'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || e.request.headers.get('range')) return; // let the browser stream videos
  e.respondWith(fetch(e.request).then(r => {
    const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r;
  }).catch(() => caches.match(e.request)));
});
