"""Etapa 08 (Vegetação 3D): árvores individuais, cobertura e manchas a partir do dossel de 1 m.

Árvores (método clássico de topos em CHM, "local maximum filter" com janela variável, como lidR::lmf):
  CHM suavizado (gaussiana σ = 1 px) -> topo = pixel igual ao máximo da janela, janela 3/5/7/9 m conforme a altura,
  altura ≥ H_MIN; topos empatados num platô viram um só (centroide). Altura = máximo bruto 3×3.
  Topos acima de H_MAX (30 m) são descartados como suspeitos e gravados em topos_suspeitos.gpkg.
  Raio da copa = 0,55 × distância ao vizinho mais próximo, entre 1 m e o teto alométrico 0,8 + 0,2·h (máx. 8 m).
Cobertura arbórea: pixel com mediana 3×3 ≥ H_COB -> fração em células de 4 m (cobertura_4m.tif) e altura máxima (altura_4m.tif).
Manchas: células de 4 m com ≥ 50 % de cobertura, poligonizadas, ≥ 0,5 ha (manchas_vegetacao.gpkg).
Estatística por unidade de 250 m do modelo da cidade (cobertura_unidades.gpkg).

Uso: python 08_vegetacao_processar.py <pasta_cidade>
"""
import sys, os, json, time
import numpy as np, geopandas as gpd, pandas as pd, rasterio
from scipy import ndimage as ndi
from scipy.spatial import cKDTree
from rasterio.features import shapes, rasterize
from rasterio.transform import Affine
from shapely.geometry import shape
sys.stdout.reconfigure(encoding="utf-8")

PASTA = sys.argv[1]
VEG = os.path.join(PASTA, "07_vegetacao")
H_MIN = 3        # m: menor topo considerado árvore (abaixo disso é arbusto/gramínea para o modelo)
H_COB = 2        # m: limiar de cobertura arbórea
H_MAX = 30       # m: acima disso o topo é descartado como suspeito (conferido em 01/12/2026: os de 40–48 m caem em pasto/lavoura)
TILE, PAD, B = 2048, 16, 4   # bloco de processamento, borda, fator 1 m -> 4 m

ds = rasterio.open(os.path.join(VEG, "dossel_1m.tif"))
Hh, Ww, T = ds.height, ds.width, ds.transform
cov4 = np.zeros((Hh // B, Ww // B), np.float32); alt4 = np.zeros_like(cov4, dtype=np.uint8)
X, Y, HT = [], [], []
t0 = time.time()
for r0 in range(0, Hh, TILE):
    for c0 in range(0, Ww, TILE):
        rr0, cc0 = max(0, r0 - PAD), max(0, c0 - PAD)
        rr1, cc1 = min(Hh, r0 + TILE + PAD), min(Ww, c0 + TILE + PAD)
        a = ds.read(1, window=rasterio.windows.Window(cc0, rr0, cc1 - cc0, rr1 - rr0))
        if a.max() < H_COB: continue
        # cobertura e altura em 4 m (só o miolo do bloco)
        med = ndi.median_filter(a, 3)
        ir0, ic0 = r0 - rr0, c0 - cc0
        core_m = med[ir0:ir0 + TILE, ic0:ic0 + TILE]; core_a = a[ir0:ir0 + TILE, ic0:ic0 + TILE]
        h4, w4 = core_m.shape[0] // B, core_m.shape[1] // B
        if h4 and w4:
            m = (core_m[:h4 * B, :w4 * B] >= H_COB).reshape(h4, B, w4, B).mean((1, 3))
            mx = core_a[:h4 * B, :w4 * B].reshape(h4, B, w4, B).max((1, 3))
            cov4[r0 // B:r0 // B + h4, c0 // B:c0 // B + w4] = m
            alt4[r0 // B:r0 // B + h4, c0 // B:c0 // B + w4] = mx
        # topos de árvore
        s = ndi.gaussian_filter(a.astype(np.float32), 1.0)
        top = np.zeros(a.shape, bool)
        for ws, lo, hi in ((3, H_MIN, 5), (5, 5, 10), (7, 10, 18), (9, 18, 255)):
            mf = ndi.maximum_filter(s, size=ws)
            top |= (s >= mf - 1e-4) & (s >= lo) & (s < hi)
        top &= a >= H_MIN
        lab, n = ndi.label(top)
        if n == 0: continue
        cen = np.array(ndi.center_of_mass(top, lab, np.arange(1, n + 1)))
        hmax = ndi.maximum_filter(a, 3)
        rr = np.round(cen[:, 0]).astype(int); cc = np.round(cen[:, 1]).astype(int)
        dentro = (rr >= ir0) & (rr < ir0 + TILE) & (cc >= ic0) & (cc < ic0 + TILE)
        rr, cc = rr[dentro], cc[dentro]
        gx, gy = T * (cc + cc0 + 0.5, rr + rr0 + 0.5)
        X.append(np.asarray(gx)); Y.append(np.asarray(gy)); HT.append(hmax[rr, cc])
    print("linha %d/%d  árvores até aqui: %d  (%.0f s)" % (r0 // TILE + 1, -(-Hh // TILE), sum(map(len, X)), time.time() - t0))
X, Y, HT = np.concatenate(X), np.concatenate(Y), np.concatenate(HT).astype(np.float32)
susp = HT > H_MAX
gpd.GeoDataFrame({"altura_m": HT[susp]}, geometry=gpd.points_from_xy(X[susp], Y[susp]), crs=ds.crs).to_file(os.path.join(VEG, "topos_suspeitos.gpkg"))
print("topos suspeitos (> %d m) descartados: %d" % (H_MAX, susp.sum()))
X, Y, HT = X[~susp], Y[~susp], HT[~susp]
nn, _ = cKDTree(np.c_[X, Y]).query(np.c_[X, Y], k=2)
R = np.clip(0.55 * nn[:, 1], 1.0, np.minimum(0.8 + 0.2 * HT, 8.0)).astype(np.float32)
np.savez_compressed(os.path.join(VEG, "arvores.npz"), x=X, y=Y, h=HT, r=R)
print("árvores: %d | altura p50 %.0f p95 %.0f max %.0f m | raio p50 %.1f m" % (len(X), np.median(HT), np.percentile(HT, 95), HT.max(), np.median(R)))

T4 = T * Affine.scale(B)
prof = dict(driver="GTiff", width=cov4.shape[1], height=cov4.shape[0], count=1, crs=ds.crs, transform=T4, compress="deflate")
with rasterio.open(os.path.join(VEG, "cobertura_4m.tif"), "w", dtype="uint8", **prof) as o: o.write(np.round(cov4 * 100).astype(np.uint8), 1)
with rasterio.open(os.path.join(VEG, "altura_4m.tif"), "w", dtype="uint8", **prof) as o: o.write(alt4, 1)

# manchas de vegetação (≥ 50 % de cobertura em 4 m), poligonizadas
mask = ndi.binary_opening(cov4 >= 0.5, iterations=1)
geoms = [shape(g) for g, v in shapes(mask.astype(np.uint8), mask=mask, transform=T4) if v == 1]
man = gpd.GeoDataFrame(geometry=geoms, crs=ds.crs)
man = man[man.area >= 5000].copy()
man["geometry"] = man.simplify(3)
lab = rasterize([(g, i + 1) for i, g in enumerate(man.geometry)], out_shape=cov4.shape, transform=T4, fill=0, dtype="int32")
idx = np.arange(1, len(man) + 1)
man["area_ha"] = (man.area / 1e4).round(2)
man["altura_media_m"] = np.round(ndi.mean(alt4, lab, idx), 1)
man["altura_max_m"] = ndi.maximum(alt4, lab, idx).astype(int)
cel = np.c_[np.floor((X - T4.c) / T4.a).astype(int), np.floor((Y - T4.f) / T4.e).astype(int)]
ok = (cel[:, 0] >= 0) & (cel[:, 0] < cov4.shape[1]) & (cel[:, 1] >= 0) & (cel[:, 1] < cov4.shape[0])
lab_arv = np.zeros(len(X), int); lab_arv[ok] = lab[cel[ok, 1], cel[ok, 0]]
cont = np.bincount(lab_arv, minlength=len(man) + 1)
man["n_arvores"] = cont[1:]
man = man.sort_values("area_ha", ascending=False).reset_index(drop=True); man["id_mancha"] = np.arange(1, len(man) + 1)
man.to_file(os.path.join(VEG, "manchas_vegetacao.gpkg"))

# cobertura por unidade de 250 m (as mesmas do modelo da cidade) e na mancha urbana
un = gpd.read_file(os.path.join(PASTA, "02_preparados", "unidades.gpkg"))
aoi = gpd.read_file(os.path.join(PASTA, "02_preparados", "AOI.gpkg")).geometry.iloc[0]
labu = rasterize([(g, i + 1) for i, g in enumerate(un.geometry)], out_shape=cov4.shape, transform=T4, fill=0, dtype="int32")
iu = np.arange(1, len(un) + 1)
un["cobertura_pct"] = np.round(100 * np.nan_to_num(ndi.mean(cov4, labu, iu)), 1)
un["px"] = ndi.sum(np.ones_like(cov4), labu, iu)
un = un[un.px > 0].drop(columns="px")
un.to_file(os.path.join(VEG, "cobertura_unidades.gpkg"))
m_aoi = rasterize([(aoi, 1)], out_shape=cov4.shape, transform=T4, fill=0, dtype="uint8").astype(bool)
pt_aoi = gpd.GeoSeries(gpd.points_from_xy(X, Y), crs=ds.crs).within(aoi).values
res = {"caixa_km2": round(cov4.size * 16 / 1e6, 1), "cobertura_caixa_pct": round(100 * float(cov4.mean()), 1),
       "mancha_urbana_km2": round(m_aoi.sum() * 16 / 1e6, 1), "cobertura_mancha_urbana_pct": round(100 * float(cov4[m_aoi].mean()), 1),
       "arvores_total": int(len(X)), "arvores_mancha_urbana": int(pt_aoi.sum()),
       "altura_arvores_m": {k: round(float(np.percentile(HT, q)), 1) for k, q in (("p50", 50), ("p90", 90), ("p99", 99))} | {"max": float(HT.max())},
       "topos_suspeitos_descartados": int(susp.sum()),
       "manchas": int(len(man)), "maior_mancha_ha": float(man.area_ha.max()) if len(man) else 0,
       "fonte": "Meta/WRI High Resolution Canopy Height Maps v1 (Tolan et al. 2024), CC BY 4.0; imagem Maxar ~2018-2020"}
json.dump(res, open(os.path.join(VEG, "resumo_vegetacao.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(json.dumps(res, indent=1, ensure_ascii=False))
