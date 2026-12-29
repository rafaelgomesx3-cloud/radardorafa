"""EuroLeague: ticks que a odd da Unibet anda durante o atraso, correção pelo placar e comparação com a sincronia que está no ar (usuário, 29/12/2026: "faça o mesmo com
a EuroLeague"). Regra do el_vivo.py: handicap dos 30 aos 37 min, valor de 3 a 15%, 1 aposta por jogo. A casa é aberta no momento do alerta.
Uso: python backtest/ticks_el.py <pasta com el2025.json e el_relogio.json> <saida de idade_da_odd_nba.py --el>..."""
import json
import math
import sys
from pathlib import Path
from statistics import NormalDist, fmean, median, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import basquete_odd_real as b  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
N, E = json.load(open(Path(sys.argv[1]) / "el_relogio.json")), b.perfis_el(sys.argv[1])
R = [r for a in sys.argv[2:] for r in json.load(open(a))]
ND, lado = NormalDist(), {i: n % 2 for n, i in enumerate(sorted({r[0] for r in R}))}
lim, sem = lambda x: min(.97, max(.03, x)), lambda a, z: (1 / a) / (1 / a + 1 / z)
lg = lambda x: math.log(lim(x) / (1 - lim(x)))
ex = lambda z: 1 / (1 + math.exp(-z))


def placares(i, t, d):
    p = N[i]["p"]
    k = next(n for n, x in enumerate(p) if x[1] >= t * 60)
    return next((x for x in reversed(p[:k + 1]) if x[0] <= p[k][0] - d), None), p[k]


def corrigida(m, l, chance, x, y, K):
    merc, ta, tb = "total" if m == "p" else "hcp", x[1] / 60, y[1] / 60
    s = lambda v: v[2] + v[3] if m == "p" else v[2] - v[3]
    alvo = l if m == "p" else -l
    centro = alvo + ND.inv_cdf(lim(chance)) * op.margem(merc, ta / 10, True)
    novo = centro + s(y) - s(x) - (centro - s(x)) * (tb - ta) / max(40 - ta, .1)
    return ex(lg(chance) + K * (lg(ND.cdf((novo - alvo) / op.margem(merc, tb / 10, True))) - lg(chance)))


def nossa(i, l, y):
    if i not in E:
        return None
    a, c, vant = E[i]
    t = y[1] / 60
    f = [max(0, min(10, 10 * k + 10 - t)) / 10 for k in range(4)]
    nv = projecao.nova({}, y[2], y[3], 40 - t, 40, *(sum(u * v for u, v in zip(z, f)) for z in (a, c)))
    rs = projecao.resultado({}, y[2], y[3], 40 - t, 40, vant, nv)
    return op.chance_basquete("hcp", rs[0] - rs[1], l, t / 10, True)


X = []
for r in R:
    x, y = placares(r[0], r[2], r[3])
    if x and x[1] < 2400 and y[1] < 2400:
        X.append((r, x, y, sem(r[5], r[6]), sem(r[7], r[8]) if r[7] and r[8] else None))
print(len({r[0][0] for r in X}), "jogos")
KS, MELHOR = (0, .25, .5, .75, 1), {}
for m, nome in (("s", "HANDICAP"), ("p", "TOTAL")):
    for d in (30, 60, 90, 120):
        v = [r for r in X if r[0][1] == m and r[0][3] == d and 30 <= r[0][2] <= 37 and r[4] is not None]
        err = lambda ys, K: fmean(abs(corrigida(m, r[0][4], r[3], r[1], r[2], K) - r[4]) for r in ys)
        q = [[r for r in v if lado[r[0][0]] == h] for h in (0, 1)]
        ks = MELHOR[m, d] = [min(KS, key=lambda K: err(q[h], K)) for h in (0, 1)]
        tk = [abs(100 * (r[0][7] - r[0][5])) for r in v]
        velha, nova = err(v, 0), (err(q[1], ks[0]) * len(q[1]) + err(q[0], ks[1]) * len(q[0])) / len(v)
        mov = [(r[4] - r[3], corrigida(m, r[0][4], r[3], r[1], r[2], 1) - r[3]) for r in v if abs(r[0][7] - r[0][5]) >= .04]
        print(f"{nome} {d:3} s: ticks típicos {median(tk):.0f}, média {fmean(tk):.1f}, 10% piores {sorted(tk)[int(.9 * len(tk))]:.0f}+ | erro {100 * velha:.2f} -> {100 * nova:.2f} ({nova / velha - 1:+.0%}) K {ks} | direção certa {sum(a * c > 0 for a, c in mov) / len(mov):.0%} ({len(v)})")
for d in (30, 60, 90, 120):
    # acima de 60 s o robô usa a pior das duas contas (as duas com 3%+)
    REG = {"sem conferir": lambda a, v, c: .03 <= a <= .15, "sincronia (no ar)": lambda a, v, c, p=.03 if d > 60 else .02: .03 <= a <= .15 and p <= v <= .15,
           "ticks": lambda a, v, c: .03 <= c <= .15, "sincronia + ticks": lambda a, v, c, p=.03 if d > 60 else .02: .03 <= a <= .15 and p <= v <= .15 and c >= .02}
    S = {k: {} for k in REG}
    for r, x, y, q0, q1 in sorted((r for r in X if r[0][1] == "s" and r[0][3] == d and 30 <= r[0][2] <= 37), key=lambda r: (r[0][0], r[0][2])):
        n0, n1 = nossa(r[0], r[4], x), nossa(r[0], r[4], y)
        if n0 is None:
            continue
        c, f = corrigida("s", r[4], q0, x, y, MELHOR["s", d][1 - lado[r[0]]]), N[r[0]]["fim"]
        fim = f[0] - f[1] + r[4]
        for s, velha, agora, a0, ac, u0, u1 in ((1, r[5], r[7], q0, c, n0, n1), (-1, r[6], r[8], 1 - q0, 1 - c, 1 - n0, 1 - n1)):
            if not 1.5 <= velha <= 3.5:
                continue
            mist = lambda n, u: ex(.5 * (lg(n) + lg(u)))
            p = mist(u1, a0)
            for k, g in REG.items():
                if r[0] not in S[k] and g(p * velha - 1, mist(u0, a0) * velha - 1, mist(u1, ac) * velha * a0 / ac - 1):
                    paga = agora and agora >= 1.03 / p - .005
                    S[k][r[0]] = (paga, 0 if fim == 0 else agora - 1 if fim * s > 0 else -1, 100 * (agora - velha) if agora else None)
    for k, z in S.items():
        g, tk = [v[1] for v in z.values() if v[0]], [v[2] for v in z.values() if v[2] is not None]
        h = [sum(v[1] for i, v in z.items() if v[0] and lado[i] == q) for q in (0, 1)]
        print(f"{d:3} s {k:18} {len(z):3} alertas, ainda paga em {len(g)} ({len(g) / len(z):.0%}); {sum(g):+.1f} un ({fmean(g):+.1%} ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) metades {h[0]:+.1f}/{h[1]:+.1f}; a odd andou {fmean(tk):+.1f} ticks")
