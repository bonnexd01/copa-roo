/* Copa Roo — o dossel de Rondonópolis.
   Dados: dossel Meta/WRI 1 m (Tolan et al. 2024), copas segmentadas (LIS Pro 3D Forestry ALS adaptado),
   bairros/parques/rios do OpenStreetMap. Tudo é calculado no aparelho; a localização não sai do celular. */
(async () => {
const $ = s => document.querySelector(s);
const fmt = (v, d = 0) => Number(v).toLocaleString('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d });
const LAT0 = -16.47, LON0 = -54.64, KX = 111320 * Math.cos(LAT0 * Math.PI / 180), KY = 110540;
const xy = (lon, lat) => [(lon - LON0) * KX, (lat - LAT0) * KY];            // metros locais (precisão de sobra na cidade)

// ---------- dados ----------
const [resumo, bairros, espacos, rios, arvores] = await Promise.all(
  ['resumo.json', 'bairros.geojson', 'espacos_verdes.geojson', 'rios.geojson', 'arvores.json'].map(f => fetch('data/' + f).then(r => r.json())));
const IMG = resumo.imagem;

// polígonos em metros locais + caixa, para "em qual espaço verde estou" e "qual o mais próximo"
function prep(fc) {
  return fc.features.map((f, i) => {
    const polys = f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates;
    const P = polys.map(p => p.map(r => r.map(([lo, la]) => xy(lo, la))));
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const p of P) for (const [x, y] of p[0]) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    return { i, p: f.properties, P, cx: 0, bb: [x0, y0, x1, y1] };
  });
}
const B = prep(bairros), EV = prep(espacos);
function dentroAnel(x, y, r) {
  let d = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const [xi, yi] = r[i], [xj, yj] = r[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) d = !d;
  }
  return d;
}
const dentro = (o, x, y) => x >= o.bb[0] && x <= o.bb[2] && y >= o.bb[1] && y <= o.bb[3] &&
  o.P.some(p => dentroAnel(x, y, p[0]) && !p.slice(1).some(b => dentroAnel(x, y, b)));
function distPoligono(o, x, y) {               // distância até a borda (0 se dentro), e o ponto mais próximo
  if (dentro(o, x, y)) return [0, x, y];
  let best = 1e12, bx = 0, by = 0;
  for (const p of o.P) for (const r of p) for (let i = 0; i < r.length - 1; i++) {
    const [ax, ay] = r[i], [cx, cy] = r[i + 1], dx = cx - ax, dy = cy - ay, L = dx * dx + dy * dy;
    const t = L ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / L)) : 0;
    const px = ax + t * dx, py = ay + t * dy, d = (px - x) ** 2 + (py - y) ** 2;
    if (d < best) { best = d; bx = px; by = py; }
  }
  return [Math.sqrt(best), bx, by];
}
const distCaixa = (bb, x, y) => Math.hypot(Math.max(bb[0] - x, 0, x - bb[2]), Math.max(bb[1] - y, 0, y - bb[3]));
function maisProximo(x, y, filtro) {
  let melhor = null;
  const cand = EV.filter(filtro).sort((a, b) => distCaixa(a.bb, x, y) - distCaixa(b.bb, x, y));
  for (const o of cand) {
    if (melhor && distCaixa(o.bb, x, y) > melhor.d) break;
    const [d, px, py] = distPoligono(o, x, y);
    if (!melhor || d < melhor.d) melhor = { o, d, px, py };
  }
  return melhor;
}
// árvores em grade de 100 m para contar as próximas
const GA = new Map();
arvores.forEach((a, k) => { const [x, y] = xy(a[0], a[1]); const c = Math.floor(x / 100) + ',' + Math.floor(y / 100); (GA.get(c) || GA.set(c, []).get(c)).push(k); });
function arvoresPerto(x, y, r) {
  let n = 0, hmax = 0; const cx = Math.floor(x / 100), cy = Math.floor(y / 100);
  for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const k of GA.get((cx + i) + ',' + (cy + j)) || []) {
    const [ax, ay] = xy(arvores[k][0], arvores[k][1]);
    if (Math.hypot(ax - x, ay - y) <= r) { n++; hmax = Math.max(hmax, arvores[k][2]); }
  }
  return { n, hmax };
}
// sombra em volta: média da cobertura de copa (alfa do PNG) num raio de 100 m
const cob = await new Promise(res => { const im = new Image(); im.onload = () => {
  const c = document.createElement('canvas'); c.width = im.width; c.height = im.height; const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(im, 0, 0); res(g.getImageData(0, 0, im.width, im.height).data); }; im.src = 'data/cobertura.png'; });
const merc = (lon, lat) => [lon * 20037508.34 / 180, Math.log(Math.tan((90 + lat) * Math.PI / 360)) * 6378137];
function sombra(lon, lat, r = 100) {
  const [mx, my] = merc(lon, lat), c0 = (mx - IMG.x0_3857) / IMG.res_3857, r0 = (IMG.y0_3857 - my) / IMG.res_3857;
  const rp = r / (IMG.res_3857 * Math.cos(lat * Math.PI / 180));
  let s = 0, n = 0;
  for (let i = Math.floor(r0 - rp); i <= r0 + rp; i++) for (let j = Math.floor(c0 - rp); j <= c0 + rp; j++) {
    if ((i - r0) ** 2 + (j - c0) ** 2 > rp * rp || i < 0 || j < 0 || i >= IMG.h || j >= IMG.w) continue;
    s += cob[(i * IMG.w + j) * 4 + 3]; n++;
  }
  return n ? 100 * s / n / 255 : null;
}
const dentroDaCidade = (lon, lat) => lon > IMG.oeste && lon < IMG.leste && lat > IMG.sul && lat < IMG.norte;
const rumo = (dx, dy) => ['norte', 'nordeste', 'leste', 'sudeste', 'sul', 'sudoeste', 'oeste', 'noroeste'][Math.round(((Math.atan2(dx, dy) * 180 / Math.PI) + 360) % 360 / 45) % 8];
const seta = (dx, dy) => '↑↗→↘↓↙←↖'[Math.round(((Math.atan2(dx, dy) * 180 / Math.PI) + 360) % 360 / 45) % 8];
const distTxt = d => d < 10 ? 'menos de 10 m' : d < 1000 ? fmt(Math.round(d / 10) * 10) + ' m' : fmt(d / 1000, 1) + ' km';
const PUBLICO = new Set(['Parque ou praça', 'Praça', 'Jardim', 'Área de lazer', 'Reserva natural', 'Área protegida']);

// ---------- mapa ----------
const mapa = new maplibregl.Map({
  container: 'mapa', style: 'https://tiles.openfreemap.org/styles/positron', center: [-54.637, -16.468], zoom: 12.4, maxZoom: 19,
  attributionControl: { compact: true, customAttribution: 'Dossel © Meta/WRI (CC BY 4.0) · Bairros, parques e rios © OpenStreetMap · Copa Roo' },
  maxPitch: 70
});
mapa.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right');
await new Promise(r => mapa.on('load', r));
const COR_TIPO = ['match', ['get', 'tipo'], 'Mata ciliar', '#1f5b31', 'Mata', '#2b6a36', 'Bosque', '#3f8240', 'Parque ou praça', '#6aa24c', 'Praça', '#6aa24c',
  'Jardim', '#6aa24c', 'Área de lazer', '#7fb35e', 'Gramado', '#b6d39a', 'Vegetação aberta', '#c9d6a3', '#8fc27a'];
const antes = mapa.getStyle().layers.find(l => l.type === 'symbol')?.id;      // nossas camadas ficam abaixo dos rótulos do mapa
// ---------- satélite em tempo real (mesma técnica do fragconn-3d-bhsl): tiles Esri World Imagery + relevo AWS Terrarium ----------
// Os tiles são pedidos ao servidor conforme o mapa se move. Aqui a Esri só tem até o zoom 17 (o 18 vem "Map data not yet available"),
// então o MapLibre amplia o 17 nos zooms maiores.
const TERRARIUM = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';
mapa.addSource('sat', { type: 'raster', tileSize: 256, maxzoom: 17,
  tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
  attribution: 'Imagens © Esri, Maxar, Earthstar Geographics' });
mapa.addSource('dem', { type: 'raster-dem', tiles: [TERRARIUM], encoding: 'terrarium', tileSize: 256, maxzoom: 14, attribution: 'Relevo: AWS Terrain Tiles (SRTM)' });
mapa.addSource('demhs', { type: 'raster-dem', tiles: [TERRARIUM], encoding: 'terrarium', tileSize: 256, maxzoom: 14 });
mapa.addLayer({ id: 'sat', type: 'raster', source: 'sat', paint: { 'raster-saturation': -0.1, 'raster-contrast': 0.05 } }, antes);
mapa.addLayer({ id: 'relevo', type: 'hillshade', source: 'demhs', layout: { visibility: 'none' },
  paint: { 'hillshade-exaggeration': 0.35, 'hillshade-shadow-color': '#0a1410', 'hillshade-highlight-color': '#fff6de', 'hillshade-accent-color': '#2a2a1a' } }, antes);
mapa.addSource('sombra', { type: 'image', url: 'data/cobertura.png', coordinates: [[IMG.oeste, IMG.norte], [IMG.leste, IMG.norte], [IMG.leste, IMG.sul], [IMG.oeste, IMG.sul]] });
mapa.addLayer({ id: 'sombra', type: 'raster', source: 'sombra', paint: { 'raster-opacity': 0.8, 'raster-resampling': 'linear' } }, antes);
mapa.addSource('rios', { type: 'geojson', data: rios });
mapa.addLayer({ id: 'rios', type: 'line', source: 'rios', paint: { 'line-color': '#3b7fb0', 'line-width': ['match', ['get', 'tipo'], 'river', 2.5, 1.2] } }, antes);
mapa.addSource('espacos', { type: 'geojson', data: espacos, promoteId: 'id' });
mapa.addLayer({ id: 'espacos', type: 'fill', source: 'espacos', paint: { 'fill-color': COR_TIPO,
  'fill-opacity': ['case', ['boolean', ['feature-state', 'sel'], false], 0.55, 0.22] } }, antes);
mapa.addLayer({ id: 'espacos-borda', type: 'line', source: 'espacos', paint: { 'line-color': COR_TIPO,
  'line-width': ['case', ['boolean', ['feature-state', 'sel'], false], 3, 0.8] } }, antes);
mapa.addSource('bairros', { type: 'geojson', data: bairros, generateId: true });
mapa.addLayer({ id: 'bairros', type: 'line', source: 'bairros', paint: { 'line-color': '#6f776c', 'line-width': 0.8, 'line-dasharray': [2, 2], 'line-opacity': 0.7 } });
mapa.addLayer({ id: 'bairro-sel', type: 'line', source: 'bairros', paint: { 'line-color': '#1f5b31', 'line-width': 3, 'line-opacity': ['case', ['boolean', ['feature-state', 'sel'], false], 0.9, 0] } });
mapa.addLayer({ id: 'bairros-nome', type: 'symbol', source: 'bairros', minzoom: 13.5,
  layout: { 'text-field': ['get', 'nome'], 'text-font': ['Noto Sans Regular'], 'text-size': 11.5, 'text-max-width': 8 },
  paint: { 'text-color': '#4a5248', 'text-halo-color': '#fff', 'text-halo-width': 1.4 } });
const arvGeo = { type: 'FeatureCollection', features: arvores.map(a => ({ type: 'Feature', properties: { h: a[2], d: a[3] }, geometry: { type: 'Point', coordinates: [a[0], a[1]] } })) };
mapa.addSource('arvores', { type: 'geojson', data: arvGeo });
const mpp = z => 156543.03 * Math.cos(LAT0 * Math.PI / 180) / 2 ** z;       // metros por pixel
mapa.addLayer({ id: 'arvores', type: 'circle', source: 'arvores', minzoom: 15,
  paint: { 'circle-radius': ['interpolate', ['exponential', 2], ['zoom'], 15, ['*', ['get', 'd'], 0.5 / mpp(15)], 20, ['*', ['get', 'd'], 0.5 / mpp(20)]],
           'circle-color': ['interpolate', ['linear'], ['get', 'h'], 3, '#9cbb62', 8, '#5d9246', 14, '#3f7c3d', 20, '#1d4f2d'],
           'circle-opacity': 0.75, 'circle-stroke-color': '#1d4f2d', 'circle-stroke-width': 0.6 } }, antes);
mapa.addSource('rota', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
mapa.addLayer({ id: 'rota', type: 'line', source: 'rota', paint: { 'line-color': '#1f5b31', 'line-width': 2.5, 'line-dasharray': [1, 1.5] } });

// fundo: Satélite ou Mapa; 3D: relevo + inclinação + céu
const rotulosBase = mapa.getStyle().layers.filter(l => l.type === 'symbol' && l.source !== 'bairros').map(l => ({ id: l.id,
  cor: mapa.getPaintProperty(l.id, 'text-color'), halo: mapa.getPaintProperty(l.id, 'text-halo-color'), hw: mapa.getPaintProperty(l.id, 'text-halo-width') }));
let fundo = 'satelite', em3d = false;
function aplicaFundo(f) {
  fundo = f; const sat = f === 'satelite';
  mapa.setLayoutProperty('sat', 'visibility', sat ? 'visible' : 'none');
  mapa.setLayoutProperty('relevo', 'visibility', sat ? 'visible' : 'none');
  for (const r of rotulosBase) {                                  // rótulos legíveis sobre a imagem
    mapa.setPaintProperty(r.id, 'text-color', sat ? '#ffffff' : r.cor);
    mapa.setPaintProperty(r.id, 'text-halo-color', sat ? 'rgba(10,20,12,0.85)' : r.halo);
    mapa.setPaintProperty(r.id, 'text-halo-width', sat ? 1.4 : (r.hw ?? 1));
  }
  mapa.setPaintProperty('bairros-nome', 'text-color', sat ? '#ffffff' : '#4a5248');
  mapa.setPaintProperty('bairros-nome', 'text-halo-color', sat ? 'rgba(10,20,12,0.85)' : '#fff');
  mapa.setPaintProperty('bairros', 'line-color', sat ? '#ffffff' : '#6f776c');
  mapa.setPaintProperty('bairro-sel', 'line-color', sat ? '#ffe066' : '#1f5b31');
  mapa.setPaintProperty('sombra', 'raster-opacity', sat ? 0.55 : 0.8);
  mapa.setPaintProperty('espacos', 'fill-opacity', ['case', ['boolean', ['feature-state', 'sel'], false], sat ? 0.35 : 0.55, sat ? 0.1 : 0.22]);
  mapa.setPaintProperty('espacos-borda', 'line-color', sat ? ['match', ['get', 'tipo'], 'Mata ciliar', '#b8f28a', 'Mata', '#b8f28a', 'Bosque', '#d9f7a8', '#f2ffd6'] : COR_TIPO);
  document.querySelectorAll('#fundo button[data-f]').forEach(b => b.classList.toggle('on', b.dataset.f === f));
}
function aplica3D(liga) {                                          // setTerrain durante animação trava o MapLibre 4.7: espera a câmera parar
  em3d = liga; document.querySelector('#fundo button[data-f="3d"]').classList.toggle('on', liga);
  const fazer = () => {
    if (mapa.isMoving()) { mapa.once('moveend', fazer); return; }
    try { mapa.setTerrain(em3d ? { source: 'dem', exaggeration: 1.8 } : null); } catch (e) { console.warn(e); }
    if (em3d) mapa.setSky({ 'sky-color': '#7fb3d9', 'horizon-color': '#dfeef5', 'fog-color': '#e8eef0', 'sky-horizon-blend': 0.5, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.9,
      'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 10, 1, 13, 0.25] });
    mapa.easeTo({ pitch: em3d ? 58 : 0, bearing: em3d ? -18 : 0, duration: 900 });
  };
  fazer();
}
document.querySelectorAll('#fundo button[data-f]').forEach(b => b.onclick = () => b.dataset.f === '3d' ? aplica3D(!em3d) : aplicaFundo(b.dataset.f));
aplicaFundo('satelite');

// camadas liga/desliga
const grupos = { sombra: ['sombra'], espacos: ['espacos', 'espacos-borda'], bairros: ['bairros', 'bairros-nome', 'bairro-sel'], arvores: ['arvores'] };
document.querySelectorAll('#camadas button').forEach(b => b.onclick = () => {
  b.classList.toggle('on'); for (const id of grupos[b.dataset.c]) mapa.setLayoutProperty(id, 'visibility', b.classList.contains('on') ? 'visible' : 'none');
});

// ---------- painel ----------
const painel = $('#painel'); let alto = false;
const altura = () => { document.documentElement.style.setProperty('--alturaPainel', alto ? '78vh' : '46vh'); document.body.classList.toggle('painel-alto', alto); if (innerWidth < 900) mapa.setPadding({ top: 70, bottom: innerHeight * (alto ? 0.78 : 0.46), left: 20, right: 20 }); };
$('#puxador').onclick = () => { alto = !alto; altura(); };
document.querySelectorAll('#abas button').forEach(b => b.onclick = () => {
  document.querySelectorAll('#abas button, .aba').forEach(e => e.classList.remove('on'));
  b.classList.add('on'); $('#aba-' + b.dataset.a).classList.add('on');
});
const abrirAba = a => document.querySelector(`#abas button[data-a="${a}"]`).click();
let selEsp = null;
function selecionar(id) {
  if (selEsp !== null) mapa.setFeatureState({ source: 'espacos', id: selEsp }, { sel: false });
  selEsp = id; if (id !== null) mapa.setFeatureState({ source: 'espacos', id }, { sel: true });
}
const pad = () => innerWidth >= 900 ? { left: 420, top: 70, right: 20, bottom: 20 } : { top: 70, bottom: innerHeight * 0.46, left: 20, right: 20 };
function enquadrar(o) {
  const [x0, y0, x1, y1] = o.bb, a = [x0 / KX + LON0, y0 / KY + LAT0], b = [x1 / KX + LON0, y1 / KY + LAT0];
  mapa.fitBounds([a, b], { padding: 24, maxZoom: 17, duration: 900 });
}

// ---------- onde estou ----------
let marcador = null, modo = 'explorar';
function marcar(lon, lat) {
  if (!marcador) { const el = document.createElement('div'); marcador = new maplibregl.Marker({ element: el }).setLngLat([lon, lat]).addTo(mapa); }
  marcador.getElement().className = 'marcador' + (modo === 'gps' ? '' : ' explorar');
  marcador.setLngLat([lon, lat]);
}
function cartaoEspaco(p, titulo) {
  return `<span class="etiqueta">${p.tipo}</span><h2>${titulo || p.nome}</h2>
    <p class="sub">${p.bairro ? (p.bairro.startsWith('perto de') ? p.bairro[0].toUpperCase() + p.bairro.slice(1) : 'Bairro ' + p.bairro) + ' · ' : ''}${fmt(p.area_ha, p.area_ha < 10 ? 1 : 0)} ha</p>
    <div class="numeros"><div class="num"><b>${fmt(p.cobertura_pct)}%</b><span>de copa</span></div>
    <div class="num"><b>${p.altura_media_m ? fmt(p.altura_media_m) + ' m' : '–'}</b><span>altura média do dossel</span></div>
    <div class="num"><b>${fmt(p.copas)}</b><span>copas medidas</span></div></div>
    ${p.altura_topo_m ? `<p class="sub">Copas mais altas: <b>${fmt(p.altura_topo_m)} m</b> <span title="Ajustado com LiDAR do Global Canopy Atlas">· ajustado com LiDAR ✓</span></p>` : ''}
    ${p.nota ? `<p class="nota">${p.nota}</p>` : ''}`;
}
function local(lon, lat, origem) {
  modo = origem; marcar(lon, lat); $('#gps').classList.toggle('ativo', origem === 'gps');
  const voce = origem === 'gps';
  const el = $('#aba-aqui');
  if (!dentroDaCidade(lon, lat)) {
    el.innerHTML = `<span class="etiqueta fora">Fora da área mapeada</span><h2>${voce ? 'Você não está em Rondonópolis' : 'Este ponto está fora do mapa'}</h2>
      <p class="sub">O Copa Roo cobre a mancha urbana de Rondonópolis e o entorno. Toque em qualquer ponto da cidade para explorar.</p>
      <button class="btn" id="irCidade">Ir para Rondonópolis</button>`;
    $('#irCidade').onclick = () => mapa.flyTo({ center: [-54.637, -16.468], zoom: 12.4 });
    return;
  }
  const [x, y] = xy(lon, lat);
  const aqui = EV.filter(o => dentro(o, x, y)).sort((a, b) => a.p.area_ha - b.p.area_ha)[0];
  const bairro = B.find(o => dentro(o, x, y));
  const s = sombra(lon, lat), a50 = arvoresPerto(x, y, 50);
  const prox = maisProximo(x, y, o => o !== aqui && o.p.area_ha >= 0.3 && o.p.tipo !== 'Vegetação aberta' && o.p.tipo !== 'Gramado');
  const praca = maisProximo(x, y, o => o !== aqui && PUBLICO.has(o.p.tipo));
  selecionar(aqui ? aqui.p.id : null);
  let h = '';
  if (aqui) h += cartaoEspaco(aqui.p, (voce ? 'Você está em ' : 'Aqui é ') + aqui.p.nome);
  else h += `<span class="etiqueta fora">Fora de espaço verde</span><h2>${voce ? 'Você está' : 'Este ponto está'} ${bairro ? 'no bairro ' + bairro.p.nome : 'fora dos bairros mapeados'}</h2>
    <p class="sub">${bairro ? `O bairro tem ${fmt(bairro.p.cobertura_pct, 1)}% de cobertura de copa (${fmt(bairro.p.rank_cobertura)}º de ${B.length}).` : ''}</p>`;
  h += `<h3>Sombra de árvore em volta (100 m)</h3>
    <div class="barra"><i style="width:${Math.min(100, s || 0)}%"></i></div>
    <p class="sub"><b>${fmt(s || 0)}%</b> do chão num raio de 100 m fica sob copa de árvore · ${a50.n ? `<b>${fmt(a50.n)}</b> copa${a50.n > 1 ? 's' : ''} isolada${a50.n > 1 ? 's' : ''} a até 50 m (a mais alta com ${fmt(a50.hmax)} m)` : 'nenhuma copa isolada a até 50 m'}</p>`;
  const item = (r, rot) => {
    if (!r) return '';
    const dx = r.px - x, dy = r.py - y, lo = r.px / KX + LON0, la = r.py / KY + LAT0;
    return `<div class="perto"><div class="seta">${seta(dx, dy)}</div><div><b>${r.o.p.nome}</b><span>${rot} · ${distTxt(r.d)} a ${rumo(dx, dy)} · ${fmt(r.o.p.cobertura_pct)}% de copa</span></div>
      <a class="btn sec" href="https://www.google.com/maps/dir/?api=1&destination=${la.toFixed(6)},${lo.toFixed(6)}&travelmode=walking" target="_blank" rel="noopener">Ir a pé</a></div>`;
  };
  h += `<h3>Verde mais perto</h3>${item(prox, prox ? prox.o.p.tipo : '')}${praca && (!prox || praca.o !== prox.o) ? item(praca, 'Praça ou parque') : ''}`;
  h += `<div class="linhas">${aqui ? `<button class="btn sec" id="verEsp">Ver o espaço inteiro</button>` : ''}${bairro ? `<button class="btn sec" id="verBairro">Ver o bairro</button>` : ''}
    ${navigator.share ? '<button class="btn sec" id="compartilhar">Compartilhar</button>' : ''}</div>`;
  el.innerHTML = h;
  if (aqui) $('#verEsp').onclick = () => enquadrar(aqui);
  if (bairro) $('#verBairro').onclick = () => mostrarBairro(bairro);
  if ($('#compartilhar')) $('#compartilhar').onclick = () => navigator.share({ title: 'Copa Roo',
    text: `${aqui ? 'Estou em ' + aqui.p.nome : 'Estou no ' + (bairro ? 'bairro ' + bairro.p.nome : 'centro')}, Rondonópolis: ${fmt(s || 0)}% de sombra de árvore em volta. Mapa do dossel no Copa Roo.`, url: location.href });
  const f = prox ? { type: 'Feature', geometry: { type: 'LineString', coordinates: [[lon, lat], [prox.px / KX + LON0, prox.py / KY + LAT0]] } } : null;
  mapa.getSource('rota').setData({ type: 'FeatureCollection', features: f && !aqui ? [f] : [] });
  abrirAba('aqui');
}
mapa.on('click', e => local(e.lngLat.lng, e.lngLat.lat, 'explorar'));
let vigia = null, primeiro = true;
$('#gps').onclick = () => {
  if (!navigator.geolocation) { alert('Este navegador não informa a localização.'); return; }
  if (vigia !== null) { navigator.geolocation.clearWatch(vigia); vigia = null; $('#gps').classList.remove('ativo'); return; }
  primeiro = true;
  vigia = navigator.geolocation.watchPosition(p => {
    const { longitude: lo, latitude: la } = p.coords;
    local(lo, la, 'gps');
    if (primeiro && dentroDaCidade(lo, la)) mapa.flyTo({ center: [lo, la], zoom: 16 });
    primeiro = false;
  }, err => { $('#aba-aqui').innerHTML = `<span class="etiqueta fora">Sem localização</span><h2>Não deu para saber onde você está</h2>
      <p class="sub">${err.code === 1 ? 'A permissão de localização foi negada. Libere nas configurações do navegador ou toque no mapa para explorar.' : 'O GPS não respondeu. Tente de novo em local aberto ou toque no mapa para explorar.'}</p>`;
      vigia = null; $('#gps').classList.remove('ativo'); },
  { enableHighAccuracy: true, maximumAge: 10000, timeout: 20000 });
};

// ---------- bairros ----------
let selB = null;
function mostrarBairro(o) {
  const p = o.p; enquadrar(o);
  if (selB !== null) mapa.setFeatureState({ source: 'bairros', id: selB }, { sel: false });
  selB = o.i; mapa.setFeatureState({ source: 'bairros', id: selB }, { sel: true });
  $('#aba-bairros').innerHTML = `<button class="btn sec" id="voltarB">← Ranking</button>
    <span class="etiqueta" style="margin-left:6px">${fmt(p.rank_cobertura)}º de ${B.length} em cobertura</span>
    <h2>${p.nome}</h2><p class="sub">${fmt(p.area_ha, 0)} ha</p>
    <div class="numeros"><div class="num"><b>${fmt(p.cobertura_pct, 1)}%</b><span>coberto por copa</span></div>
    <div class="num"><b>${fmt(p.copa_ha, 1)} ha</b><span>de copa</span></div><div class="num"><b>${fmt(p.copas)}</b><span>copas medidas</span></div></div>
    <p class="sub">Altura média do dossel onde há copa: <b>${p.altura_media_m ? fmt(p.altura_media_m) + ' m' : '–'}</b> · ${fmt(p.copas_ha, 1)} copas por hectare.${p.altura_topo_m ? ` Copas mais altas: <b>${fmt(p.altura_topo_m)} m</b> (ajustado com LiDAR ✓).` : ''}</p>
    <h3>Espaços verdes no bairro</h3><ul class="lista" id="evBairro"></ul>`;
  const lista = EV.filter(e => e.p.bairro === p.nome).sort((a, b) => b.p.area_ha - a.p.area_ha).slice(0, 25);
  $('#evBairro').innerHTML = lista.length ? lista.map(e => `<li data-i="${e.i}"><span class="nome">${e.p.nome}<small>${e.p.tipo}</small></span><span class="val">${fmt(e.p.area_ha, 1)} ha</span></li>`).join('')
    : '<li style="cursor:default"><span class="nome">Nenhum espaço verde mapeado dentro do bairro.</span></li>';
  $('#evBairro').querySelectorAll('li[data-i]').forEach(li => li.onclick = () => mostrarEspaco(EV[+li.dataset.i]));
  $('#voltarB').onclick = rankingBairros;
  abrirAba('bairros');
}
function rankingBairros() {
  const ord = [...B].sort((a, b) => b.p.cobertura_pct - a.p.cobertura_pct);
  $('#aba-bairros').innerHTML = `<h2>Bairros por cobertura de copa</h2>
    <p class="sub">Parte do bairro que fica sob copa de árvore (dossel ≥ 2 m). A mediana da cidade é ${fmt(ord[Math.floor(ord.length / 2)].p.cobertura_pct, 1)}%.</p>
    <ul class="lista">${ord.map((o, k) => `<li data-i="${o.i}"><span class="pos">${k + 1}</span><span class="nome">${o.p.nome}<small>${fmt(o.p.copas)} copas · ${fmt(o.p.area_ha)} ha</small></span><span class="val">${fmt(o.p.cobertura_pct, 1)}%</span></li>`).join('')}</ul>`;
  $('#aba-bairros').querySelectorAll('li').forEach(li => li.onclick = () => mostrarBairro(B[+li.dataset.i]));
}
rankingBairros();

// ---------- espaços verdes ----------
function mostrarEspaco(o) {
  selecionar(o.p.id); enquadrar(o);
  $('#aba-espacos').innerHTML = `<button class="btn sec" id="voltarE">← Lista</button><div style="height:10px"></div>${cartaoEspaco(o.p)}
    <p class="nota">Origem do contorno: ${o.p.origem}.</p>`;
  $('#voltarE').onclick = listaEspacos;
  abrirAba('espacos');
}
let filtro = 'Todos';
function listaEspacos() {
  const tipos = ['Todos', 'Parque ou praça', 'Mata ciliar', 'Mata', 'Bosque'];
  const sel = EV.filter(o => filtro === 'Todos' || o.p.tipo === filtro || (filtro === 'Parque ou praça' && PUBLICO.has(o.p.tipo)))
    .sort((a, b) => b.p.area_ha - a.p.area_ha).slice(0, 150);
  $('#aba-espacos').innerHTML = `<h2>Espaços verdes</h2><p class="sub">${fmt(EV.length)} espaços mapeados, ${fmt(resumo.cidade.area_espacos_verdes_ha)} ha. Parques e praças vêm do OpenStreetMap; matas e bosques vêm do dossel medido.</p>
    <div class="filtros">${tipos.map(t => `<button class="${t === filtro ? 'on' : ''}" data-t="${t}">${t}</button>`).join('')}</div>
    <ul class="lista">${sel.map(o => `<li data-i="${o.i}"><span class="nome">${o.p.nome}<small>${o.p.tipo} · ${fmt(o.p.cobertura_pct)}% de copa</small></span><span class="val">${fmt(o.p.area_ha, o.p.area_ha < 10 ? 1 : 0)} ha</span></li>`).join('')}</ul>`;
  $('#aba-espacos').querySelectorAll('.filtros button').forEach(b => b.onclick = () => { filtro = b.dataset.t; listaEspacos(); });
  $('#aba-espacos').querySelectorAll('li').forEach(li => li.onclick = () => mostrarEspaco(EV[+li.dataset.i]));
}
listaEspacos();

// ---------- busca ----------
const nomes = new Map();
B.forEach(o => nomes.set(o.p.nome, () => mostrarBairro(o)));
EV.filter(o => !/sem nome|^(Bosque|Mata)( –|$| \()/.test(o.p.nome) || PUBLICO.has(o.p.tipo)).forEach(o => nomes.set(o.p.nome, () => mostrarEspaco(o)));
$('#lugares').innerHTML = [...nomes.keys()].sort((a, b) => a.localeCompare(b, 'pt-BR')).map(n => `<option value="${n.replace(/"/g, '&quot;')}">`).join('');
$('#busca').addEventListener('change', e => { const f = nomes.get(e.target.value.trim()); if (f) { f(); e.target.value = ''; e.target.blur(); } });

// ---------- sobre ----------
const c = resumo.cidade;
// validação do dossel Meta com LiDAR do Global Canopy Atlas (gráfico Meta × LiDAR)
function grafValidacao() {
  const v = resumo.validacao_gca; if (!v) return '';
  const W = 300, H = 210, m = 34, mx = 42, esc = t => m + t / mx * (W - m - 8), escY = t => H - m - t / mx * (H - m - 10);
  const eixos = [0, 10, 20, 30, 40].map(t => `<line x1="${esc(t)}" y1="${escY(0)}" x2="${esc(t)}" y2="${escY(mx)}" stroke="#e4e9e1"/><text x="${esc(t)}" y="${H - m + 14}" font-size="10" text-anchor="middle" fill="#5d665a">${t}</text>
    <line x1="${esc(0)}" y1="${escY(t)}" x2="${esc(mx)}" y2="${escY(t)}" stroke="#e4e9e1"/><text x="${m - 6}" y="${escY(t) + 3}" font-size="10" text-anchor="end" fill="#5d665a">${t}</text>`).join('');
  const pts = v.pontos.map(([mm, lm, m99, l99, nome]) => `<circle cx="${esc(mm)}" cy="${escY(lm)}" r="3.4" fill="#6aa24c"><title>${nome} · média: Meta ${mm} m, LiDAR ${lm} m</title></circle>
    <circle cx="${esc(m99)}" cy="${escY(l99)}" r="3.4" fill="#1f5b31" fill-opacity=".85"><title>${nome} · copas altas (p99): Meta ${m99} m, LiDAR ${l99} m</title></circle>`).join('');
  const a = v.correcao_topo.a, b = v.correcao_topo.b, h = v.correcao_topo.h_cal_meta_m;
  return `<h3>Validação com LiDAR</h3>
  <p>As alturas vêm de um mapa feito por IA. Para saber o quanto ele erra no Cerrado, ele foi comparado com <b>LiDAR aéreo</b> (laser) do <b>Global Canopy Atlas</b>, em ${v.n_locais} levantamentos de savana e floresta seca no Brasil (${v.anos_lidar}).</p>
  <svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Gráfico: altura do mapa de IA contra altura do LiDAR em ${v.n_locais} locais">
    ${eixos}<line x1="${esc(0)}" y1="${escY(0)}" x2="${esc(mx)}" y2="${escY(mx)}" stroke="#9aa396" stroke-dasharray="4 3"/>
    <line x1="${esc(b < 0 ? -b / a : 0)}" y1="${escY(a * (b < 0 ? -b / a : 0) + b)}" x2="${esc(h)}" y2="${escY(a * h + b)}" stroke="#1f5b31" stroke-width="1.6"/>
    ${pts}<text x="${(W + m) / 2}" y="${H - 4}" font-size="10.5" text-anchor="middle" fill="#1b2119">mapa de IA (Meta/WRI), metros</text>
    <text x="10" y="${(H - m) / 2}" font-size="10.5" text-anchor="middle" fill="#1b2119" transform="rotate(-90 10 ${(H - m) / 2})">LiDAR, metros</text></svg>
  <p class="sub"><span style="color:#6aa24c">●</span> altura média · <span style="color:#1f5b31">●</span> copas mais altas (p99) · tracejado: acerto perfeito</p>
  <ul><li><b>Altura média:</b> o mapa erra pouco (${fmt(v.media.vies_m, 1)} m em média; correlação ${fmt(v.media.r, 2)}).</li>
  <li><b>Copas mais altas:</b> o mapa achata as árvores altas (${fmt(v.p99.vies_m, 1)} m). Por isso as "copas mais altas" e a altura de cada árvore no Copa Roo são ajustadas pela reta verde: altura = ${fmt(a, 2)} × mapa ${b < 0 ? '−' : '+'} ${fmt(Math.abs(b), 1)} m, sem baixar nenhuma árvore e sem passar da faixa medida.</li>
  <li>Rondonópolis não tem LiDAR no atlas; o levantamento mais próximo fica a ${v.lidar_mais_proximo_km} km (Cerrado de MT).</li></ul>`;
}
$('#aba-sobre').innerHTML = `<h2>Copa Roo</h2><p class="sub">O mapa do dossel de Rondonópolis.</p>
  <div class="numeros"><div class="num"><b>${fmt(c.cobertura_mancha_urbana_pct, 1)}%</b><span>da cidade sob copa</span></div>
  <div class="num"><b>${fmt(c.copas_segmentadas)}</b><span>copas medidas</span></div><div class="num"><b>${fmt(c.espacos_verdes)}</b><span>espaços verdes</span></div></div>
  <p>Toque no mapa ou use o botão <b>📍</b> para saber em qual espaço verde você está, quanta sombra de árvore tem em volta e onde fica o verde mais perto. Sua localização é usada só no seu aparelho.</p>
  <h3>Como foi feito</h3><ul>
  <li><b>Altura do dossel:</b> mapa de 1 m da Meta e do World Resources Institute (Tolan et al., 2024), feito por inteligência artificial sobre imagens de satélite Maxar de 2018 a 2020.</li>
  <li><b>Copas:</b> segmentadas pela automação de análise florestal do LIS Pro 3D (Forestry ALS), adaptada a esse mapa, em blocos de 100 m.</li>
  <li><b>Matas e bosques:</b> manchas com pelo menos metade de cobertura de copa e 0,5 ha. Matas ciliares ficam a até 60 m de um rio.</li>
  <li><b>Bairros, praças, parques e rios:</b> OpenStreetMap.</li></ul>
  ${grafValidacao()}
  <h3>Limites</h3><ul>
  <li>A copa é de 2018–2020. Árvores plantadas ou cortadas depois disso não aparecem, nem bairros abertos depois.</li>
  <li>O modelo erra a altura em cerca de 2 a 3 m e não enxerga arbustos nem gramados.</li>
  <li>Dentro de mata fechada as copas não se separam: lá o número é de copas visíveis, não de árvores.</li>
  <li>Os limites de bairro vêm do OpenStreetMap e podem diferir dos oficiais.</li></ul>
  <p class="nota">Dados: Meta/WRI (CC BY 4.0) · LiDAR: Global Canopy Atlas, Fischer et al. (CC BY 4.0) · © colaboradores do OpenStreetMap (ODbL) · Mapa de fundo: OpenFreeMap. Feito por Canopy Forest · Cerrado.</p>`;

local(-54.6355, -16.4705, 'explorar');                     // começa no centro, em modo explorar
const ajustaMargem = () => mapa.setPadding(pad());           // a área do mapa atrás do painel não conta no enquadramento
ajustaMargem(); addEventListener('resize', ajustaMargem);
mapa.jumpTo({ center: [-54.637, -16.468], zoom: 13.2 });
window.__copaRoo = { aplicaFundo, aplica3D, local, mostrarBairro, mostrarEspaco, enquadrar, mapa, B, EV, sombra, pronto_ms: Math.round(performance.now()) };
if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js');
})();
