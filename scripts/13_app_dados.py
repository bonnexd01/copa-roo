"""Etapa 13: dados do aplicativo Copa Roo (mapeamento do dossel de Rondonópolis).

Saídas em <pasta>/../app/copa-roo/data/ (tudo em WGS84, para o MapLibre):
  bairros.geojson        221 bairros do OSM (admin_level 10) com cobertura de copa, copas, copas/ha, altura média do dossel
  espacos_verdes.geojson parques/praças/matas do OSM (com nome) + manchas de dossel ≥ 0,5 ha que o OSM não cobre,
                         batizadas pelo rio mais próximo (mata ciliar) ou pelo bairro (mata/bosque)
  rios.geojson           rios e córregos do OSM
  arvores.json           copas segmentadas fora das matas (etapa 11): [lon, lat, altura m, diâmetro m]
  cobertura.png          cobertura de copa em Web Mercator (alfa = %), também lida pelo app para calcular a sombra em volta
  resumo.json            números da cidade, caixa da imagem, ranking
Uso: python 13_app_dados.py <pasta_cidade> <pasta_app>
"""
import sys, os, json, math
import numpy as np, pandas as pd, geopandas as gpd, rasterio
from rasterio.warp import reproject, Resampling, transform_bounds
from rasterio.transform import from_origin
from rasterio.features import rasterize
from rasterio.crs import CRS
from shapely.geometry import Polygon, LineString, MultiPolygon, shape, mapping
from shapely.ops import polygonize, unary_union, linemerge
from scipy import ndimage as ndi
from PIL import Image
sys.stdout.reconfigure(encoding="utf-8")
PASTA, APP = sys.argv[1], sys.argv[2]
OUT = os.path.join(APP, "data"); os.makedirs(OUT, exist_ok=True)
VEG, FL, BR = (os.path.join(PASTA, p) for p in ("07_vegetacao", "11_floresta", "01_brutos"))
EPSG = 31981

def poligonos_osm(el):
    """way fechado ou relation (outer/inner) -> (Multi)Polygon em 4326, ou None."""
    if el["type"] == "way":
        pts = [(p["lon"], p["lat"]) for p in el.get("geometry", [])]
        return Polygon(pts) if len(pts) > 3 and pts[0] == pts[-1] else None
    fora, dentro = [], []
    for m in el.get("members", []):
        if m.get("type") == "way" and m.get("geometry"):
            ln = LineString([(p["lon"], p["lat"]) for p in m["geometry"]])
            (dentro if m.get("role") == "inner" else fora).append(ln)
    if not fora: return None
    ext = list(polygonize(linemerge(fora)))
    if not ext: return None
    g = unary_union(ext)
    if dentro:
        buracos = list(polygonize(linemerge(dentro)))
        if buracos: g = g.difference(unary_union(buracos))
    return g if not g.is_empty else None

# ---------- rasters de cobertura e altura (4 m) ----------
with rasterio.open(os.path.join(VEG, "cobertura_4m.tif")) as d: cov = d.read(1).astype(np.float32) / 100; T4 = d.transform; crs = d.crs
with rasterio.open(os.path.join(VEG, "altura_4m.tif")) as d: alt = d.read(1).astype(np.float32)
topos = gpd.read_file(os.path.join(FL, "copas_topos.gpkg"))

# ---------- calibração da altura com LiDAR do Global Canopy Atlas (etapa 16) ----------
# 29 levantamentos de LiDAR em savana e floresta seca no Brasil: a Meta acerta a altura média (viés ~ −1,3 m),
# mas achata as copas altas (p99 ~ −6,4 m). A correção usa a reta do p99 e só sobe alturas (h' = max(h, a·h + b)).
GCA_CSV = os.path.join(PASTA, "16_gca", "validacao_meta_vs_gca.csv")
validacao = None
corr_altura = lambda h: np.asarray(h, dtype=float)
if os.path.exists(GCA_CSV):
    _v = pd.read_csv(GCA_CSV).dropna(subset=["meta_mean"])
    a99, b99 = np.polyfit(_v.meta_p99, _v.chm_perc99, 1); am, bm = np.polyfit(_v.meta_mean, _v.chm_mean, 1)
    hmax_cal = float(_v.meta_p99.max())                     # fora da faixa calibrada não extrapola
    corr_altura = lambda h, a=a99, b=b99: np.maximum(np.asarray(h, dtype=float), a * np.minimum(np.asarray(h, dtype=float), hmax_cal) + b)
    d_m, d_99 = _v.meta_mean - _v.chm_mean, _v.meta_p99 - _v.chm_perc99
    validacao = {"fonte": "Global Canopy Atlas (Fischer et al.), LiDAR aerotransportado, CC BY 4.0", "n_locais": int(len(_v)),
                 "biomas": "savana (Cerrado e campos de Roraima) e floresta seca, Brasil", "anos_lidar": f"{int(_v.minyear.min())}–{int(_v.minyear.max())}",
                 "media": {"vies_m": round(float(d_m.mean()), 2), "rmse_m": round(float(np.sqrt((d_m ** 2).mean())), 2), "r": round(float(np.corrcoef(_v.meta_mean, _v.chm_mean)[0, 1]), 2)},
                 "p99": {"vies_m": round(float(d_99.mean()), 2), "rmse_m": round(float(np.sqrt((d_99 ** 2).mean())), 2), "r": round(float(np.corrcoef(_v.meta_p99, _v.chm_perc99)[0, 1]), 2)},
                 "correcao_topo": {"a": round(float(a99), 3), "b": round(float(b99), 3), "regra": "altura ajustada = max(h, a·min(h, h_cal) + b)", "h_cal_meta_m": hmax_cal},
                 "lidar_mais_proximo_km": 312,
                 "pontos": [[round(float(r.meta_mean), 2), round(float(r.chm_mean), 2), round(float(r.meta_p99), 1), round(float(r.chm_perc99), 2), r.site] for r in _v.itertuples()]}
    topos["HEIGHT_meta"] = topos.HEIGHT
    topos["HEIGHT"] = np.round(corr_altura(topos.HEIGHT_meta), 1)
    print("calibração GCA: topo ajustado = max(h, %.2f·h %+.2f) | %d copas subiram, máx %.1f → %.1f m" % (a99, b99, int((topos.HEIGHT > topos.HEIGHT_meta).sum()), topos.HEIGHT_meta.max(), topos.HEIGHT.max()))

def estatisticas(gdf):
    """cobertura %, altura média do dossel (onde há copa), copas e copas/ha para cada polígono (gdf em EPSG local)."""
    lab = rasterize([(g, i + 1) for i, g in enumerate(gdf.geometry)], out_shape=cov.shape, transform=T4, fill=0, dtype="int32")
    idx = np.arange(1, len(gdf) + 1)
    with np.errstate(all="ignore"):
        cob = np.nan_to_num(ndi.mean(cov, lab, idx))
        hm = np.nan_to_num(ndi.mean(np.where(cov > 0.5, alt, np.nan), lab, idx))
        hmed = ndi.sum(np.where(cov > 0.5, alt, 0), lab, idx) / np.maximum(ndi.sum((cov > 0.5).astype(np.float32), lab, idx), 1)
    hmax = ndi.maximum(alt, lab, idx)
    j = gpd.sjoin(topos[["geometry"]], gdf[["geometry"]].reset_index(drop=True).assign(_i=lambda d: d.index), predicate="within")
    n = np.bincount(j["_i"].values, minlength=len(gdf))
    ha = gdf.area.values / 1e4
    jt = gpd.sjoin(topos[["HEIGHT", "geometry"]], gdf[["geometry"]].reset_index(drop=True).assign(_i=lambda d: d.index), predicate="within")
    p90 = jt.groupby("_i").HEIGHT.quantile(0.9).reindex(range(len(gdf)))
    return pd.DataFrame({"altura_topo_m": np.round(p90.values, 1), "cobertura_pct": np.round(100 * cob, 1), "altura_media_m": np.round(hmed, 1), "altura_max_m": hmax.astype(int),
                         "copas": n, "copas_ha": np.round(n / np.maximum(ha, 1e-6), 1), "area_ha": np.round(ha, 2)}, index=gdf.index)

# ---------- bairros (OSM admin_level 10) ----------
els = json.load(open(os.path.join(BR, "osm_bairros_poligonos.json"), encoding="utf-8"))["elements"]
rows = []
for el in els:
    t = el.get("tags", {})
    if t.get("admin_level") != "10" or "name" not in t: continue
    g = poligonos_osm(el)
    if g is not None and g.is_valid is False: g = g.buffer(0)
    if g is not None and not g.is_empty: rows.append({"nome": t["name"], "geometry": g})
bai = gpd.GeoDataFrame(rows, crs=4326).to_crs(EPSG)
bai = bai[bai.area > 2000].reset_index(drop=True)
bai = bai.join(estatisticas(bai))
bai["copa_ha"] = np.round(bai.area_ha * bai.cobertura_pct / 100, 1)
bai["rank_cobertura"] = bai.cobertura_pct.rank(ascending=False, method="min").astype(int)
print("bairros: %d | cobertura mediana %.1f%% (mín %.1f, máx %.1f)" % (len(bai), bai.cobertura_pct.median(), bai.cobertura_pct.min(), bai.cobertura_pct.max()))

# ---------- rios ----------
verde_agua = json.load(open(os.path.join(VEG, "osm_verde_agua.json"), encoding="utf-8"))["elements"]
rios = []
for el in verde_agua:
    t = el.get("tags", {})
    if t.get("waterway") in ("river", "stream", "canal") and el["type"] == "way" and len(el.get("geometry", [])) > 1:
        rios.append({"nome": t.get("name", ""), "tipo": t["waterway"], "geometry": LineString([(p["lon"], p["lat"]) for p in el["geometry"]])})
rios = gpd.GeoDataFrame(rios, crs=4326)
rios_loc = rios.to_crs(EPSG)

# ---------- espaços verdes ----------
TIPO = {("leisure", "park"): "Parque ou praça", ("leisure", "garden"): "Jardim", ("leisure", "nature_reserve"): "Reserva natural",
        ("boundary", "protected_area"): "Área protegida", ("landuse", "forest"): "Mata", ("natural", "wood"): "Mata",
        ("natural", "scrub"): "Cerrado / capoeira", ("natural", "grassland"): "Campo", ("natural", "wetland"): "Área úmida",
        ("landuse", "grass"): "Gramado", ("landuse", "meadow"): "Gramado", ("landuse", "recreation_ground"): "Área de lazer",
        ("landuse", "village_green"): "Praça"}
ev = []
for el in verde_agua:
    t = el.get("tags", {})
    tipo = next((v for (k, val), v in TIPO.items() if t.get(k) == val), None)
    if not tipo: continue
    g = poligonos_osm(el)
    if g is None: continue
    if not g.is_valid: g = g.buffer(0)
    ev.append({"nome": t.get("name", ""), "tipo": tipo, "origem": "OpenStreetMap", "geometry": g})
ev = gpd.GeoDataFrame(ev, crs=4326).to_crs(EPSG)
ev = ev[ev.area >= 300].reset_index(drop=True)
man = gpd.read_file(os.path.join(VEG, "manchas_vegetacao.gpkg")).to_crs(EPSG)
osm_u = unary_union(ev.geometry.values) if len(ev) else None
if osm_u is not None:
    frac = man.geometry.intersection(osm_u).area / man.area
    man = man[frac < 0.5].copy()
man = gpd.GeoDataFrame({"nome": "", "tipo": "", "origem": "Dossel Meta/WRI (cobertura ≥ 50 %)", "geometry": man.geometry.values}, crs=EPSG)
# batismo: rio a até 60 m -> mata ciliar; senão mata (≥ 5 ha) ou bosque, com o bairro de maior sobreposição
rn = rios_loc[rios_loc.nome != ""]
pr = gpd.sjoin_nearest(man[["geometry"]].reset_index(), rn[["nome", "geometry"]], how="left", max_distance=60, distance_col="d")
pr = pr.sort_values("d").drop_duplicates("index").set_index("index")
cent = man.geometry.representative_point()
bj = gpd.sjoin(gpd.GeoDataFrame(geometry=cent, crs=EPSG).reset_index(), bai[["nome", "geometry"]], predicate="within", how="left").drop_duplicates("index").set_index("index")
perto = gpd.sjoin_nearest(gpd.GeoDataFrame(geometry=cent, crs=EPSG).reset_index(), bai[["nome", "geometry"]], how="left", max_distance=3000).drop_duplicates("index").set_index("index")
bj["nome"] = [n if isinstance(n, str) else (("perto de " + perto.loc[i, "nome"]) if i in perto.index and isinstance(perto.loc[i, "nome"], str) else None)
              for i, n in zip(bj.index, bj.nome)]
nomes = []
for i, g in man.geometry.items():
    rio = pr.loc[i, "nome"] if i in pr.index and isinstance(pr.loc[i, "nome"], str) else None
    bairro = bj.loc[i, "nome"] if i in bj.index and isinstance(bj.loc[i, "nome"], str) else None
    ha = g.area / 1e4
    if rio: tipo, nome = "Mata ciliar", f"Mata ciliar do {rio}" if not rio.lower().startswith(("córrego", "rio", "ribeirão")) else f"Mata ciliar – {rio}"
    elif ha >= 5: tipo, nome = "Mata", f"Mata{' – ' + bairro if bairro else ''}"
    else: tipo, nome = "Bosque", f"Bosque{' – ' + bairro if bairro else ''}"
    nomes.append((tipo, nome))
man["tipo"] = [t for t, _ in nomes]; man["nome"] = [n for _, n in nomes]
ev.loc[ev.nome == "", "nome"] = ev.loc[ev.nome == "", "tipo"] + " sem nome"
esp = pd.concat([ev, man], ignore_index=True)
esp = gpd.GeoDataFrame(esp, crs=EPSG)
caixa = gpd.GeoSeries([Polygon.from_bounds(*rasterio.transform.array_bounds(*cov.shape, T4)[::-1][::-1])], crs=EPSG) if False else None
with rasterio.open(os.path.join(VEG, "cobertura_4m.tif")) as d: b = d.bounds
from shapely.geometry import box
esp["geometry"] = esp.geometry.intersection(box(*b))
esp = esp[~esp.geometry.is_empty & (esp.area >= 300)].reset_index(drop=True)
esp = esp.join(estatisticas(esp))
aberta = (esp.origem == "OpenStreetMap") & esp.tipo.isin(["Mata", "Cerrado / capoeira"]) & (esp.cobertura_pct < 30)
esp.loc[aberta, "tipo"] = "Vegetação aberta"
esp.loc[aberta & esp.nome.str.endswith("sem nome"), "nome"] = "Vegetação aberta sem nome"
esp["nota"] = np.where(aberta, "No OSM está como mata, mas o dossel medido tem menos de 30 % de copa (campo, pasto ou cerrado aberto).", "")
# nomes repetidos ganham número (Bosque – Vila Aurora I (2) ...)
cont = esp.groupby("nome").cumcount() + 1; tot = esp.groupby("nome").nome.transform("size")
esp.loc[tot > 1, "nome"] = esp.loc[tot > 1, "nome"] + " (" + cont[tot > 1].astype(str) + ")"
bjb = gpd.sjoin(gpd.GeoDataFrame(geometry=esp.geometry.representative_point(), crs=EPSG).reset_index(), bai[["nome", "geometry"]].rename(columns={"nome": "bairro"}), predicate="within", how="left").drop_duplicates("index").set_index("index")
esp["bairro"] = bjb.bairro.reindex(esp.index).fillna("")
esp["id"] = np.arange(1, len(esp) + 1)
print("espaços verdes: %d (%d do OSM, %d manchas de dossel) | %.0f ha" % (len(esp), (esp.origem == "OpenStreetMap").sum(), (esp.origem != "OpenStreetMap").sum(), esp.area_ha.sum()))
print(esp.tipo.value_counts().to_dict())

def salvar(gdf, nome, tol, cols):
    g = gdf[cols + ["geometry"]].copy(); g["geometry"] = g.geometry.simplify(tol)
    g = g.to_crs(4326)
    fc = json.loads(g.to_json(drop_id=True))
    for f in fc["features"]:                                                 # 6 casas decimais (~0,1 m)
        def arred(c): return [arred(x) for x in c] if isinstance(c[0], (list, tuple)) else [round(c[0], 6), round(c[1], 6)]
        f["geometry"]["coordinates"] = arred(f["geometry"]["coordinates"])
    json.dump(fc, open(os.path.join(OUT, nome), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(nome, "%.0f KB" % (os.path.getsize(os.path.join(OUT, nome)) / 1e3))
salvar(bai, "bairros.geojson", 2, ["nome", "area_ha", "cobertura_pct", "altura_media_m", "altura_topo_m", "copas", "copas_ha", "copa_ha", "rank_cobertura"])
salvar(esp, "espacos_verdes.geojson", 3, ["id", "nome", "tipo", "origem", "bairro", "area_ha", "cobertura_pct", "altura_media_m", "altura_topo_m", "altura_max_m", "copas", "nota"])
salvar(rios_loc[rios_loc.tipo != "canal"], "rios.geojson", 3, ["nome", "tipo"])

# ---------- árvores fora das matas ----------
mata = unary_union(esp[esp.tipo.isin(["Mata", "Mata ciliar"]) & (esp.area_ha >= 1)].geometry.values)
top = topos[~topos.within(mata)].copy()
ll = top.to_crs(4326)
arv = [[round(p.x, 6), round(p.y, 6), round(float(h), 1), round(float(dm), 1)] for p, h, dm in zip(ll.geometry, top.HEIGHT, top.DIAMETER) if dm <= 40]
json.dump(arv, open(os.path.join(OUT, "arvores.json"), "w"), separators=(",", ":"))
print("arvores.json: %d copas, %.1f MB" % (len(arv), os.path.getsize(os.path.join(OUT, "arvores.json")) / 1e6))

# ---------- cobertura em Web Mercator (PNG) ----------
w3, s3, e3, n3 = transform_bounds(crs, CRS.from_epsg(3857), *b)
RES3 = 8.0 / math.cos(math.radians(16.47))                          # ~8 m no chão
W3, H3 = int((e3 - w3) / RES3), int((n3 - s3) / RES3)
dst = np.zeros((H3, W3), np.float32)
reproject(cov, dst, src_transform=T4, src_crs=crs, dst_transform=from_origin(w3, n3, RES3, RES3), dst_crs=CRS.from_epsg(3857),
          resampling=Resampling.average, dst_nodata=0)
a8 = np.clip(np.round(dst * 255), 0, 255).astype(np.uint8)
rgba = np.zeros((H3, W3, 4), np.uint8); rgba[..., 0], rgba[..., 1], rgba[..., 2] = 34, 120, 60; rgba[..., 3] = a8
Image.fromarray(rgba, "RGBA").save(os.path.join(OUT, "cobertura.png"), optimize=True)
from pyproj import Transformer
tr = Transformer.from_crs(3857, 4326, always_xy=True)
oeste, norte = tr.transform(w3, n3); leste, sul = tr.transform(e3, s3)
print("cobertura.png %dx%d, %.1f MB" % (W3, H3, os.path.getsize(os.path.join(OUT, "cobertura.png")) / 1e6))

res = json.load(open(os.path.join(VEG, "resumo_vegetacao.json"), encoding="utf-8"))
rf = json.load(open(os.path.join(FL, "resumo_floresta.json"), encoding="utf-8"))
resumo = {"app": "Copa Roo", "versao_dados": "2026-12-01",
          "imagem": {"oeste": oeste, "leste": leste, "norte": norte, "sul": sul, "w": W3, "h": H3, "x0_3857": w3, "y0_3857": n3, "res_3857": RES3},
          "cidade": {"cobertura_mancha_urbana_pct": res["cobertura_mancha_urbana_pct"], "mata_continua_km2": None,
                     "copas_segmentadas": rf["copas"], "copas_mancha_urbana": rf["copas_mancha_urbana"],
                     "bairros": int(len(bai)), "espacos_verdes": int(len(esp)), "area_espacos_verdes_ha": round(float(esp.area_ha.sum()), 1)},
          "ranking_mais_verdes": bai.sort_values("cobertura_pct", ascending=False)[["nome", "cobertura_pct", "copas"]].head(10).to_dict("records"),
          "ranking_menos_verdes": bai[bai.area_ha >= 10].sort_values("cobertura_pct")[["nome", "cobertura_pct", "copas"]].head(10).to_dict("records"),
          "validacao_gca": validacao,
          "fontes": ["Altura calibrada com LiDAR do Global Canopy Atlas (Fischer et al.), CC BY 4.0",
                     "Dossel: Meta/WRI High Resolution Canopy Height (Tolan et al. 2024), CC BY 4.0, imagem Maxar ~2018–2020",
                     "Copas: segmentação automatizada (LIS Pro 3D Forestry ALS adaptado)",
                     "Bairros, parques, praças, rios: © colaboradores do OpenStreetMap (ODbL)",
                     "Mapa de fundo: OpenFreeMap / OpenMapTiles © OpenStreetMap"]}
vm = os.path.join(PASTA, "09_vegetacao_visual", "data", "veg_meta.json")
if os.path.exists(vm): resumo["cidade"]["mata_continua_km2"] = json.load(open(vm))["dossel_km2"]
json.dump(resumo, open(os.path.join(OUT, "resumo.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(resumo["ranking_mais_verdes"][:5], ensure_ascii=False)); print(json.dumps(resumo["ranking_menos_verdes"][:5], ensure_ascii=False))
