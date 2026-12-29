"""Quanto a sincronia deve exigir na EuroLeague? Valor mínimo com o placar da hora da odd (None = não conferir), diferença jogo a jogo.
EuroLeague: ticks que a odd da Unibet anda durante o atraso, correção pelo placar e comparação com a sincronia que está no ar (usuário, 29/12/2026: "faça o mesmo com
a EuroLeague"). Regra do el_vivo.py: handicap dos 30 aos 37 min, valor de 3 a 15%, 1 aposta por jogo. A casa é aberta no momento do alerta.
Uso: python backtest/sincronia_el.py <pasta com el2025.json e el_relogio.json> <saida de idade_da_odd_nba.py --el>..."""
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
import random  # noqa: E402
random.seed(1)
PISOS = (None, -.05, -.03, -.01, 0, .01, .02, .03)
RES = {}
for d in (20, 30, 45, 60, 90):
    S = {k: {} for k in PISOS}
    for r, x, y, q0, _ in sorted((r for r in X if r[0][1] == "s" and r[0][3] == d and 30 <= r[0][2] <= 37), key=lambda r: (r[0][0], r[0][2])):
        n0, n1 = nossa(r[0], r[4], x), nossa(r[0], r[4], y)
        if n0 is None:
            continue
        f = N[r[0]]["fim"]
        fim = f[0] - f[1] + r[4]
        for s, velha, agora, a0, u0, u1 in ((1, r[5], r[7], q0, n0, n1), (-1, r[6], r[8], 1 - q0, 1 - n0, 1 - n1)):
            if not 1.5 <= velha <= 3.5:
                continue
            p, v = (ex(.5 * (lg(u) + lg(a0))) for u in (u1, u0))
            if not .03 <= p * velha - 1 <= .15:
                continue
            for k in PISOS:
                if r[0] not in S[k] and (k is None or k <= v * velha - 1 <= .15):
                    paga = agora and agora >= 1.03 / p - .005
                    S[k][r[0]] = (0 if fim == 0 else agora - 1 if fim * s > 0 else -1) if paga else None
    for k, z in S.items():
        g = [v for v in z.values() if v is not None]
        dif = [(z.get(i) or 0) - (S[None].get(i) or 0) for i in S[None]]
        bo = sorted(sum(random.choices(dif, k=len(dif))) for _ in range(800))
        h = [sum(v or 0 for i, v in z.items() if lado[i] == q) for q in (0, 1)]
        RES.setdefault(k, []).append((len(z), len(g), sum(g)))
        print(f"{d} s, piso {k}: {len(z)} alertas, {len(g)} ainda pagam ({len(g) / len(z):.0%}), {sum(g):+.1f} un, metades {h[0]:+.1f}/{h[1]:+.1f} | contra não conferir {sum(dif):+.1f} ({bo[20]:+.0f} a {bo[779]:+.0f})")
print("MÉDIA das idades")
for k, v in RES.items():
    a, g, u = (fmean(x[i] for x in v) for i in range(3))
    print(f"piso {k}: {a:.0f} alertas, {g:.0f} ainda pagam ({g / a:.0%}), {u:+.1f} un")
