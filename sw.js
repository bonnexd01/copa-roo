// Copa Roo: guarda o app e os dados no aparelho para abrir rápido (o mapa de fundo continua vindo da rede).
const VERSAO = 'copa-roo-2026-12-01b';
const ARQUIVOS = ['./', 'index.html', 'app.js', 'manifest.webmanifest', 'icones/icone-192.png', 'icones/icone-512.png',
  'data/resumo.json', 'data/bairros.geojson', 'data/espacos_verdes.geojson', 'data/rios.geojson', 'data/arvores.json', 'data/cobertura.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(VERSAO).then(c => c.addAll(ARQUIVOS)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSAO).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin) return;                       // mapa de fundo e bibliotecas: direto da rede
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
});
