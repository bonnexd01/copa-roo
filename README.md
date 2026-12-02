<p align="center"><img src="icones/icone-192.png" width="96" alt="Copa Roo"></p>

# Copa Roo: o dossel de Rondonópolis

**Abrir o app:** [copa-roo.vercel.app](https://copa-roo.vercel.app). Cópia no GitHub Pages: [bonnexd01.github.io/copa-roo](https://bonnexd01.github.io/copa-roo/).

**Copa Roo** é um aplicativo de celular, que abre no navegador e pode ser instalado na tela inicial, sobre o dossel de Rondonópolis (MT). O nome junta a *copa* das árvores com *Roo*, o apelido da cidade.

Abra o app, toque em 📍 ou em qualquer ponto do mapa e ele responde:

- **Em qual espaço verde você está:** praça, parque, mata ciliar, mata ou bosque, com área, cobertura de copa, altura média do dossel e número de copas medidas.
- **Em qual bairro você está** e a posição dele no ranking de cobertura de copa.
- **Quanta sombra de árvore existe em volta:** a parte do chão sob copa num raio de 100 m, mais as copas isoladas a até 50 m.
- **Onde fica o verde mais perto e a praça ou parque mais perto,** com distância, direção e o botão "Ir a pé".

As outras abas trazem o mapeamento da cidade:

- **Bairros:** ranking dos 221 bairros por cobertura de copa, com a ficha de cada um e os espaços verdes que ele tem.
- **Espaços verdes:** 632 espaços (cerca de 12 mil ha) com filtros. Parques e praças vêm do OSM; matas ciliares, matas e bosques vêm do dossel medido.
- **Mapa:** sombra de copa, espaços verdes por tipo, bairros, rios e, de perto (zoom 15 ou mais), 64 mil árvores fora das matas desenhadas no tamanho real da copa.
- **Satélite em tempo real (padrão):** imagem Esri World Imagery carregada em tiles enquanto o mapa se move, com sombreamento do relevo (AWS Terrain Tiles). É a mesma técnica do [fragconn-3d-bhsl](https://bonnexd01.github.io/fragconn-3d-bhsl/). O botão **Mapa** troca para o mapa de ruas (OpenFreeMap).
- **3D:** relevo do terreno (Terrarium, exagero ×1,8), câmera inclinada e céu, com as camadas do dossel por cima.

A localização é usada só no aparelho e não é enviada a nenhum servidor.

## Números de Rondonópolis

| | |
|---|---|
| Mancha urbana sob copa | 12,8% |
| Copas segmentadas | 159.497 |
| Bairros (OSM) | 221; cobertura de 0,1% a 42,2%, mediana de 12,8% |
| Mais verdes | Eliérica (42,2%), Chácara N. Sra. da Guia (41,1%), Vila Goulart (40,7%) |
| Menos verdes (≥ 10 ha) | Residencial Três Américas e Jardim Residencial Sunflower (0,1%) |

Os bairros quase sem copa são loteamentos novos. A imagem do dossel (2018–2020) pode ser anterior às árvores plantadas neles, ou até ao próprio bairro.

## Como foi feito

O processo completo está em **[docs/COMO_FOI_FEITO.md](docs/COMO_FOI_FEITO.md)**: dados, etapas, calibração, figuras de conferência, problemas corrigidos e limites. O código de todas as etapas está em [`scripts/`](scripts), e um único comando reproduz os dados do app:

```
pip install -r scripts/requirements.txt
python scripts/rodar_copa_roo.py trabalho/rondonopolis .
```

Resumo:


1. **Dossel:** Meta/WRI High Resolution Canopy Height (Tolan et al. 2024), 1 m, CC BY 4.0. É o resultado de uma IA aplicada a imagens Maxar de 2018–2020, lido por HTTP Range só na caixa da cidade.
2. **Copas:** automação da análise florestal do LIS Pro 3D (Forestry ALS) adaptada ao CHM: unidades de 100 m com borda de 20 m, segmentação *seed to saddle* calibrada (σ = 0,5 m, limiar 0,5 m) e Tree Shape Metrics.
3. **Espaços verdes:**
   - Polígonos do OSM (parques, praças, matas, gramados, área protegida).
   - Manchas de dossel com ≥ 50% de copa e ≥ 0,5 ha que o OSM não cobre. Elas são batizadas como *mata ciliar* quando estão a até 60 m de um rio com nome; nos outros casos, como *mata* (≥ 5 ha) ou *bosque*, com o bairro em que ficam ou o mais próximo.
   - Matas do OSM com menos de 30% de copa medida viram "Vegetação aberta", com uma nota.
4. **Calibração com LiDAR:** as alturas foram comparadas com LiDAR do **Global Canopy Atlas** em 29 levantamentos de savana e floresta seca no Brasil. A Meta acerta a média (−1,3 m), mas achata as copas altas (−6,4 m), por isso a altura das árvores é ajustada.
5. **Bairros:** limites `admin_level` 10 do OSM. A malha oficial do IBGE (Censo 2022) não foi alcançada nesta rede.
6. **Sombra em volta:** o app lê a camada de cobertura (PNG em Web Mercator, 8 m) e tira a média num raio de 100 m.

Scripts: `01`–`02` (dados e mancha urbana), `07`–`08` (dossel), `11` (análise florestal), `13` (dados do app), `rodar_copa_roo.py` (tudo em sequência) e `sensibilidade_segmentacao.py` (calibração).

## Limites

- A copa é de 2018–2020. Árvores plantadas ou cortadas depois disso não aparecem.
- O modelo erra a altura em cerca de 2–3 m e não vê arbustos nem gramados.
- Dentro de mata fechada as copas não se separam: ali o número é de copas visíveis, não de árvores.
- Os limites de bairro do OSM podem diferir dos oficiais da prefeitura.

## Rodar o app localmente

```
python -m http.server 8769
```

Rode o comando dentro desta pasta e abra `http://localhost:8769`. O GPS só funciona em `https` ou em `localhost`.

## Fontes e licenças

- Dossel: Meta/WRI (CC BY 4.0).
- LiDAR de validação: Global Canopy Atlas, Fischer et al. (CC BY 4.0).
- Bairros, praças, parques e rios: © colaboradores do OpenStreetMap (ODbL). Os dados derivados (`data/*.geojson`) também são ODbL.
- Mapa de fundo: [OpenFreeMap](https://openfreemap.org) / OpenMapTiles.
- Satélite: Esri World Imagery (© Esri, Maxar, Earthstar Geographics), com atribuição na tela. Ele vai até o zoom 17 nesta região.
- Relevo: AWS Terrain Tiles (SRTM e outras fontes).
- Biblioteca: MapLibre GL JS (BSD-3).

Feito por **Canopy Forest · Cerrado**.
