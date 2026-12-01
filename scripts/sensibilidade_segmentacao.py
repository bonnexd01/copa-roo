"""Teste de sensibilidade da segmentação de copas (etapa 11): suavização σ × limiar seed-to-saddle.

Sorteia 150 unidades de 100 m urbanas (dentro da mancha urbana, cobertura > 15 %) e 150 de mata (cobertura > 80 %),
segmenta cada uma com cada combinação e mede copas/ha e diâmetro mediano de copa.
Foi esse teste que mostrou que os valores do tutorial LIS Pro 3D (σ 1,25 m, limiar 1,0 m), pensados para LiDAR de 0,5 m,
fundem copas demais no dossel da Meta, e que levou ao perfil calibrado (σ 0,5 m, limiar 0,5 m).
Uso: python sensibilidade_segmentacao.py <pasta_cidade>   (depois das etapas 08 e 11)
"""
import sys, os, importlib
import numpy as np, geopandas as gpd, rasterio
from scipy import ndimage as ndi
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")
m = importlib.import_module("11_floresta_automacao")
PASTA = sys.argv[1]
un = gpd.read_file(os.path.join(PASTA, "11_floresta", "unidades_100m.gpkg"))
aoi = gpd.read_file(os.path.join(PASTA, "02_preparados", "AOI.gpkg")).to_crs(un.crs).geometry.iloc[0]
urb = un[un.centroid.within(aoi) & (un.cobertura > 0.15)].sample(150, random_state=1)
flo = un[un.cobertura > 0.8].sample(150, random_state=1)
ds = rasterio.open(os.path.join(PASTA, "07_vegetacao", "dossel_1m.tif")); T = ds.transform
def janela(x0, y0, pad=20):
    c0 = int(round((x0 - pad - T.c) / T.a)); r0 = int(round((T.f - (y0 + 100 + pad)) / -T.e))
    return ds.read(1, window=rasterio.windows.Window(c0, r0, 140, 140), boundless=True, fill_value=0)
amostras = {"urbano": [janela(x, y) for x, y in zip(urb.x0, urb.y0)], "mata": [janela(x, y) for x, y in zip(flo.x0, flo.y0)]}
print("cenário              | urbano: copas/ha  diâm. med. (m) | mata: copas/ha  diâm. med. (m)")
for sig in (1.25, 0.75, 0.5):
    for thr in (1.0, 0.5, 0.25, 0.0):
        m.SIGMA, m.THRESHOLD = sig, thr
        lin = []
        for A in amostras.values():
            n, diam = 0, []
            for a in A:
                lab, s = m.segmentar(a)
                if lab is None: continue
                ids = np.unique(lab[lab > 0]); ar = ndi.sum(np.ones_like(lab), lab, ids)
                pm = ndi.maximum_position(a, lab, ids); hm = ndi.maximum(a, lab, ids)
                for k in range(len(ids)):
                    rr, cc = pm[k]
                    if 20 <= rr < 120 and 20 <= cc < 120 and ar[k] >= 2 and 3 <= hm[k] <= 30:
                        n += 1; diam.append(2 * np.sqrt(ar[k] / np.pi))
            lin.append((n / len(A), np.median(diam) if diam else 0))
        rot = " (tutorial)" if (sig, thr) == (1.25, 1.0) else " (calibrado)" if (sig, thr) == (0.5, 0.5) else ""
        print(f"σ={sig:4.2f} limiar={thr:4.2f}{rot:12s} | {lin[0][0]:15.1f} {lin[0][1]:14.1f} | {lin[1][0]:13.1f} {lin[1][1]:14.1f}")
