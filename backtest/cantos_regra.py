"""Busca a regra de qualidade do canto limite com odd REAL: escolhida numa metade dos jogos, conferida na outra (pedido do usuário, 29/12/2026).
Acréscimo previsto pela conta do modelo novo (só lances, sem narração). Uso: python backtest/cantos_regra.py tabela <pasta dados> <jogos> <parte 1|2>
                                                                               python backtest/cantos_regra.py regras <pasta dados> <casa>"""
import functools
import itertools
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[2])
MS = {"1T": range(39, 44), "FT": range(84, 89)}
if sys.argv[1] == "tabela":
    import canto_limite as cl
    import cantos_odd_real as co
    G, fora = co.carregar([str(D / "historico" / f"parte{sys.argv[4]}.json.gz")], str(D / "cantos_minuto.json"), sys.argv[3])
    for n in (0, 1):
        co.PARADAS.update(json.load(open(D / f"paradas_{n}.json", encoding="utf-8")))
    out = []
    for g in G:
        for q, ms in MS.items():
            for t in ms:
                co.regra(g, q, t)                       # lê os lances até t
                n = cl.NARRACAO.get(g["id"])
                if not n or not co.PARADAS.get(g["id"]) or any(l[0] == "verm" for l in n["lances"]):
                    continue
                cl.lances_api(g["id"], [(a, b, c, None) for a, b, c, _ in n["lances"]])
                (gc, gf), x = co.placar(g, t), g["x"]
                pr = Counter(l for m, l in g["pr"] if t - 10 < m <= t)
                v = {"id": g["id"], "liga": g["lg"], "min": t - 1, "placar": (gc, gf), "fav": ("c", .975 / x["home"]) if x["home"] and x["home"] <= (x["away"] or 99) else None}
                p, _ = cl.chance(v, q, {"chutes_c": pr["c"], "chutes_f": pr["f"], "cantos_c": 0, "cantos_f": 0})
                a, b = ("c", "f") if gc < gf else ("f", "c")
                fav = (gc - gf) * (1 if x["home"] <= x["away"] else -1) if x["home"] and x["away"] and min(x["home"], x["away"]) <= 2 else None
                for casa in co.CASAS:
                    s = co.situacao(g, casa, q, t)
                    if s:
                        out.append([g["id"], casa, g["lg"], q, t, p, cl.acrescimo(v, q)[0], sum(pr.values()), abs(gc - gf), pr[a] > pr[b], fav, *s])
    json.dump(out, open(D / f"cantos_regra_{sys.argv[4]}.json", "w"))
    sys.exit(print(len(G), "jogos", len(out), "linhas", dict(fora)))

C = [r for n in (1, 2) for r in json.load(open(D / f"cantos_regra_{n}.json")) if r[1] == sys.argv[3]]
C.sort(key=lambda r: (r[0], r[3], r[4]))
ids = sorted({r[0] for r in C})
lado = {i: n % 2 for n, i in enumerate(ids)}
PL = {"todos": lambda r: True, "empate ou 1 gol": lambda r: r[8] <= 1, "1 gol": lambda r: r[8] == 1, "perdedor por 1 pressiona": lambda r: r[8] == 1 and r[9],
      "fav. não ganha": lambda r: r[10] is not None and r[10] <= 0, "fav. perdendo": lambda r: r[10] is not None and r[10] < 0}
ACR = {"1T": (0, 2, 2.5, 3), "FT": (0, 4, 5, 6)}
REGRAS = [(q, a, pr, pl, ev, o) for q in MS for a in ACR[q] for pr in (0, 3, 5) for pl in PL for ev in (-.12, -.05, 0, .05, .1) for o in ((1.4, 1.75), (1.57, 2.2), (1.57, 3.5))]


@functools.lru_cache(None)
def parte(q, a, pr, pl):
    return [r for r in C if r[3] == q and r[6] >= a and r[7] >= pr and PL[pl](r)]


@functools.lru_cache(None)
def todas(k):
    q, a, pr, pl, ev, o = k
    feito, g = set(), []
    for r in parte(q, a, pr, pl):
        if r[0] not in feito and o[0] <= r[11] <= o[1] and r[5] * r[11] - 1 >= ev:
            feito.add(r[0])
            g.append(r)
    return g


roda = lambda k, m=None: [r for r in todas(k) if m is None or lado[r[0]] == m]


def conta(g, i=11):
    v = [(r[i], r[14]) for r in g if r[i]]
    if not v:
        return "nenhum"
    l = [o - 1 if w else -1 for o, w in v]
    e = 1.96 * (sum((x - fmean(l)) ** 2 for x in l) / max(len(l) - 1, 1) / len(l)) ** .5
    return f"{len(v):3} alertas | acerto {fmean(w for _, w in v):.0%} | odd {fmean(o for o, _ in v):.2f} | {sum(l):+.1f} un ({fmean(l):+.1%} ±{e:.0%})"


lucro = lambda g: fmean(r[11] - 1 if r[14] else -1 for r in g)
print(f"===== {sys.argv[3]}: {len(ids)} jogos, {len(REGRAS)} regras")
for q in MS:
    for m in (0, 1):
        V = sorted((k for k in REGRAS if k[0] == q and len(roda(k, m)) >= 20), key=lambda k: -lucro(roda(k, m)))
        vistos, n = set(), 0
        for k in V:
            chave = tuple(r[0] for r in roda(k, m))
            if chave in vistos:
                continue
            vistos.add(chave)
            n += 1
            if n <= 3:
                print(f"{q} metade {m + 1}: acr {k[1]}+, pressão {k[2]}+, {k[3]}, valor {k[4]:+.0%}+, odd {k[5]}\n      escolhida {conta(roda(k, m))}\n      CONFERIDA {conta(roda(k, 1 - m))}")
        T = V[:30]
        if T:
            print(f"   média das 30 melhores: {fmean(lucro(roda(k, m)) for k in T):+.1%} -> na outra metade {fmean(lucro(roda(k, 1 - m)) for k in T if roda(k, 1 - m)):+.1%}")
print("--- regras simples (não escolhidas pelos dados)")
for q in MS:
    L = ACR[q][3 if q == "1T" else 2]
    for k in ((q, 0, 0, "todos", -.12, (1.57, 3.5)), (q, L, 0, "todos", .05, (1.57, 3.5)), (q, L, 0, "todos", .05, (1.57, 2.2)), (q, L, 0, "todos", -.05, (1.57, 2.2)), (q, L, 3, "todos", .05, (1.57, 2.2)),
              (q, L, 5, "todos", -.05, (1.57, 2.2)), (q, L, 0, "empate ou 1 gol", .05, (1.57, 2.2)), (q, L, 0, "perdedor por 1 pressiona", -.05, (1.57, 2.2)), (q, L, 0, "fav. não ganha", -.05, (1.57, 2.2))):
        print(f"   {q} acr {k[1]}+, pressão {k[2]}+, {k[3]}, valor {k[4]:+.0%}+, odd {k[5]}: {conta(roda(k))} | metades {conta(roda(k, 0)).split('| ')[-1]} / {conta(roda(k, 1)).split('| ')[-1]} | 30 s depois {conta(roda(k), 12)}")
