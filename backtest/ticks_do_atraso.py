"""Ticks (centésimos de odd) que a odd anda enquanto a fonte atrasa, e se dá para descontar (usuário, 29/12/2026: "tirar uma métrica dos ticks pra trás ou pra frente da
odd, mitigar o atraso"). NBA, jogos encerrados, Unibet. Odd corrigida: da odd velha sai o placar final que a casa esperava; somam-se os pontos feitos além do esperado
desde então, e o tempo que passou encolhe a margem. O fator K (quanto da correção aplicar) é escolhido numa metade dos jogos e conferido na outra.
Uso: python backtest/ticks_do_atraso.py <relogio.json> <temporada.json> <saida de idade_da_odd_nba.py>..."""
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

N, G = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
P = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(sys.argv[2])}
R = [r for a in sys.argv[3:] for r in json.load(open(a)) if r[7] and r[8]]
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


X = []
for r in R:
    a, b = placares(r[0], r[2], r[3])
    if a:
        X.append((*r, a, b, sem(r[5], r[6]), sem(r[7], r[8])))
KS = (0, .25, .5, .6, .7, .8, .9, 1, 1.15)
print(len({r[0] for r in X}), "jogos,", len(X), "comparações\n--- ERRO da chance (pontos de %) contra a odd real de agora: odd velha x odd corrigida (K escolhido na outra metade)")
MELHOR = {}
for m, nome in (("p", "TOTAL"), ("s", "HANDICAP")):
    for d in (10, 20, 30, 45, 60, 75, 90, 120, 150, 180):
        x = [r for r in X if r[1] == m and r[3] == d]
        err = lambda ys, K: fmean(abs(corrigida(m, r[4], r[12], r[10], r[11], K) - r[13]) for r in ys)
        q = [[r for r in x if lado[r[0]] == h] for h in (0, 1)]
        ks = [min(KS, key=lambda K: err(q[h], K)) for h in (0, 1)]
        velha, nova = err(x, 0), (err(q[1], ks[0]) * len(q[1]) + err(q[0], ks[1]) * len(q[0])) / len(x)
        MELHOR[m, d] = ks
        tk = [100 * (r[7] - r[5]) for r in x]
        prev = [100 * (r[5] * r[12] / corrigida(m, r[4], r[12], r[10], r[11], fmean(ks)) - r[5]) for r in x]
        mov = [(u, v) for u, v in zip(tk, prev) if abs(u) >= 4]
        print(f"{nome} {d:3} s: ticks típicos {median(map(abs, tk)):.0f}, média {fmean(map(abs, tk)):.1f}, 10% piores {sorted(map(abs, tk))[int(.9 * len(tk))]:.0f}+ | erro {100 * velha:.2f} -> {100 * nova:.2f} ({nova / velha - 1:+.0%}) K {ks} | direção certa quando andou 4+: {sum(u * v > 0 for u, v in mov) / max(1, len(mov)):.0%} ({len(mov)})")
print("--- TOTAL, só onde a odd VELHA parecia ter valor (4 a 15%, meio a meio com a nossa conta e o placar de agora): para onde a odd foi, e o que a correção muda")
for d in (10, 20, 30, 45, 60, 75, 90, 120):
    K, g = fmean(MELHOR["p", d]), []
    for r in X:
        if r[1] != "p" or r[3] != d:
            continue
        n = nossa(r[0], r[4], r[11])
        if n is None:
            continue
        c = corrigida("p", r[4], r[12], r[10], r[11], K)
        fim = sum(G[r[0]]["fim"])
        for s, velha, agora, q0, q1, qn in ((1, r[5], r[7], r[12], r[13], n), (-1, r[6], r[8], 1 - r[12], 1 - r[13], 1 - n)):
            if s < 0 and r[2] < 36 or not 1.5 <= velha <= 3.5 or qn < .5:
                continue
            mist = lambda u: 1 / (1 + math.exp(-.5 * (math.log(lim(qn) / (1 - lim(qn))) + math.log(lim(u) / (1 - lim(u))))))
            cs = c if s > 0 else 1 - c
            est = velha * q0 / cs                 # odd que a casa deve estar pagando agora
            ev_velha, ev_est, ev_real = mist(q0) * velha - 1, mist(cs) * est - 1, mist(q1) * agora - 1
            g.append((ev_velha, ev_est, ev_real, 100 * (agora - velha), 100 * (est - velha), 0 if fim == r[4] else agora - 1 if (fim - r[4]) * s > 0 else -1))
    val = lambda e: .04 <= e <= .15
    A, B = [x for x in g if val(x[0])], [x for x in g if val(x[1])]
    real = [x for x in g if val(x[2])]
    print(f"{d:3} s: velha com valor {len(A)}, ainda tinha {sum(x[2] >= .04 for x in A) / len(A):.0%}, odd andou {fmean(x[3] for x in A):+.1f} ticks (previsto {fmean(x[4] for x in A):+.1f}), lucro na odd real {fmean(x[5] for x in A):+.1%}"
          f" | corrigida com valor {len(B)}, ainda tinha {sum(x[2] >= .04 for x in B) / len(B):.0%}, lucro {fmean(x[5] for x in B):+.1%} | das {len(real)} de verdade, a velha acha {sum(val(x[0]) for x in real) / len(real):.0%} e a corrigida {sum(val(x[1]) for x in real) / len(real):.0%}")
