/* Keeps a copy of the page's own files, so the installed app opens even while the computer is away and can say so.
   The network is asked first: a newer Lighthouse shows its newer page at once. Nothing under /api/ is ever kept.
   A browser only runs this over https or on the computer itself. */
'use strict';
var CACHE = 'lighthouse-page';
var FILES = ['/', '/web/remote.css', '/web/remote.js', '/web/sliders.js', '/web/manifest.webmanifest', '/web/icon-192.png'];

self.addEventListener('install', function (ev) {
  ev.waitUntil(caches.open(CACHE).then(function (c) { return c.addAll(FILES); }).then(function () { return self.skipWaiting(); }));
});
self.addEventListener('activate', function (ev) { ev.waitUntil(self.clients.claim()); });
self.addEventListener('fetch', function (ev) {
  var url = new URL(ev.request.url);
  if (ev.request.method !== 'GET' || url.origin !== self.location.origin || FILES.indexOf(url.pathname) < 0) { return; }
  ev.respondWith(fetch(ev.request).then(function (res) {
    if (res.ok) { var copy = res.clone(); caches.open(CACHE).then(function (c) { c.put(url.pathname, copy); }); }
    return res;
  }).catch(function () { return caches.match(url.pathname); }));
});
