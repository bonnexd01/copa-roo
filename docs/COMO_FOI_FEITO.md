# Como o Copa Roo foi feito

Este documento conta como o Copa Roo foi construído: de onde vem cada dado, o que cada etapa faz, quais decisões foram tomadas e por quê, o que deu errado e como foi corrigido, e como reproduzir tudo.

<p align="center"><img src="img/app_cidade_3d.jpg" width="100%" alt="Rondonópolis no Copa Roo, modo 3D sobre o satélite, com matas ciliares e bairros"></p>

## A pergunta

Em uma cidade quente como Rondonópolis, a sombra de árvore é um serviço público. A pergunta do app é simples: **onde estou, quanta copa de árvore tem em volta e onde fica o verde mais perto?** Para responder no celular, era preciso mapear a copa das árvores da cidade inteira, bairro por bairro.

## Visão geral

```mermaid
flowchart LR
  A[01 Baixar dados<br/>prédios, limite, relevo, OSM] --> B[02 Preparar<br/>SIRGAS/UTM 21S, mancha urbana]
  B --> C[07 Dossel 1 m<br/>Meta/WRI por HTTP Range]
  C --> D[08 Cobertura e manchas<br/>topos de árvore]
  D --> E[11 Análise florestal<br/>LIS Pro 3D Forestry ALS adaptado]
  E --> F[13 Dados do app<br/>bairros, espaços verdes, sombra]
  F --> G[Copa Roo<br/>MapLibre + satélite + GPS]
```

Os scripts estão em [`scripts/`](../scripts). O [`rodar_copa_roo.py`](../scripts/rodar_copa_roo.py) roda tudo em sequência.

## Dados

| Dado | Fonte | Licença | Como é acessado |
|---|---|---|---|
| Altura do dossel, 1 m | Meta / World Resources Institute, *High Resolution Canopy Height Maps* (Tolan et al., 2024). IA sobre imagens Maxar de ~2018–2020 | CC BY 4.0 | GeoTIFF público no S3, lido por HTTP Range só nas linhas da caixa da cidade (~107 MB de 488 MB) |
| Contornos de prédios | Microsoft Global ML Building Footprints (2026) | ODbL | tile quadkey z9 |
| Bairros (221), praças, parques, matas, rios | OpenStreetMap (`admin_level` 10, `leisure`, `natural`, `waterway`) | ODbL | Overpass API |
| Limite municipal | IBGE, API de malhas (5107602) | livre | API REST |
| Relevo | TOPODATA/INPE (processamento); AWS Terrain Tiles (app) | livre | GeoTIFF / tiles Terrarium |
| Validação da altura | Global Canopy Atlas (Fischer et al.): 29 levantamentos de LiDAR no Brasil | CC BY 4.0 | catálogo e PMTiles públicos do globalcanopyatlas.org |
| Satélite no app | Esri World Imagery | atribuição na tela | tiles em tempo real |

A malha oficial de bairros do IBGE (Censo 2022) seria a primeira escolha, mas o servidor não respondeu durante o trabalho. Por isso os limites vêm do OpenStreetMap.

## Etapa a etapa

### 01–02: área de estudo

Os prédios do Microsoft ML definem a **mancha urbana**: cada prédio vira um círculo de 150 m, os círculos se fundem, e ficam as partes com pelo menos 0,4 km². O resultado tem 87,5 km² e 112.612 prédios.

A primeira tentativa usou um raio de 60 m e partes de pelo menos 2 km². Ela cortou bairros inteiros e conjuntos habitacionais, e foi refeita. Tudo é processado em SIRGAS 2000 / UTM 21S (EPSG:31981).

### 07: dossel de 1 m

O GeoTIFF da Meta tem 65.536 × 65.536 pixels, uma linha por faixa e nenhuma pirâmide. Ler um recorte exige baixar linhas inteiras, por isso o script lê só as ~14 mil linhas da caixa da cidade (21,6 × 16,1 km) e reprojeta para UTM a 1 m.

### 08: cobertura, manchas e topos

- **Cobertura arbórea:** pixel com altura ≥ 2 m (mediana 3×3), agregado em células de 4 m. Resultado: 12,8% da mancha urbana sob copa.
- **Manchas de vegetação:** células com ≥ 50% de cobertura, poligonizadas, com pelo menos 0,5 ha.
- **Topos de árvore:** máximos locais com janela que cresce com a altura (3, 5, 7 ou 9 m), como no `lmf` do lidR.

**Picos suspeitos.** O modelo da Meta gera "árvores" de 40 a 48 m. As 6 mais altas foram conferidas na imagem de satélite e ficam em pasto e lavoura, onde não existe árvore desse porte. Topos acima de 30 m são descartados e ficam registrados à parte.

<p align="center"><img src="img/qa_topos_suspeitos_esri.jpg" width="90%" alt="As seis árvores mais altas segundo o modelo, marcadas em vermelho sobre imagem de satélite: todas em pasto ou lavoura"><br><sub>As 6 "árvores" mais altas do modelo (40–48 m), sobre imagem © Esri, Maxar, Earthstar Geographics: nenhuma é árvore desse porte.</sub></p>

### 11: análise florestal automatizada

A segmentação das copas segue a automação dos tutoriais **Forestry ALS** do [LIS Pro 3D](https://www.lispro3d.com/tutorials.html#forestry-als) (`02_data_processing.py`), adaptada para um dossel pronto, já que aqui não há nuvem de pontos LiDAR:

| Tutorial (LiDAR) | Aqui (dossel da Meta) |
|---|---|
| Unidades de 100 m com 20 m de borda e `Run_Parallel_Tasks` | Igual: 34.240 unidades em `multiprocessing`, ~1 min |
| DTM, DSM e nDSM a partir da nuvem | Não se aplica: o dossel já é a altura acima do solo |
| `Gaussian_Filter` + `Single_Tree_Derivation` (*seed to saddle difference*) | Watershed (`scipy.ndimage.watershed_ift`) com fusão de bacias quando *semente − colo* < limiar |
| `Tree_Shape_Metrics`: altura, área, raio, diâmetro, topo e contorno | Igual |
| `Tree_Segment_Aware_Overlap_Removal` | A copa fica só na unidade que contém o topo |

**Calibração.** Os valores do tutorial (σ 1,25 m, limiar 1,0 m) foram pensados para LiDAR de 0,5 m. No dossel da Meta, que é mais suave, eles fundem a mata inteira em poucas "árvores". O [teste de sensibilidade](../scripts/sensibilidade_segmentacao.py) varreu 12 combinações em 150 unidades urbanas e 150 de mata:

| σ (m) | limiar (m) | urbano: copas/ha | urbano: diâmetro mediano | mata: copas/ha | mata: diâmetro mediano |
|---|---|---|---|---|---|
| 1,25 | 1,0 *(tutorial)* | 5,4 | 15,6 m | 2,1 | 51,4 m |
| 0,75 | 0,5 | 7,8 | 12,6 m | 7,9 | 10,1 m |
| **0,5** | **0,5** *(usado)* | **8,8** | **10,9 m** | **10,2** | **8,7 m** |
| 0,5 | 0,25 | 8,9 | 10,9 m | 10,2 | 8,7 m |
| 0,5 | 0,0 | 10,7 | 9,6 m | 21,4 | 6,0 m |

Com σ = 0,5 m, a cidade dá praticamente o mesmo resultado com limiar de 0,25 e de 0,5 m, o que indica que a escolha é estável. Na imagem de satélite, os contornos calibrados caem sobre as copas reais e separam melhor os grupos de árvores:

<p align="center"><img src="img/qa_copas_tutorial_vs_calibrado.jpg" width="80%" alt="Contornos de copa em amarelo sobre a imagem de satélite: à esquerda com os parâmetros do tutorial, à direita com os calibrados"><br><sub>Contornos de copa: parâmetros do tutorial (esquerda) e calibrados (direita). Imagem © Esri, Maxar, Earthstar Geographics.</sub></p>

**Limite importante.** Na mata fechada, nenhuma combinação passa de cerca de 21 copas por hectare, enquanto uma mata do Cerrado tem centenas de árvores por hectare. O dossel da Meta não guarda a forma das copas sob dossel contínuo. Por isso, na mata, o app fala em "copas medidas", não em árvores, e só desenha uma a uma as árvores fora das matas.

<p align="center"><img src="img/qa_topos_urbano_vs_mata.jpg" width="90%" alt="Dossel com os topos detectados: no centro urbano as árvores aparecem isoladas; na mata o dossel é um platô contínuo"><br><sub>Esquerda: no centro, as árvores são separáveis. Direita: na mata, o dossel da Meta é um platô.</sub></p>

Resultado: **159.497 copas**, com altura mediana de 9 m e diâmetro mediano de 9,7 m.

### 16: validação e calibração com LiDAR (Global Canopy Atlas)

O [Global Canopy Atlas](https://globalcanopyatlas.org) (Fischer et al., CC BY 4.0) reúne 3.458 levantamentos de LiDAR aerotransportado, com CHM de 1 m. Rondonópolis não tem LiDAR; o levantamento mais próximo fica a 312 km. Mesmo assim, o atlas serve para medir o erro do dossel da Meta em paisagens parecidas.

- **Locais:** os 29 levantamentos brasileiros em savana e floresta seca (transectos EBA/INPE em MT, TO, MA, RO e RR, mais Itapirapuã-GO), de 2015 a 2018.
  - Os contornos foram lidos do `gca-sites.pmtiles` público do site ([`scripts/16_gca_locais.py`](../scripts/16_gca_locais.py), com um decodificador PMTiles/MVT próprio).
  - Os rasters do LiDAR não puderam ser baixados nesta rede (Zenodo e ESA MAAP bloqueados). Por isso a comparação usa os resumos de cada levantamento que o próprio atlas publica: altura média e p99 do `chm_lspikefree`.
- **Comparação:** dentro de cada contorno, o dossel da Meta foi lido e resumido da mesma forma ([`scripts/16_gca_validar_meta.py`](../scripts/16_gca_validar_meta.py); tabela em [`docs/validacao_gca/`](validacao_gca)).

| | Viés (Meta − LiDAR) | RMSE | r | Reta |
|---|---|---|---|---|
| Altura média | −1,3 m | 2,4 m | 0,93 | LiDAR ≈ 1,03 × Meta + 0,96 |
| Copas mais altas (p99) | −6,4 m | 7,1 m | 0,94 | LiDAR ≈ 1,49 × Meta − 4,12 |

**O que entrou no app.** A Meta acerta a média, mas achata as copas altas. A altura de cada árvore e as "copas mais altas" (p90 das copas de cada bairro e espaço verde) passaram a ser **ajustadas** com a reta do p99:
- `h' = max(h, 1,49 · min(h, 27) − 4,12)`.
- A correção só sobe, a partir de ~8 m, e não extrapola além da faixa calibrada (27 m da Meta → 36 m).
- A cobertura e a altura média continuam medidas pela Meta.

**Limites desta calibração:**
- É feita no nível do levantamento (~8 km²), não pixel a pixel.
- O LiDAR (2015–2018) e as imagens da Meta (~2018–2020) não são simultâneos.
- Os locais são savana e floresta seca, não árvores urbanas.

### 13: dados do app

- **Bairros:** cobertura de copa, número de copas e altura média do dossel em cada um dos 221 polígonos.
- **Espaços verdes (632):**
  - Praças, parques e matas do OSM.
  - Manchas de dossel ≥ 0,5 ha que o OSM não cobre. Elas recebem nome automaticamente: *mata ciliar* do rio mais próximo (até 60 m), *mata* (≥ 5 ha) ou *bosque*, com o bairro em que ficam ou o bairro mais próximo.
  - Matas do OSM com menos de 30% de copa medida viram "Vegetação aberta", com uma nota explicando.
- **Camada de sombra:** a cobertura em Web Mercator a ~8 m, num PNG com transparência. O app usa a mesma imagem para calcular a sombra em volta do GPS.

## O app

- **Mapa:** [MapLibre GL JS](https://maplibre.org) 4.7. Fundo do [OpenFreeMap](https://openfreemap.org) ou **satélite Esri em tempo real** com relevo AWS Terrarium e modo **3D** (terreno + céu), a mesma técnica do [fragconn-3d-bhsl](https://bonnexd01.github.io/fragconn-3d-bhsl/).
- **Cálculo no aparelho:** ponto-em-polígono para descobrir o espaço verde e o bairro, média da cobertura num raio de 100 m lida dos pixels do PNG, e distância até o polígono mais próximo (com poda por caixa) para o verde e a praça mais perto. A localização não sai do celular.
- **PWA:** manifesto e *service worker*, para instalar na tela inicial e abrir rápido.
- **Hospedagem:** Vercel ([copa-roo.vercel.app](https://copa-roo.vercel.app)), com deploy automático a cada push, e GitHub Pages.

<p align="center"><img src="img/app_onde_estou_horto.jpg" width="300" alt="Tela do app: você está em Horto Florestal de Rondonópolis, 92% de copa, 16 m de altura média, 164 copas"></p>

## Problemas encontrados no caminho

| Problema | Causa | Correção |
|---|---|---|
| A primeira mancha urbana deixou bairros de fora | O raio de fusão era pequeno demais (60 m) | 150 m e partes ≥ 0,4 km² |
| Matas e lagos mapeados como relação sumiam | A consulta Overpass `out tags geom` não traz os membros das relações | `out geom` |
| O mapa não ia até o bairro escolhido | O `flyTo` com `padding` deixa a margem fixa no MapLibre, e o `fitBounds` seguinte a somava de novo | `setPadding` uma única vez |
| O watershed atribuía pixels ao fundo errado | `watershed_ift` com marcadores negativos de fundo se comporta mal | Área sem vegetação vira barreira de custo máximo e é mascarada depois |
| O satélite mostrava "Map data not yet available" | A Esri não tem o zoom 18 nesta região | Imagem limitada ao zoom 17; o MapLibre amplia nos zooms maiores |

## Limites

- **Data da imagem:** a copa é de 2018–2020. Árvores plantadas ou cortadas depois disso não aparecem, nem loteamentos abertos depois.
- **Precisão do modelo:** o erro de altura é de cerca de 2–3 m, e arbustos e gramados não aparecem.
- **Mata fechada:** as copas não se separam (ver acima).
- **Bairros:** os limites são os do OpenStreetMap, que podem diferir dos oficiais.
- **Validação:** não houve conferência em campo. A validação foi visual, sobre imagem de satélite.

## Reproduzir

```
pip install -r scripts/requirements.txt
python scripts/rodar_copa_roo.py trabalho/rondonopolis .
```

O comando baixa cerca de 200 MB e leva perto de 10 minutos. Os arquivos de `data/` são regravados. Para outra cidade, troque:
- em `01_baixar_dados.py`: a caixa de coordenadas, o código IBGE e a folha TOPODATA;
- em `02_preparar.py` e `13_app_dados.py`: o EPSG da zona UTM;
- em `app.js`: o centro (`LAT0`, `LON0`) e o enquadramento inicial.

O teste de sensibilidade roda à parte: `python scripts/sensibilidade_segmentacao.py trabalho/rondonopolis`.

## Projetos irmãos

- **[Rondonópolis 3D](https://github.com/bonnexd01/rondonopolis-3d):** os 112 mil prédios da cidade em LOD1, com ruas e bairros, seguindo a metodologia *3D City Modelling* do LIS Pro 3D.
- **Rondonópolis Verde 3D:** matas e árvores em 3D sobre o modelo da cidade (ainda não publicado).

## Créditos

- Dossel: Meta/WRI (CC BY 4.0).
- Bairros, praças, parques e rios: © colaboradores do OpenStreetMap (ODbL). Os dados derivados em `data/` também são ODbL.
- Prédios: Microsoft (ODbL).
- Satélite: Esri, Maxar, Earthstar Geographics.
- Mapa de fundo: OpenFreeMap / OpenMapTiles.
- Método de segmentação: adaptado dos tutoriais LIS Pro 3D (LASERDATA).
- Validação da altura: Global Canopy Atlas, Fischer et al. (CC BY 4.0).

Feito por **Canopy Forest · Cerrado**.
