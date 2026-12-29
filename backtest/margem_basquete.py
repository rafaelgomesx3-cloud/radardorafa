"""Margem pedida em cada mercado do basquete ao vivo (pedido do usuário, 28/12/2026): odd da casa, odd justa (mistura), mínima e lucro com margem de 0 a 10%.
Uma aposta por jogo e mercado. Uso: python backtest/margem_basquete.py <temporada.json | el:pasta> <leve.json>..."""
import sys
from statistics import fmean, pstdev

import basquete_odd_real as b
import odd_propria as op

sys.stdout.reconfigure(encoding="utf-8")
EL = sys.argv[1].startswith("el:")
if EL:
    b.FAIXAS[:] = [(5, 37), (5, 19), (20, 29), (30, 37)]
J, _ = b.preparar(sys.argv[1], sys.argv[2:])
MEIO = {i for n, (i, _) in enumerate(J) if n < len(J) / 2}   # J vem em ordem de data: 1ª e 2ª metade da temporada
MEMO = {}


def mista(n, a, o):
    k = (round(n, 4), a, o)
    if k not in MEMO:
        MEMO[k] = op.mista(n, a, o)
    return MEMO[k]


def res(ap):
    g = [x[1] for x in ap]
    return f"{len(g):4} ap {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):.0%} {sum(g):+6.1f} un ROI {fmean(g):+.0%}±{1.96 * pstdev(g) / len(g) ** .5:.0%}" if len(g) > 4 else f"{len(g)} ap {sum(g):+.1f}"


print("EUROLEAGUE" if EL else "NBA", len(J), "jogos")
fx = [(30, 37), (5, 29)] if EL else [(36, 44), (6, 35)]
CASOS = [("Total", "p", 0, fx[0]), ("Total, antes disso", "p", 0, fx[1]), ("Handicap", "s", 0, fx[0]), ("Handicap, antes disso", "s", 0, fx[1]), ("Over de um time", "pt", 1, (30, 37) if EL else (24, 44)), ("Under de um time", "pt", -1, (30, 37) if EL else (24, 44))]
for nome, m, lado, faixa in CASOS:
    for casa in ("unibet", "bet365", "pinnacle"):
        X = [(o, p) for i, reg in J for t, c, k, n, l, a, u, a3, u3, r in reg if c == casa and (k if k in "ps" else "pt") == m and faixa[0] <= t <= faixa[1]
             for p1 in [mista(n, a, u)] for z, p, o in ((1, p1, a), (-1, 1 - p1, u)) if (not lado or z == lado) and 1.5 <= o <= 3.5]
        if len(X) < 50:
            continue
        # o lado que a nossa conta prefere: é nele que a mínima é comparada
        justa, odd = fmean(1 / p for _, p in X), fmean(o for o, _ in X)
        print(f"\n{nome} {faixa[0]}-{faixa[1]}' | {casa} | odd da casa {odd:.2f}, justa {justa:.2f}, mínima parado (3%) {justa * 1.03:.2f}, rolando (6%) {justa * 1.06:.2f}")
        J1 = [(i, [r for r in reg if r[1] == casa and (r[2] if r[2] in "ps" else "pt") == m]) for i, reg in J]
        for v in (0, .01, .02, .03, .04, .06, .08, .10):
            f = lambda D, q=False: [x for x in b.apostar(D, casa, m, mista, v, depois=q, faixa=faixa) if not lado or x[3] == lado]
            print(f"   {v:4.0%} {res(f(J1))} | metades {sum(x[1] for x in f([j for j in J1 if j[0] in MEIO])):+.1f}/{sum(x[1] for x in f([j for j in J1 if j[0] not in MEIO])):+.1f} | 30 s depois {res(f(J1, True))}")
