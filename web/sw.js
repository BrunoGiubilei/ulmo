/* Service worker do Ulmo.
 * O servidor injeta a versão no marcador abaixo (hash dos arquivos da
 * interface): quando algo muda, o cache antigo é descartado.
 */
const VERSAO = '__VERSAO__';
const CACHE = 'ulmo-' + VERSAO;
const SHELL = [
  '/',
  '/estilo.css',
  '/app.js',
  '/manifest.webmanifest',
  '/icones/icone-192.png',
  '/icones/icone-512.png',
];

self.addEventListener('install', (evento) => {
  evento.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)));
});

self.addEventListener('activate', (evento) => {
  evento.waitUntil(
    caches.keys()
      .then((chaves) => Promise.all(
        chaves.filter((k) => k !== CACHE && k.startsWith('ulmo-')).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()));
});

self.addEventListener('message', (evento) => {
  if (evento.data && evento.data.tipo === 'PULAR') self.skipWaiting();
});

self.addEventListener('fetch', (evento) => {
  const url = new URL(evento.request.url);
  if (evento.request.method !== 'GET' || url.origin !== location.origin) return;
  // dados do radar e da API sempre vêm da rede
  if (url.pathname.startsWith('/api/') || url.pathname.startsWith('/img/')) return;

  if (evento.request.mode === 'navigate') {
    evento.respondWith(fetch(evento.request).catch(() => caches.match('/')));
    return;
  }
  // rede primeiro (assim uma alteração no projeto aparece no próximo recarregamento),
  // com o cache como reserva quando offline
  evento.respondWith(
    fetch(evento.request)
      .then((resposta) => {
        const copia = resposta.clone();
        caches.open(CACHE).then((cache) => cache.put(evento.request, copia));
        return resposta;
      })
      .catch(() => caches.match(evento.request)));
});

self.addEventListener('notificationclick', (evento) => {
  evento.notification.close();
  evento.waitUntil(
    self.clients.matchAll({ type: 'window' }).then((janelas) => (
      janelas.length ? janelas[0].focus() : self.clients.openWindow('/'))));
});
