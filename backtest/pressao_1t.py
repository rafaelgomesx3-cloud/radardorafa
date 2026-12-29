"""Gol até o intervalo com pressão: quanto a chance da nossa conta (chance_1t) precisa subir? Ajuste numa metade, conferência na outra e em jogos fora da tabela de odds.
Uso: python backtest/pressao_1t.py <pasta dados> <radar-stats/dados/futebol/jogos>"""
import json
import math
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import cantos_odd_real as co  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1])
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
placar = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if 15 <= x[1] <= 33 and placar.get((x[0], x[1] - 3)) == x[2] + x[3] == placar.get((x[0], x[1] - 1)) and abs(x[2] - x[3]) <= 2]
ids = {x[0] for x in X}
lado = {i: n % 2 for n, i in enumerate(sorted(ids, key=hash_estavel))}
sobe = lambda p, k: 1 - (1 - p) ** k      # k vezes mais gols esperados

# 1) jogos que NÃO estão na tabela de odds: com 5+ ou 6+ chutes sai mais gol até o intervalo do que com menos, no mesmo minuto?
V = json.load(open(D / "cantos_minuto.json", encoding="utf-8"))
B = {str(x["id"]): x for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}


def solto(quais):
    R = []
    for i in quais:
        g = sorted(B[i]["c"]["min_gols"] + B[i]["f"]["min_gols"])
        S = [e[1] for e in V[i]["ev"] if e[0] == "S"]
        for T in range(15, 34):
            if not any(T - 3 < m <= T for m in g):
                R.append((i, T, sum(T - 10 < m <= T for m in S), any(T < m <= 45 for m in g)))
    return R


for nome, quais in (("jogos fora da tabela de odds (narração completa, 12+ chutes)", [i for i in V if i in B and i not in ids and sum(e[0] == "S" for e in V[i]["ev"]) >= 12]), ("jogos da tabela", [i for i in V if i in ids and i in B])):
    R = solto(quais)
    base = {T: fmean(r[3] for r in R if r[1] == T) for T in range(15, 34)}
    print(f"{nome}: {len(quais)} | " + " | ".join(f"{n}: saiu {fmean(r[3] for r in f):.1%}, normal do minuto {fmean(base[r[1]] for r in f):.1%} ({len({r[0] for r in f})} jogos)"
          for n, f in (("0-2 chutes", [r for r in R if r[2] <= 2]), ("3-4", [r for r in R if 3 <= r[2] <= 4]), ("5", [r for r in R if r[2] == 5]), ("6+", [r for r in R if r[2] >= 6]))))

# 2) ajuste cruzado
for corte in (5, 6):
    K = {}
    for z in (0, 1):
        Y = [x for x in X if x[5] >= corte and lado[x[0]] != z]
        K[z] = max((k / 20 for k in range(16, 41)), key=lambda k: sum(math.log(p if x[9] > 0 else 1 - p) for x in Y for p in [sobe(aovivo.chance_1t(x[1], x[4]), k)]))
    print(f"\n{corte}+ chutes: gols esperados x {K[1]:.2f} e x {K[0]:.2f} (uma metade cada)")
    Y = [x for x in X if x[5] >= corte]
    print(f"   em jogos não vistos: antes dizia {fmean(aovivo.chance_1t(x[1], x[4]) for x in Y):.0%}, corrigida {fmean(sobe(aovivo.chance_1t(x[1], x[4]), K[lado[x[0]]]) for x in Y):.0%}, saiu {fmean(x[9] > 0 for x in Y):.0%}")
    for casa in ("unibet", "bet365", "pinnacle"):
        for nome, conta, minimo in (("toda entrada, odd 1,50+", None, 0), ("corrigida + casa, valor 0%+", "mista", 0), ("corrigida + casa, valor 3%+", "mista", .03), ("só a corrigida, valor 5%+", "so", .05)):
            R, R30, feito = [[], []], [], set()
            for x in Y:
                v = x[7].get(f"{casa}|g1|0")
                if x[0] in feito or not v or not 1.5 <= v[0] <= 3.5:
                    continue
                p = sobe(aovivo.chance_1t(x[1], x[4]), K[lado[x[0]]])
                p = op.mista(p, v[0], v[1]) if conta == "mista" else p
                if conta is None or minimo <= p * v[0] - 1 <= .25:
                    feito.add(x[0])
                    R[lado[x[0]]].append((v[0], x[9] > 0))
                    if v[2]:
                        R30.append((v[2], x[9] > 0))
            u = [sum(o - 1 if w else -1 for o, w in r) for r in R]
            print(f"   {casa:8} {nome}: {co.conta(R[0] + R[1])} | metades {u[0]:+.1f} e {u[1]:+.1f} | 30 s depois {sum(o - 1 if w else -1 for o, w in R30):+.1f} em {len(R30)}")
