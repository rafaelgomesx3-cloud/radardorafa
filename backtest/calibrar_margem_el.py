"""Margem de erro da nossa odd justa na EuroLeague: 2024/25 e 2025/26, fórmulas do monitor, medida numa temporada e conferida na outra.
A linha de antes do jogo é a FORÇA dos times (linha_pre.calcular, só com jogos anteriores): não há histórico grátis do handicap.
Uso: python backtest/calibrar_margem_el.py <pasta com el2024.json e el2025.json>"""
import collections
import json
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import linha_pre  # noqa: E402
import odd_propria  # noqa: E402
import projecao  # noqa: E402
from calibrar_margem import DESVIOS, FI, melhor, perda  # noqa: E402

TS = (5, 8, 10, 13, 15, 18, 20, 23, 25, 28, 30, 33, 35, 37, 38)


def erros(arq):
    G = [j for j in json.load(open(arq)) if j["fim"] == j["of"] and sum(j["m"][40]) > 90]
    T, S = collections.defaultdict(lambda: {"casa": [], "fora": []}), [[0, 1e-9] for _ in range(4)]
    E, ant, n = {k: {t: [] for t in TS} for k in ("total", "hcp", "time")}, [], 0

    def perfil(t, adv, l):
        a, o, b = T[t], T[adv], "fora" if l == "casa" else "casa"
        x, y = a[l] if len(a[l]) >= 4 else a["casa"] + a["fora"], o[b] if len(o[b]) >= 4 else o["casa"] + o["fora"]
        if min(len(x), len(y)) < 4:
            return None
        L = [s[0] / s[1] for s in S]
        return [L[i] + .65 * (fmean(g[0][i] for g in x) - L[i] + fmean(g[1][i] for g in y) - L[i]) for i in range(4)]

    dias = collections.defaultdict(list)
    for j in G:
        dias[j["d"]].append(j)
    for d in sorted(dias):
        mando, r = linha_pre.calcular(ant) if len(ant) >= linha_pre.MIN_JOGOS else (0, {})
        for j in dias[d]:
            a, b, x, y = perfil(j["c"], j["f"], "casa"), perfil(j["f"], j["c"], "fora"), r.get(j["c"]), r.get(j["f"])
            if not (a and b and x and y):
                continue
            n += 1
            for t in TS:
                pc, pf = j["m"][t]
                f = [max(0, min(10, 10 * k + 10 - t)) / 10 for k in range(4)]
                nv = projecao.nova({}, pc, pf, 40 - t, 40, sum(u * v for u, v in zip(a, f)), sum(u * v for u, v in zip(b, f)))
                rs = projecao.resultado({}, pc, pf, 40 - t, 40, mando + x[0] - y[0], nv)
                E["total"][t].append(sum(j["fim"]) - sum(nv))
                E["hcp"][t].append(j["fim"][0] - j["fim"][1] - rs[0] + rs[1])
                E["time"][t] += [j["fim"][0] - nv[0], j["fim"][1] - nv[1]]
        for j in dias[d]:
            m = j["m"]
            q = [[m[10 * k + 10][s] - m[10 * k][s] for k in range(4)] for s in (0, 1)]
            T[j["c"]]["casa"].append((q[0], q[1]))
            T[j["f"]]["fora"].append((q[1], q[0]))
            ant.append((j["d"], j["c"], j["f"], q[0], q[1]))
            for k in range(4):
                S[k][0] += q[0][k] + q[1][k]
                S[k][1] += 2
    return n, E


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    (na, A), (nb, B) = (erros(Path(sys.argv[1]) / f"el{a}.json") for a in (2024, 2025))
    print(f"{na} jogos de 2024/25 e {nb} de 2025/26")
    nba = lambda k, t: odd_propria.margem(k, t / 10) if k in odd_propria.MARGEM else 9.99
    MA, MB, MT = ({k: {t: melhor(X[k][t]) for t in TS} for k in X} for X in (A, B, {k: {t: A[k][t] + B[k][t] for t in TS} for k in A}))
    for k in A:
        print(f"\n{k}: minuto: 24/25 / 25/26 / juntas (viés 24, viés 25) | margem da NBA")
        print("   " + "; ".join(f"{t}: {MA[k][t]:.1f}/{MB[k][t]:.1f}/{MT[k][t]:.1f} ({fmean(A[k][t]):+.1f}, {fmean(B[k][t]):+.1f}) | {nba(k, t):.1f}" for t in TS))
        v = lambda f: fmean([perda(B[k][t], f(MA, t)) for t in TS] + [perda(A[k][t], f(MB, t)) for t in TS])
        print("   erro na outra temporada: " + " ".join(f"x{m:g} {v(lambda M, t: M[k][t] * m):.4f}" for m in (.6, .75, .9, 1, 1.1, 1.25, 1.5)) + f" | margem da NBA {v(lambda M, t: nba(k, t)):.4f}")
        for nome, f in (("calibrada", lambda M, t: M[k][t]), ("a da NBA", lambda M, t: nba(k, t))):
            F = collections.defaultdict(list)
            for M, X in ((MA, B), (MB, A)):
                for t in TS:
                    for e in X[k][t]:
                        for d in DESVIOS:
                            p = FI(-d / f(M, t))
                            F[min(9, int(p * 10))].append((p, e > d))
            print(f"   {nome}: disse->saiu " + " | ".join(f"{fmean(x[0] for x in w):.0%}->{fmean(x[1] for x in w):.0%}" for _, w in sorted(F.items())))

    for merc, cs, usa in (("total", (0, .5, 1, 1.5, 2, 2.5, 3), 1), ("time", (0, .25, .5, .75, 1, 1.5), .5)):
        print(f"\n{merc} com o centro corrigido (pontos somados à projeção; margem e correção vêm da outra temporada):")
        corr = lambda X, c, merc=merc: {t: [e - c for e in X[merc][t]] for t in TS}
        for c in cs:
            pr = [fmean(perda(y[t], melhor(x[t])) for t in TS) for x, y in ((corr(A, c), corr(B, c)), (corr(B, c), corr(A, c)))]
            print(f"   +{c:g}: conferida em 25/26 {pr[0]:.4f}, em 24/25 {pr[1]:.4f}, média {fmean(pr):.4f}")
        F = collections.defaultdict(list)
        x, y = corr(A, usa), corr(B, usa)
        for X, Y in ((x, y), (y, x)):
            for t in TS:
                s = melhor(X[t])
                for e in Y[t]:
                    for d in DESVIOS:
                        p = FI(-d / s)
                        F[min(9, int(p * 10))].append((p, e > d))
        print(f"   com +{usa:g}: disse->saiu " + " | ".join(f"{fmean(q[0] for q in w):.0%}->{fmean(q[1] for q in w):.0%}" for _, w in sorted(F.items())))
        print(f"   margens com +{usa:g}:", [melhor(x[t] + y[t]) for t in TS])

if __name__ == "__main__":
    main()
