"""Reproduz do zero os dados do Copa Roo.

Etapas (cada uma lê a saída da anterior):
  01_baixar_dados.py       prédios Microsoft ML, limite IBGE, relevo TOPODATA, OpenStreetMap (bairros, ruas, prédios)
  02_preparar.py           SRC SIRGAS 2000 / UTM 21S, mancha urbana (AOI), unidades de 250 m
  07_vegetacao_dados.py    dossel Meta/WRI 1 m na caixa da cidade (HTTP Range) + verde e água do OSM
  08_vegetacao_processar.py cobertura de copa (4 m), manchas de vegetação, topos de árvore
  11_floresta_automacao.py análise florestal automatizada (LIS Pro 3D Forestry ALS adaptado), perfil calibrado
  13_app_dados.py          bairros, espaços verdes, árvores, camada de sombra e resumo do app

Uso: python rodar_copa_roo.py <pasta_de_trabalho> <pasta_do_app> [--de 07]
     (--de pula as etapas anteriores, quando a pasta de trabalho já tem as saídas delas)
Tempo típico: ~10 min, quase todo em download (~200 MB). Precisa de Python 3.12 e do requirements.txt.
"""
import sys, os, subprocess, time
AQUI = os.path.dirname(os.path.abspath(__file__))
TRAB, APP = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
DE = sys.argv[sys.argv.index("--de") + 1] if "--de" in sys.argv else "01"
ETAPAS = [("01", ["01_baixar_dados.py", os.path.join(TRAB, "01_brutos")]),
          ("02", ["02_preparar.py", TRAB]),
          ("07", ["07_vegetacao_dados.py", TRAB]),
          ("08", ["08_vegetacao_processar.py", TRAB]),
          ("11", ["11_floresta_automacao.py", TRAB, str(max(1, (os.cpu_count() or 2) - 1)), "calibrado"]),
          ("13", ["13_app_dados.py", TRAB, APP])]
os.makedirs(TRAB, exist_ok=True)
for cod, args in ETAPAS:
    if cod < DE: continue
    t = time.time(); print(f"\n=== etapa {cod}: {args[0]} ===", flush=True)
    r = subprocess.run([sys.executable, "-u", os.path.join(AQUI, args[0])] + args[1:])
    if r.returncode != 0: sys.exit(f"etapa {cod} falhou (código {r.returncode})")
    print(f"=== etapa {cod} ok em {time.time() - t:.0f} s ===", flush=True)
print("\nDados do app gravados em", os.path.join(APP, "data"))
