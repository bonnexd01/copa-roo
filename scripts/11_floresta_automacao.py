"""Etapa 11: automação da análise florestal (LIS Pro 3D, tutoriais Forestry ALS 03 e 04) aplicada ao dossel de 1 m.

Como no tutorial 04_automate-forestry-analysis (02_data_processing.py):
  - unidades de processamento de 100 m (TILE_SIZE_PROCESSING) com 20 m de borda (OVERLAP), uma tarefa por unidade,
    em paralelo (Run_Parallel_Tasks -> multiprocessing.Pool);
  - CHM suavizado por filtro gaussiano (SAGA: KERNEL_RADIUS=5 células de 0,5 m, SIGMA=50 % do raio
    -> aqui: raio 2,5 m e desvio 1,25 m em células de 1 m);
  - Single Tree Derivation, método "seed to saddle difference", THRESHOLD = 1,0 m:
    sementes = máximos locais do CHM suavizado; bacias por watershed; duas copas vizinhas se fundem quando
    (semente mais baixa − colo entre elas) < 1,0 m;
  - Tree Shape Metrics sobre o CHM NÃO suavizado: HEIGHT, AREA, RADIUS, DIAMETER, topo, centroide, contorno
    (MIN_AREA = 2 m², contornos suavizados); altura média da copa (equivalente a dz_mean do Feature_Statistics);
  - UniqueID = id local + índice da unidade × 100000;
  - remoção da borda: a árvore fica só na unidade que contém o topo (Tree_Segment_Aware_Overlap_Removal).

Diferenças obrigatórias (não há nuvem de pontos):
  - o CHM já vem pronto (Meta/WRI, 1 m) — os passos DTM/DSM/nDSM/dz do tutorial não se aplicam;
  - sem classificação ASPRS: "vegetação" = CHM suavizado ≥ 2 m; árvore = topo ≥ 3 m; topos > 30 m descartados (ver etapa 08).

Acrescentado (conceito do lidar-mangrove-canopy: métricas por área): por unidade de 100 m —
  árvores/ha, altura média e p95 das copas, cobertura (CHM ≥ 2 m), fração de clareira (1 − cobertura), área média de copa.

Uso: python 11_floresta_automacao.py <pasta_cidade> [n_processos]
Saída: <pasta>/11_floresta/{copas_topos.gpkg, copas_contornos.gpkg, unidades_100m.gpkg, resumo_floresta.json, log.txt}
"""
import sys, os, json, time, math
import numpy as np, pandas as pd, geopandas as gpd, rasterio
from scipy import ndimage as ndi
from rasterio.features import shapes
from shapely.geometry import shape, box
from multiprocessing import Pool

TILE = 100          # m  (TILE_SIZE_PROCESSING)
OVERLAP = 20        # m
SIGMA = 1.25        # m  (SAGA SIGMA=50 % de KERNEL_RADIUS=2,5 m) — perfil "tutorial"; o padrão de execução é "calibrado"
RAIO_K = 2.5        # m
THRESHOLD = 1.0     # m  seed to saddle difference
MIN_AREA = 2        # m²
H_VEG, H_ARV, H_MAX = 2.0, 3.0, 30.0
ESTR = np.ones((3, 3), int)

_ds = None
def _init(caminho, sigma, limiar):
    global _ds, SIGMA, THRESHOLD
    _ds = rasterio.open(caminho); SIGMA, THRESHOLD = sigma, limiar

def segmentar(a):
    """CHM (uint8, m) -> rótulos de copa após seed-to-saddle; devolve (lab, s)."""
    s = ndi.gaussian_filter(a.astype(np.float32), SIGMA, truncate=RAIO_K / SIGMA)
    veg = s >= H_VEG
    pico = (s >= ndi.maximum_filter(s, 3) - 1e-4) & (s >= H_ARV) & veg
    mk, nm = ndi.label(pico, structure=ESTR)                       # platô de pico = uma semente
    if nm == 0: return None, s
    custo = np.where(veg, 60000 - np.round(s * 100), 65535).astype(np.uint16)
    lab = ndi.watershed_ift(custo, mk.astype(np.int32), structure=ESTR); lab[~veg] = 0
    # altura de cada semente e colo (passagem mais alta) entre cada par de bacias vizinhas
    hs = np.zeros(nm + 1, np.float32); hs[1:] = ndi.maximum(s, mk, np.arange(1, nm + 1))
    pares = []
    H, W = lab.shape
    viz = {(0, 1): ((slice(0, H), slice(0, W - 1)), (slice(0, H), slice(1, W))),        # direita
           (1, 0): ((slice(0, H - 1), slice(0, W)), (slice(1, H), slice(0, W))),        # baixo
           (1, 1): ((slice(0, H - 1), slice(0, W - 1)), (slice(1, H), slice(1, W))),    # diagonal ↘
           (1, -1): ((slice(0, H - 1), slice(1, W)), (slice(1, H), slice(0, W - 1)))}   # diagonal ↙
    for ia, ib in viz.values():
        A, B, SA, SB = lab[ia], lab[ib], s[ia], s[ib]
        m = (A > 0) & (B > 0) & (A != B)
        if m.any(): pares.append(np.c_[np.minimum(A[m], B[m]), np.maximum(A[m], B[m]), np.minimum(SA[m], SB[m])])
    if pares:
        P = pd.DataFrame(np.vstack(pares), columns=["a", "b", "colo"]).groupby(["a", "b"], as_index=False).colo.max()
        P = P.sort_values("colo", ascending=False)
        pai = np.arange(nm + 1); topo = hs.copy()
        def raiz(x):
            while pai[x] != x: pai[x] = pai[pai[x]]; x = pai[x]
            return x
        for a_, b_, colo in P.itertuples(index=False):
            ra, rb = raiz(int(a_)), raiz(int(b_))
            if ra == rb: continue
            if min(topo[ra], topo[rb]) - colo < THRESHOLD:           # seed to saddle difference
                if topo[ra] < topo[rb]: ra, rb = rb, ra
                pai[rb] = ra
        mapa = np.array([raiz(i) for i in range(nm + 1)]); mapa[0] = 0
        lab = mapa[lab]
    return lab, s

def processar(args):
    ui, x0, y0 = args
    T = _ds.transform
    c0 = int(round((x0 - OVERLAP - T.c) / T.a)); r0 = int(round((T.f - (y0 + TILE + OVERLAP)) / -T.e))
    n = TILE + 2 * OVERLAP
    a = _ds.read(1, window=rasterio.windows.Window(c0, r0, n, n), boundless=True, fill_value=0)
    nucleo = (slice(OVERLAP, OVERLAP + TILE), slice(OVERLAP, OVERLAP + TILE))
    an = a[nucleo]
    unid = {"ui": ui, "x0": x0, "y0": y0, "cobertura": float((ndi.median_filter(a, 3)[nucleo] >= H_VEG).mean()), "n": 0}
    if a.max() < H_ARV: return unid, [], []
    lab, s = segmentar(a)
    if lab is None: return unid, [], []
    ids = np.unique(lab[lab > 0])
    area = ndi.sum(np.ones_like(lab), lab, ids)
    hmax = ndi.maximum(a, lab, ids); hmed = ndi.mean(a, lab, ids)
    pmax = ndi.maximum_position(a, lab, ids); cen = ndi.center_of_mass(np.ones_like(lab), lab, ids)
    tr = rasterio.windows.transform(rasterio.windows.Window(c0, r0, n, n), T)
    arvs, manter = [], {}
    for k, i in enumerate(ids):
        rr, cc = pmax[k]
        if not (OVERLAP <= rr < OVERLAP + TILE and OVERLAP <= cc < OVERLAP + TILE): continue   # topo fora do núcleo
        if area[k] < MIN_AREA or hmax[k] < H_ARV: continue
        if hmax[k] > H_MAX: continue                                                            # pico suspeito (etapa 08)
        tx, ty = tr * (cc + 0.5, rr + 0.5); gx, gy = tr * (cen[k][1] + 0.5, cen[k][0] + 0.5)
        uid = int(i) + ui * 100000
        r = math.sqrt(area[k] / math.pi)
        arvs.append((uid, tx, ty, gx, gy, float(hmax[k]), round(float(hmed[k]), 2), float(area[k]), round(r, 2), round(2 * r, 2)))
        manter[int(i)] = uid
    contornos = []
    if manter:
        sub = np.where(np.isin(lab, list(manter)), lab, 0).astype(np.int32)
        for g, v in shapes(sub, mask=sub > 0, transform=tr, connectivity=8):
            contornos.append((manter[int(v)], shape(g).simplify(0.5)))                          # SMOOTH_BOUNDARIES
    hs = [t[5] for t in arvs]
    unid.update({"n": len(arvs), "h_media": float(np.mean(hs)) if hs else 0.0, "h_p95": float(np.percentile(hs, 95)) if hs else 0.0,
                 "area_copa_media": float(np.mean([t[7] for t in arvs])) if arvs else 0.0,
                 "chm_p95": float(np.percentile(an, 95))})
    return unid, arvs, contornos

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    PASTA = sys.argv[1]; NP = int(sys.argv[2]) if len(sys.argv) > 2 else max(1, os.cpu_count() - 1)
    # parâmetros: padrão = calibrado para o CHM Meta (ver README); "tutorial" = valores do 02_data_processing.py
    PERFIL = sys.argv[3] if len(sys.argv) > 3 else "calibrado"
    SIGMA, THRESHOLD = {"tutorial": (1.25, 1.0), "calibrado": (0.5, 0.5)}[PERFIL]
    globals().update(SIGMA=SIGMA, THRESHOLD=THRESHOLD)
    VEG = os.path.join(PASTA, "07_vegetacao")
    OUT = os.path.join(PASTA, "11_floresta" if PERFIL == "calibrado" else "11_floresta_tutorial"); os.makedirs(OUT, exist_ok=True)
    print("perfil %s: σ = %.2f m, limiar seed-to-saddle = %.2f m" % (PERFIL, SIGMA, THRESHOLD))
    chm = os.path.join(VEG, "dossel_1m.tif")
    with rasterio.open(chm) as d: b = d.bounds; crs = d.crs
    xs = np.arange(math.ceil(b.left / TILE) * TILE, b.right - TILE + 1e-6, TILE)
    ys = np.arange(math.ceil(b.bottom / TILE) * TILE, b.top - TILE + 1e-6, TILE)
    tarefas = [(i, float(x), float(y)) for i, (y, x) in enumerate((y, x) for y in ys for x in xs)]
    print("unidades de %d m: %d (%d x %d) | %d processos" % (TILE, len(tarefas), len(xs), len(ys), NP))
    t0 = time.time(); U, ARV, CONT = [], [], []
    with Pool(NP, initializer=_init, initargs=(chm, SIGMA, THRESHOLD)) as pool:
        for k, (u, a_, c_) in enumerate(pool.imap_unordered(processar, tarefas, chunksize=64)):
            U.append(u); ARV += a_; CONT += c_
            if (k + 1) % 5000 == 0: print("  %d/%d unidades, %d copas (%.0f s)" % (k + 1, len(tarefas), len(ARV), time.time() - t0))
    print("copas: %d em %.0f s" % (len(ARV), time.time() - t0))
    cols = ["UniqueID", "topo_x", "topo_y", "cent_x", "cent_y", "HEIGHT", "dz_mean", "AREA", "RADIUS", "DIAMETER"]
    df = pd.DataFrame(ARV, columns=cols)
    top = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.topo_x, df.topo_y), crs=crs)
    top.to_file(os.path.join(OUT, "copas_topos.gpkg"))
    cont = gpd.GeoDataFrame({"UniqueID": [c[0] for c in CONT]}, geometry=[c[1] for c in CONT], crs=crs).dissolve("UniqueID").reset_index()
    cont = cont.merge(df[["UniqueID", "HEIGHT", "dz_mean", "AREA", "RADIUS", "DIAMETER"]], on="UniqueID")
    cont.to_file(os.path.join(OUT, "copas_contornos.gpkg"))
    un = pd.DataFrame(U).sort_values("ui")
    un["arvores_ha"] = un.n * (1e4 / TILE ** 2); un["clareira"] = 1 - un.cobertura
    un = gpd.GeoDataFrame(un, geometry=[box(x, y, x + TILE, y + TILE) for x, y in zip(un.x0, un.y0)], crs=crs)
    un.to_file(os.path.join(OUT, "unidades_100m.gpkg"))
    aoi = gpd.read_file(os.path.join(PASTA, "02_preparados", "AOI.gpkg")).to_crs(crs).geometry.iloc[0]
    urb = top.within(aoi).values; u_urb = un.centroid.within(aoi).values
    floresta = un.cobertura >= 0.5
    res = {"metodo": "LIS Pro 3D Forestry ALS (automação) sobre CHM Meta/WRI 1 m; unidades 100 m + 20 m",
           "perfil": PERFIL, "sigma_m": SIGMA, "limiar_seed_to_saddle_m": THRESHOLD,
           "unidades": int(len(un)), "copas": int(len(df)),
           "copas_mancha_urbana": int(urb.sum()),
           "altura_m": {"mediana": float(df.HEIGHT.median()), "p95": float(df.HEIGHT.quantile(.95)), "max": float(df.HEIGHT.max())},
           "area_copa_m2": {"mediana": float(df.AREA.median()), "p95": float(df.AREA.quantile(.95))},
           "diametro_copa_m_mediana": float(df.DIAMETER.median()),
           "arvores_ha": {"caixa": round(float(len(df) / (len(un) * TILE ** 2 / 1e4)), 1),
                          "mancha_urbana": round(float(urb.sum() / (u_urb.sum() * TILE ** 2 / 1e4)), 1),
                          "unidades_florestais(cob>=50%)": round(float(un.loc[floresta, "arvores_ha"].mean()), 1)},
           "cobertura_pct": {"caixa": round(100 * float(un.cobertura.mean()), 1), "mancha_urbana": round(100 * float(un.loc[u_urb, "cobertura"].mean()), 1)},
           "tempo_s": round(time.time() - t0)}
    json.dump(res, open(os.path.join(OUT, "resumo_floresta.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))
