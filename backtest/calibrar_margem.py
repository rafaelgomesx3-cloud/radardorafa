"""Ponto certo da margem de erro da nossa odd justa no basquete (pedido do usuário, 28/12/2026): nem rígida nem solta. As fórmulas REAIS do monitor
(projecao.nova e projecao.resultado) na NBA 2025/26 inteira, perfil só com jogos anteriores; margem medida na 1ª metade e conferida na 2ª.
Uso: python backtest/calibrar_margem.py nba_2025-26.json   (feito por calibrar_extrai.py)"""
import collections
import json
import math
import random
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import odd_propria  # noqa: E402
import projecao  # noqa: E402

FI = lambda z: .5 + .5 * math.erf(z / math.sqrt(2))
TS = (6, 9, 12, 15, 18, 21, 24, 27, 30, 33, 36, 39, 42, 44, 46)
DESVIOS = (-12, -9, -6, -4, -2, 2, 4, 6, 9, 12)


def carregar(arq):
    G = [j for j in json.load(open(arq)).values() if j["q"] >= 4 and j["sp"] not in (None, "") and sum(j["m"][48]) > 120]
    n = collections.Counter(t for j in G for t in (j["c"], j["f"]))
    G = sorted((j for j in G if min(n[j["c"]], n[j["f"]]) >= 20), key=lambda j: j["d"])
    T, S, out = collections.defaultdict(lambda: {"casa": [], "fora": []}), [[0, 1e-9] for _ in range(4)], []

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
        for j in dias[d]:
            a, b = perfil(j["c"], j["f"], "casa"), perfil(j["f"], j["c"], "fora")
            if a and b:
                out.append((j, a, b))
        for j in dias[d]:
            m = j["m"]
            q = [[m[12 * k + 12][s] - m[12 * k][s] for k in range(4)] for s in (0, 1)]
            T[j["c"]]["casa"].append((q[0], q[1]))
            T[j["f"]]["fora"].append((q[1], q[0]))
            for k in range(4):
                S[k][0] += q[0][k] + q[1][k]
                S[k][1] += 2
    return out


def erros(R):
    """{mercado: {minuto: [final - projeção por jogo]}}"""
    E = {k: {t: [] for t in TS} for k in ("total", "hcp", "time")}
    for j, a, b in R:
        for t in TS:
            pc, pf = j["m"][t]
            f = [max(0, min(12, 12 * k + 12 - t)) / 12 for k in range(4)]
            nv = projecao.nova({}, pc, pf, 48 - t, 48, sum(x * y for x, y in zip(a, f)), sum(x * y for x, y in zip(b, f)))
            rs = projecao.resultado({}, pc, pf, 48 - t, 48, float(j["sp"]), nv)  # home_team_spread: positivo = mandante favorito
            E["total"][t].append(sum(j["fim"]) - sum(nv))
            E["hcp"][t].append(j["fim"][0] - j["fim"][1] - rs[0] + rs[1])
            E["time"][t] += [j["fim"][0] - nv[0], j["fim"][1] - nv[1]]
    return E


def perda(es, s, mult=1):
    """Erro médio da chance para linhas a 2, 4, 6, 9 e 12 pontos da projeção, dos dois lados (menor = melhor)."""
    t = 0
    for d in DESVIOS:
        p = min(.985, max(.015, FI(-d / (s * mult))))
        n = sum(e > d for e in es)
        t -= n * math.log(p) + (len(es) - n) * math.log(1 - p)
    return t / len(es) / len(DESVIOS)


def melhor(es):
    """A margem que menos erra a chance (e não o desvio simples, que as prorrogações esticam)."""
    return min((x / 10 for x in range(15, 260, 2)), key=lambda s: perda(es, s))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    R = carregar(sys.argv[1])
    c = len(R) // 2
    A, B, tudo = erros(R[:c]), erros(R[c:]), erros(R)
    print(f"{len(R)} jogos; medida numa metade e conferida na outra, nos dois sentidos (corte em {R[c][0]['d']})")
    velha = lambda k, t: odd_propria.margem({"total": "total", "hcp": "hcp", "time": "time"}[k], t / 12)
    MA, MB, MT = ({k: {t: melhor(X[k][t]) for t in TS} for k in X} for X in (A, B, tudo))
    for k in ("total", "hcp", "time"):
        print(f"\n{k}: minuto: 1ª metade / 2ª / todos (viés) | hoje")
        print("   " + "; ".join(f"{t}: {MA[k][t]:.1f}/{MB[k][t]:.1f}/{MT[k][t]:.1f} ({fmean(tudo[k][t]):+.1f})" + (f" | {velha(k, t):.1f}" if k in odd_propria.MARGEM else "") for t in TS))
    print("\nErro da chance em jogos que a conta não viu, com a margem mais apertada (rígida) ou mais aberta (1 = a calibrada):")
    for k in ("total", "hcp", "time"):
        v = lambda f: fmean([perda(B[k][t], f(MA, t)) for t in TS] + [perda(A[k][t], f(MB, t)) for t in TS])
        print(f"   {k}: " + " ".join(f"x{m:g} {v(lambda M, t: M[k][t] * m):.4f}" for m in (.6, .75, .9, 1, 1.1, 1.25, 1.5)) + (f" | a de hoje {v(lambda M, t: velha(k, t)):.4f}" if k in odd_propria.MARGEM else ""))
    print("\nO que a conta diz -> o que saiu, em jogos não vistos:")
    for k in ("total", "hcp", "time"):
        F = collections.defaultdict(list)
        for M, X in ((MA, B), (MB, A)):
            for t in TS:
                for e in X[k][t]:
                    for d in DESVIOS:
                        p = FI(-d / M[k][t])
                        F[min(9, int(p * 10))].append((p, e > d))
        print(f"   {k}: " + " | ".join(f"{fmean(x[0] for x in v):.0%}->{fmean(x[1] for x in v):.0%}" for _, v in sorted(F.items())))


if __name__ == "__main__":
    main()
