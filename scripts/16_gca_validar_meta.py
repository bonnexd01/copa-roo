"""Etapa 16b: valida o dossel Meta/WRI (1 m) contra o LiDAR do Global Canopy Atlas, local a local.

Para cada polígono de levantamento (16_gca_locais.py), lê o CHM da Meta dentro do contorno (HTTP Range no S3 público)
e compara a altura média (com o chão, como no chm_mean do atlas) e o p99 com os valores do LiDAR (chm_lspikefree).
Uso: python 16_gca_validar_meta.py <pasta_gca> [n_paralelo]
"""
import sys, os, math, json
import numpy as np, geopandas as gpd, rasterio
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from httprange import opener
sys.stdout.reconfigure(encoding="utf-8")
PASTA = sys.argv[1]; NP = int(sys.argv[2]) if len(sys.argv) > 2 else 4
loc = gpd.read_file(os.path.join(PASTA, "locais_gca.gpkg"))
BASE = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/"

def quadkey(lon, lat, z=9):
    s = math.sin(math.radians(lat)); X = int((lon + 180) / 360 * 2 ** z); Y = int((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * 2 ** z)
    return "".join(str((1 if X & (1 << (i - 1)) else 0) + (2 if Y & (1 << (i - 1)) else 0)) for i in range(z, 0, -1))

def mede(i):
    r = loc.iloc[i]; g = gpd.GeoSeries([r.geometry], crs=4326)
    w, s, e, n = g.total_bounds
    qks = sorted({quadkey(lo, la) for lo in (w, e) for la in (s, n)})
    vals = []
    for q in qks:
        try:
            with rasterio.open(BASE + q + ".tif", opener=opener) as ds:
                gg = g.to_crs(ds.crs); b = gg.total_bounds
                win = from_bounds(*b, ds.transform).round_offsets().round_lengths()
                win = win.intersection(rasterio.windows.Window(0, 0, ds.width, ds.height))
                a = ds.read(1, window=win)
                m = geometry_mask(gg.geometry, out_shape=a.shape, transform=ds.window_transform(win), invert=True)
                vals.append(a[m])
        except Exception as ex:
            return i, {"erro": str(ex)[:120]}
    v = np.concatenate(vals).astype(np.float32) if vals else np.array([])
    if v.size == 0: return i, {"erro": "sem pixels"}
    return i, {"meta_mean": round(float(v.mean()), 2), "meta_p99": round(float(np.percentile(v, 99)), 2),
               "meta_cob2m": round(float((v >= 2).mean()), 3), "meta_px": int(v.size), "tiles": ",".join(qks)}

res = {}
with ThreadPoolExecutor(NP) as ex:
    for k, (i, d) in enumerate(ex.map(mede, range(len(loc)))):
        res[i] = d; print(f"{k + 1}/{len(loc)} {loc.iloc[i].site} {loc.iloc[i].minyear}: LiDAR média {loc.iloc[i].chm_mean} p99 {loc.iloc[i].chm_perc99} | Meta {d}", flush=True)
for c in ("meta_mean", "meta_p99", "meta_cob2m", "meta_px", "tiles", "erro"):
    loc[c] = [res[i].get(c) for i in range(len(loc))]
loc.drop(columns="geometry").to_csv(os.path.join(PASTA, "validacao_meta_vs_gca.csv"), index=False)
ok = loc[loc.meta_mean.notna()]
for nome, l, m in (("altura média", "chm_mean", "meta_mean"), ("p99", "chm_perc99", "meta_p99")):
    d = ok[m] - ok[l]; c = np.corrcoef(ok[l], ok[m])[0, 1]
    a, b = np.polyfit(ok[m], ok[l], 1)
    print(f"{nome}: viés (Meta − LiDAR) {d.mean():+.2f} m | RMSE {np.sqrt((d ** 2).mean()):.2f} m | r {c:.2f} | LiDAR ≈ {a:.2f}·Meta {b:+.2f}")
