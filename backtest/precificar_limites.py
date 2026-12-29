"""Preço dos over limites de gols (só mais um gol): 1º tempo dos 15 aos 33' e 2º tempo dos 70 aos 80' (pedido do usuário, 28/12/2026).
Uso: python backtest/precificar_limites.py conta <football-data> <radar-stats/dados/futebol/jogos>   -> a chance bate? tabela de odds
     python backtest/precificar_limites.py lucro <pasta dados>   -> odds reais (tabela de gols_odd_real.py), 1 aposta por jogo"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ft, pt = lambda t, o: aovivo.chance_mais(1, t, o), aovivo.chance_1t
TEMPOS = (("1º TEMPO", "g1", pt, 45, (15, 20, 25, 30, 33)), ("2º TEMPO", "g", ft, 200, (70, 72, 75, 78, 80)))


def entrada(p, margem, minimo=.03):
    """A menor odd em que a nossa conta junto com a da casa dá `minimo` de valor, se a casa cobra `margem`"""
    o = 1.01
    while o < 9:
        u = 1 / max(.02, margem - 1 / o)
        if op.mista(p, o, u) * o - 1 >= minimo:
            return o
        o += .01
    return 9


def conta():
    from calibrar_futebol import jogos
    G = [(o, g) for o, g in jogos(*sys.argv[2:4]) if .2 < o < .92]
    print(len(G), "jogos")
    for nome, _, f, fim, mins in TEMPOS:
        R = [(i, t, o, f(t, o), any(t < m <= fim for m in g), sum(m <= t for m in g)) for i, (o, g) in enumerate(G) for t in range(mins[0], mins[-1] + 1)]

        def mostra(rot, v):
            s = defaultdict(float)
            for r in v:
                s[r[0]] += r[4] - r[3]
            if len(s) >= 40:
                print(f"  {rot:22} {len(s):5} jogos | disse {fmean(r[3] for r in v):.1%} saiu {fmean(r[4] for r in v):.1%} (±{1.96 * math.sqrt(sum(x * x for x in s.values())) / len(v):.1%})")
        print(nome)
        mostra("todos", R)
        for t in mins:
            mostra(f"{t}'", [r for r in R if r[1] == t])
        for a, b in ((.2, .45), (.45, .55), (.55, .65), (.65, .92)):
            mostra(f"Over 2.5 {a:.0%}-{b:.0%}", [r for r in R if a <= r[2] < b])
        for rot, q in (("0 gol", lambda n: n == 0), ("1 gol", lambda n: n == 1), ("2 gols", lambda n: n == 2), ("3+ gols", lambda n: n >= 3)):
            mostra(rot, [r for r in R if q(r[5])])
        print("  odd justa -> entre a partir de (casa com 8% de margem | com 5%)")
        for t in mins:
            print(f"   {t}' " + " | ".join(f"O2.5 {o:.0%}: {f(t, o):.0%} {1 / f(t, o):.2f} -> {entrada(f(t, o), 1.08):.2f}|{entrada(f(t, o), 1.05):.2f}" for o in (.45, .55, .65)))


def lucro():
    X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[2]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
    pl = {(x[0], x[1]): x[2] + x[3] for x in X}
    X = [x for x in X if abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
    lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
    for nome, q, f, _, mins in TEMPOS:
        for casa in ("unibet", "bet365", "pinnacle"):
            Y = [(*x, x[7][f"{casa}|{q}|0"], f(x[1], x[4]), x[9 if q == "g1" else 8] > 0) for x in X if mins[0] <= x[1] <= mins[-1] and f"{casa}|{q}|0" in x[7]]
            if not Y:
                continue
            print(f"=== {nome}, {casa}: {len({y[0] for y in Y})} jogos | margem da casa {fmean(1 / y[10][0] + 1 / y[10][1] for y in Y) - 1:.1%} | nossa {fmean(y[11] for y in Y):.1%} casa {fmean((1 / y[10][0]) / (1 / y[10][0] + 1 / y[10][1]) for y in Y):.1%} saiu {fmean(y[12] for y in Y):.1%} | erro nossa {fmean(-math.log(y[11] if y[12] else 1 - y[11]) for y in Y):.4f} casa {fmean(-math.log(c if y[12] else 1 - c) for y in Y for c in [(1 / y[10][0]) / (1 / y[10][0] + 1 / y[10][1])]):.4f}")

            def ap(rot, cond, de=mins[0], ate=mins[-1]):
                feito, r = set(), []
                for y in Y:
                    o, u = y[10][:2]
                    if y[0] not in feito and de <= y[1] <= ate and 1.5 <= o <= 3.5 and cond(y, o, op.mista(y[11], o, u) * o - 1):
                        feito.add(y[0])
                        r.append((o, y[12], lado[y[0]], y[10][2]))
                if len(r) < 8:
                    return print(f"  {rot:34} {len(r)} apostas")
                g = [o - 1 if w else -1 for o, w, *_ in r]
                print(f"  {rot:34} {len(g):4} | {sum(x[1] for x in r)}V {sum(not x[1] for x in r)}D {fmean(x[1] for x in r):.0%} | odd {fmean(x[0] for x in r):.2f} | {sum(g):+.1f} | {fmean(g):+.1%} (±{1.96 * pstdev(g) / len(g) ** .5:.0%}) | metades {sum(a for a, x in zip(g, r) if not x[2]):+.1f} {sum(a for a, x in zip(g, r) if x[2]):+.1f} | 30 s {sum(x[3] - 1 if x[1] else -1 for x in r if x[3]):+.1f}")
            ap("todo jogo, 1ª odd 1,50+", lambda y, o, v: True)
            for a, b in ((mins[0], mins[1]), (mins[1] + 1, mins[2]), (mins[2] + 1, mins[-1])):
                ap(f"todo jogo, {a}-{b}'", lambda y, o, v: True, a, b)
            for a, b in ((1.5, 1.8), (1.8, 2.1), (2.1, 3.5)):
                ap(f"odd {a:.2f} a {b:.2f}", lambda y, o, v, a=a, b=b: a <= o < b)
            for n in (4, 5, 6):
                ap(f"{n}+ chutes em 10 min", lambda y, o, v, n=n: y[5] >= n)
            ap("0-2 chutes", lambda y, o, v: y[5] <= 2)
            ap("empate", lambda y, o, v: y[2] == y[3])
            ap("favorito perdendo", lambda y, o, v: (y[6] or 0) < 0)
            ap("favorito ganhando", lambda y, o, v: (y[6] or 0) > 0)
            for m in (0, .02, .03, .05):
                ap(f"valor {m:.0%}+ (nossa+casa)", lambda y, o, v, m=m: m <= v <= .15)
            ap("valor 0%+ e 4+ chutes", lambda y, o, v: 0 <= v <= .15 and y[5] >= 4)
            ap("valor 3%+ e 4+ chutes", lambda y, o, v: .03 <= v <= .15 and y[5] >= 4)


conta() if sys.argv[1] == "conta" else lucro()
