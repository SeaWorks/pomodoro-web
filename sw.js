self.addEventListener('install', event => {
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // 当前版本不做离线缓存，只提供一个可成功注册的最小 service worker，避免浏览器持续报错。
});
