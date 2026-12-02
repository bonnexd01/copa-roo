"""Etapa 16a: contornos dos locais do Global Canopy Atlas (Fischer et al.; CC BY 4.0) a partir do PMTiles público do site.

O site globalcanopyatlas.org publica:
  sites-points.json  (um ponto por levantamento, com chm_mean e chm_perc99 do LiDAR, bioma, anos, densidade de pulsos)
  gca-sites.pmtiles  (polígonos dos levantamentos, camada "sites_polygons", tippecanoe, z8–z12)
Este script decodifica o PMTiles v3 e o MVT sem bibliotecas externas e grava os polígonos dos locais escolhidos.
Uso: python 16_gca_locais.py <pasta_gca> <filtro_regex_IDunique>
"""
import sys, os, json, gzip, math, re, struct
import geopandas as gpd, pandas as pd
from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union
sys.stdout.reconfigure(encoding="utf-8")
PASTA, FILTRO = sys.argv[1], re.compile(sys.argv[2])
buf = open(os.path.join(PASTA, "gca-sites.pmtiles"), "rb").read()
H = struct.unpack("<QQQQQQQQQQQ", buf[8:96])
ROOT, LEAF, DATA = (H[0], H[1]), (H[4], H[5]), H[6]

def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1; r |= (c & 0x7F) << s; s += 7
        if c < 0x80: return r, i

def diretorio(off, ln):
    b = gzip.decompress(buf[off:off + ln]); i = 0
    n, i = varint(b, i); ids, runs, lens, offs = [], [], [], []
    t = 0
    for _ in range(n): d, i = varint(b, i); t += d; ids.append(t)
    for _ in range(n): v, i = varint(b, i); runs.append(v)
    for _ in range(n): v, i = varint(b, i); lens.append(v)
    for k in range(n):
        v, i = varint(b, i)
        offs.append(offs[-1] + lens[k - 1] if v == 0 and k > 0 else v - 1)
    return list(zip(ids, runs, lens, offs))

def zxy_id(z, x, y):                                  # PMTiles: Hilbert por nível
    acc = sum(4 ** k for k in range(z)); n = 2 ** z; d = 0; s = n // 2
    while s > 0:
        rx = 1 if (x & s) > 0 else 0; ry = 1 if (y & s) > 0 else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1: x, y = n - 1 - x, n - 1 - y
            x, y = y, x
        s //= 2
    return acc + d

def achar(tid, off, ln, prof=0):
    ents = diretorio(off, ln)
    lo, hi = 0, len(ents) - 1; cand = None
    while lo <= hi:
        m = (lo + hi) // 2
        if ents[m][0] <= tid: cand = ents[m]; lo = m + 1
        else: hi = m - 1
    if cand is None: return None
    eid, run, l, o = cand
    if run == 0: return achar(tid, LEAF[0] + o, l, prof + 1)   # aponta para diretório folha
    return (DATA + o, l) if tid < eid + run else None

def pb(b):                                            # campos protobuf: (num, tipo, valor)
    i = 0
    while i < len(b):
        k, i = varint(b, i); f, w = k >> 3, k & 7
        if w == 0: v, i = varint(b, i)
        elif w == 2: L, i = varint(b, i); v = b[i:i + L]; i += L
        elif w == 1: v = b[i:i + 8]; i += 8
        elif w == 5: v = b[i:i + 4]; i += 4
        else: raise ValueError(w)
        yield f, w, v

def packed(b):
    i, out = 0, []
    while i < len(b): v, i = varint(b, i); out.append(v)
    return out

def mvt_poligonos(tile, z, x, y):
    t = gzip.decompress(tile)
    for f, _, lay in pb(t):
        if f != 3: continue
        keys, vals, feats, ext = [], [], [], 4096
        for g, w, v in pb(lay):
            if g == 3: keys.append(v.decode())
            elif g == 4:
                for h, ww, vv in pb(v):
                    vals.append(vv.decode() if h == 1 else struct.unpack("<d", vv)[0] if h == 3 else struct.unpack("<f", vv)[0] if h == 2 else vv)
            elif g == 2: feats.append(v)
            elif g == 5: ext = v
        for fe in feats:
            tags, geom = [], []
            for h, w, v in pb(fe):
                if h == 2: tags = packed(v)
                elif h == 4: geom = packed(v)
            props = {keys[tags[k]]: vals[tags[k + 1]] for k in range(0, len(tags), 2)}
            aneis, cx, cy, i, atual = [], 0, 0, 0, []
            while i < len(geom):
                cmd, cnt = geom[i] & 7, geom[i] >> 3; i += 1
                if cmd == 7: aneis.append(atual); atual = []; continue
                for _ in range(cnt):
                    dx = (geom[i] >> 1) ^ -(geom[i] & 1); dy = (geom[i + 1] >> 1) ^ -(geom[i + 1] & 1); i += 2
                    cx += dx; cy += dy
                    if cmd == 1 and atual: aneis.append(atual); atual = []
                    lon = (x + cx / ext) / 2 ** z * 360 - 180
                    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + cy / ext) / 2 ** z))))
                    atual.append((lon, lat))
            if atual: aneis.append(atual)
            polys = [Polygon(a) for a in aneis if len(a) >= 3]
            if polys: yield props, unary_union([p.buffer(0) for p in polys])

pts = json.load(open(os.path.join(PASTA, "sites-points.json"), encoding="utf-8"))
F = pts["fields"]; tab = pd.DataFrame(pts["rows"], columns=F)
alvo = tab[tab.IDunique.str.contains(FILTRO)].copy()
print("locais escolhidos:", len(alvo))
Z = 12; geoms = {}
for r in alvo.itertuples():
    n = 2 ** Z; x = int((r.lon + 180) / 360 * n); s = math.sin(math.radians(r.lat)); y = int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n)
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            loc = achar(zxy_id(Z, x + dx, y + dy), *ROOT)
            if not loc: continue
            for props, g in mvt_poligonos(buf[loc[0]:loc[0] + loc[1]], Z, x + dx, y + dy):
                if props.get("IDunique") == r.IDunique: geoms.setdefault(r.IDunique, []).append(g)
out = []
for r in alvo.itertuples():
    if r.IDunique in geoms:
        g = unary_union([p.buffer(1e-7) for p in geoms[r.IDunique]]).buffer(-1e-7)
        out.append({**r._asdict(), "geometry": g})
gdf = gpd.GeoDataFrame(out, crs=4326).drop(columns=["Index"])
gdf["area_poligono_km2"] = (gdf.to_crs(6933).area / 1e6).round(2)
gdf.to_file(os.path.join(PASTA, "locais_gca.gpkg"))
print(f"polígonos gravados: {len(gdf)} de {len(alvo)}")
print(gdf[["site", "dataset", "minyear", "area_km2", "area_poligono_km2", "chm_mean", "chm_perc99"]].to_string(index=False))
