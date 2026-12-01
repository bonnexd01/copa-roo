"""Etapa 07 (projeto Vegetação 3D): dados de vegetação na caixa da cidade.

- Altura do dossel: Meta/WRI High Resolution Canopy Height (Tolan et al. 2024, CC BY 4.0), 1 m,
  tile quadkey z9 no S3 público, lido por HTTP Range (o arquivo tem 1 linha por faixa: lemos só as linhas da caixa).
  Imagem de origem: Maxar, majoritariamente 2018–2020. Valores inteiros em metros (uint8).
- OSM (ODbL): parques, matas, gramados, áreas úmidas, água (polígonos) e rios/córregos (linhas).

Uso: python 07_vegetacao_dados.py <pasta_cidade>
Saída: <pasta>/07_vegetacao/{dossel_1m.tif, osm_verde_agua.json}
"""
import sys, os, json, math, urllib.request, urllib.parse
import numpy as np, geopandas as gpd, rasterio
from rasterio.windows import from_bounds
from rasterio.warp import reproject, Resampling
from rasterio.transform import from_origin
from rasterio.crs import CRS
sys.path.insert(0, os.path.dirname(__file__))
from httprange import opener
import truststore; truststore.inject_into_ssl()
sys.stdout.reconfigure(encoding="utf-8")

PASTA = sys.argv[1]
OUT = os.path.join(PASTA, "07_vegetacao"); os.makedirs(OUT, exist_ok=True)
RAIO_CORE = 9000      # m: partes da mancha urbana a até 9 km do centro (cidade principal)
MARGEM = 1500         # m: borda de entorno (matas ciliares, chácaras)
RES = 1.0
# centro da cidade principal = mediana dos centróides dos prédios (a mesma definição do visualizador 06)
_m = os.path.join(PASTA, "06_visual", "data", "meta.json")
if os.path.exists(_m):
    meta = json.load(open(_m)); cx, cy = meta["centro_utm"]; EPSG = meta["epsg"]
else:
    _ed = gpd.read_file(os.path.join(PASTA, "02_preparados", "edificios.gpkg"))
    _c = _ed.geometry.centroid; cx, cy = float(np.median(_c.x)), float(np.median(_c.y)); EPSG = int(_ed.crs.to_epsg())
aoi = gpd.read_file(os.path.join(PASTA, "02_preparados", "AOI.gpkg")).explode(index_parts=False)
c = aoi.geometry.centroid
core = aoi[np.hypot(c.x - cx, c.y - cy) < RAIO_CORE]
xmin, ymin, xmax, ymax = core.total_bounds
xmin, ymin = math.floor(xmin - MARGEM), math.floor(ymin - MARGEM)
xmax, ymax = math.ceil(xmax + MARGEM), math.ceil(ymax + MARGEM)
W, H = int((xmax - xmin) / RES), int((ymax - ymin) / RES)
print("caixa %.1f x %.1f km" % ((xmax - xmin) / 1e3, (ymax - ymin) / 1e3))

def quadkey(lon, lat, z=9):
    s = math.sin(math.radians(lat)); x = (lon + 180) / 360; y = 0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)
    X, Y, q = int(x * 2**z), int(y * 2**z), ""
    for i in range(z, 0, -1):
        m = 1 << (i - 1); q += str((1 if X & m else 0) + (2 if Y & m else 0))
    return q

dst = os.path.join(OUT, "dossel_1m.tif")
if not os.path.exists(dst):
    caixa_ll = gpd.GeoSeries(gpd.points_from_xy([xmin, xmax, xmin, xmax], [ymin, ymin, ymax, ymax]), crs=EPSG).to_crs(4326)
    qks = sorted({quadkey(p.x, p.y) for p in caixa_ll})
    print("tiles Meta:", qks)
    out = np.zeros((H, W), np.uint8)
    for q in qks:
        u = f"https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{q}.tif"
        with rasterio.open(u, opener=opener) as ds:
            b = gpd.GeoSeries(gpd.points_from_xy([xmin - 50, xmax + 50], [ymin - 50, ymax + 50]), crs=EPSG).to_crs(ds.crs)
            w = from_bounds(b.x.min(), b.y.min(), b.x.max(), b.y.max(), ds.transform).round_offsets().round_lengths()
            w = w.intersection(rasterio.windows.Window(0, 0, ds.width, ds.height))
            print(q, "lendo janela", w)
            a = ds.read(1, window=w); tr = ds.window_transform(w)
            tmp = np.zeros((H, W), np.uint8)
            reproject(a, tmp, src_transform=tr, src_crs=ds.crs, dst_transform=from_origin(xmin, ymax, RES, RES),
                      dst_crs=CRS.from_epsg(EPSG), resampling=Resampling.nearest, src_nodata=255, dst_nodata=0)
            out = np.maximum(out, tmp)
    with rasterio.open(dst, "w", driver="GTiff", width=W, height=H, count=1, dtype="uint8", crs=CRS.from_epsg(EPSG),
                       transform=from_origin(xmin, ymax, RES, RES), compress="deflate", tiled=True, predictor=2) as o:
        o.write(out, 1); o.set_band_description(1, "altura_dossel_m (Meta/WRI 2024)")
    v = out[out > 0]
    print("dossel: %.1f%% dos pixels > 0, p50 %.0f m, p95 %.0f m, max %d m" % (100 * v.size / out.size, np.median(v), np.percentile(v, 95), v.max()))

dst = os.path.join(OUT, "osm_verde_agua.json")
if not os.path.exists(dst):
    ll = gpd.GeoSeries(gpd.points_from_xy([xmin, xmax], [ymin, ymax]), crs=EPSG).to_crs(4326)
    s, w_, n, e = ll.y.min(), ll.x.min(), ll.y.max(), ll.x.max()
    bb = f"({s},{w_},{n},{e})"
    q = f"""[out:json][timeout:240];
(way["leisure"~"^(park|nature_reserve|garden)$"]{bb}; relation["leisure"~"^(park|nature_reserve)$"]{bb};
 way["landuse"~"^(forest|grass|meadow|recreation_ground|village_green)$"]{bb}; relation["landuse"="forest"]{bb};
 way["natural"~"^(wood|scrub|grassland|wetland|water)$"]{bb}; relation["natural"~"^(wood|water|wetland)$"]{bb};
 way["waterway"~"^(river|stream|canal)$"]{bb}; relation["waterway"="river"]{bb};
 way["boundary"="protected_area"]{bb}; relation["boundary"="protected_area"]{bb};);
out geom;"""
    import time
    for tentativa in range(6):                       # o Overpass oscila (502/504): tenta de novo, alternando espelhos
        url = ("https://overpass-api.de/api/interpreter", "https://maps.mail.ru/osm/tools/overpass/api/interpreter")[tentativa % 2]
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": "cidade-3d/1.0"})
            with urllib.request.urlopen(req, timeout=400) as r: corpo = r.read()
            open(dst, "wb").write(corpo); break
        except Exception as ex:
            print("Overpass falhou (%s), tentativa %d" % (ex, tentativa + 1)); time.sleep(20)
    else:
        raise SystemExit("Overpass indisponível")
    els = json.load(open(dst, encoding="utf-8"))["elements"]
    import collections
    print("OSM verde/água:", len(els), collections.Counter(next((f"{k}={e['tags'][k]}" for k in ("leisure", "landuse", "natural", "waterway", "boundary") if k in e.get("tags", {})), "?") for e in els).most_common(15))
json.dump({"caixa": [xmin, ymin, xmax, ymax], "epsg": EPSG, "res": RES}, open(os.path.join(OUT, "caixa.json"), "w"))
