"""Correção por ticks x a regra de sincronia que está no ar, uma aposta por jogo, e adiantamento L da casa sobre o placar.
Ticks (centésimos de odd) que a odd anda enquanto a fonte atrasa, e se dá para descontar (usuário, 29/12/2026: "tirar uma métrica dos ticks pra trás ou pra frente da
odd, mitigar o atraso"). NBA, jogos encerrados, Unibet. Odd corrigida: da odd velha sai o placar final que a casa esperava; somam-se os pontos feitos além do esperado
desde então, e o tempo que passou encolhe a margem. O fator K (quanto da correção aplicar) é escolhido numa metade dos jogos e conferido na outra.
Uso: python backtest/ticks_x_sincronia.py <d> <relogio.json> <temporada.json> <saida de idade_da_odd_nba.py>..."""
import json
import math
import sys
from pathlib import Path
from statistics import NormalDist, fmean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

N, G = json.load(open(sys.argv[2])), json.load(open(sys.argv[3]))
P = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(sys.argv[3])}
R = [r for a in sys.argv[4:] for r in json.load(open(a)) if r[3] == int(sys.argv[1])]
ND, lado = NormalDist(), {i: n % 2 for n, i in enumerate(sorted({r[0] for r in R}))}
lim = lambda x: min(.97, max(.03, x))
sem = lambda a, b: (1 / a) / (1 / a + 1 / b)       # chance sem a margem da casa


def placares(i, t, d):
    p = N[i]["p"]
    k = next(n for n, x in enumerate(p) if x[1] >= t * 60)
    antes = next((x for x in reversed(p[:k + 1]) if x[0] <= p[k][0] - d), None)
    return antes, p[k]


def corrigida(m, l, chance, a, b, K=1.0):
    """chance de agora da mesma linha, só com a odd velha e os dois placares"""
    merc = "total" if m == "p" else "hcp"
    ta, tb = a[1] / 60, b[1] / 60
    s = lambda x: x[2] + x[3] if m == "p" else x[2] - x[3]
    alvo = l if m == "p" else -l
    centro = alvo + ND.inv_cdf(lim(chance)) * op.margem(merc, ta / 12)
    esperado = (centro - s(a)) * (tb - ta) / max(48 - ta, .1)
    novo = centro + (s(b) - s(a) - esperado)
    c = ND.cdf((novo - alvo) / op.margem(merc, tb / 12))
    lg = lambda x: math.log(lim(x) / (1 - lim(x)))
    z = lg(chance) + K * (lg(c) - lg(chance))
    return 1 / (1 + math.exp(-z))


def nossa(i, l, b):
    j = G.get(i)
    pf = j and P.get((j["c"], j["f"], tuple(j["m"][48])))
    if not pf:
        return None
    dec = b[1] / 60
    f = [max(0, min(12, 12 * k + 12 - dec)) / 12 for k in range(4)]
    return op.chance_basquete("total", sum(projecao.nova({}, b[2], b[3], 48 - dec, 48, *(sum(x * y for x, y in zip(z, f)) for z in pf))), l, dec / 12)


D = int(sys.argv[1])
X = []
for r in R:
    T = {L: placares(r[0], r[2], max(0, D - L)) for L in (0, 10, 20, 30)}
    if all(x[0] for x in T.values()):
        X.append((r, T, sem(r[5], r[6]), sem(r[7], r[8]) if r[7] and r[8] else None))
KS, LS = (0, .25, .5, .75, 1), (0, 10, 20, 30)
ESC = {}
for m in "ps":
    q = [[x for x in X if x[0][1] == m and x[3] is not None and lado[x[0][0]] == h] for h in (0, 1)]
    e = lambda ys, L, K: fmean(abs(corrigida(m, y[0][4], y[2], *y[1][L], K) - y[3]) for y in ys)
    tab = [{(L, K): e(z, L, K) for L in LS for K in KS} for z in q]
    ESC[m] = [min(t, key=t.get) for t in tab]
    print(f"{D} s {'TOTAL' if m == 'p' else 'HANDICAP'}: erro sem corrigir {100 * tab[1][0, 0]:.2f}; melhor (adiantamento da casa, K) {ESC[m]}; conferido na outra metade {100 * tab[1][ESC[m][0]]:.2f} e {100 * tab[0][ESC[m][1]]:.2f} | K=1 por L: {[round(100 * tab[1][L, 1], 2) for L in LS]}")
mist = lambda n, u: 1 / (1 + math.exp(-.5 * (math.log(lim(n) / (1 - lim(n))) + math.log(lim(u) / (1 - lim(u))))))
REG = {"sem conferir": lambda a, v, c: a >= .04 and a <= .15, "sincronia (no ar)": lambda a, v, c: .04 <= a <= .15 and .02 <= v <= .15,
       "ticks": lambda a, v, c: .04 <= c <= .15, "sincronia + ticks 2%": lambda a, v, c: .04 <= a <= .15 and .02 <= v <= .15 and .02 <= c <= .15, "sincronia + ticks 0%": lambda a, v, c: .04 <= a <= .15 and .02 <= v <= .15 and 0 <= c <= .15}
S = {k: {} for k in REG}
for r, T, q0, q1 in sorted((x for x in X if x[0][1] == "p"), key=lambda x: (x[0][0], x[0][2])):
    n0, n1 = nossa(r[0], r[4], T[0][0]), nossa(r[0], r[4], T[0][1])
    if n0 is None or n1 is None:
        continue
    L, K = ESC["p"][1 - lado[r[0]]]
    c, fim = corrigida("p", r[4], q0, *T[L], K), sum(G[r[0]]["fim"])
    for s, velha, agora, a0, ac, x0, x1, a1 in ((1, r[5], r[7], q0, c, n0, n1, q1), (-1, r[6], r[8], 1 - q0, 1 - c, 1 - n0, 1 - n1, None if q1 is None else 1 - q1)):
        if s < 0 and r[2] < 36 or not 1.5 <= velha <= 3.5 or x1 < .5:
            continue
        p = mist(x1, a0)
        a, v, e = p * velha - 1, mist(x0, a0) * velha - 1, mist(x1, ac) * velha * a0 / ac - 1
        for k, f in REG.items():
            if f(a, v, e) and r[0] not in S[k]:
                paga = agora and agora >= 1.04 / p - .005
                S[k][r[0]] = (bool(paga), (0 if fim == r[4] else agora - 1 if (fim - r[4]) * s > 0 else -1) if paga else None, agora and 100 * (agora - velha))
for k, d in S.items():
    g = [x[1] for x in d.values() if x[1] is not None]
    h = [sum(x[1] for i, x in d.items() if x[1] is not None and lado[i] == z) for z in (0, 1)]
    dp = (fmean(x * x for x in g) - fmean(g) ** 2) ** .5
    print(f"   {k:22} {len(d)} alertas, a casa ainda paga a mínima em {len(g)} ({len(g) / len(d):.0%}); {sum(g):+.1f} un ({fmean(g):+.1%} ±{1.96 * dp / len(g) ** .5:.0%}) metades {h[0]:+.1f}/{h[1]:+.1f}; ticks {fmean(x[2] for x in d.values() if x[2] is not None and x[2] is not False and x[2] != 0 or x[2] == 0):+.1f}")
