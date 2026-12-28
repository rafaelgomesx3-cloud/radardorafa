"""Total de escanteios ANTES do jogo pela nossa conta: média de cada time (a favor e contra, só jogos anteriores), média da liga, equilíbrio e Over 2.5.
Ajusta até 2024/25 e confere em 2025/26 e 2026/27, que a conta não viu. Uso: python backtest/calibrar_escanteios_pre.py <pasta football-data> (precisa do numpy)"""
import collections
import csv
import io
import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

MEIA, FREIO = 12, 8          # jogos para o peso cair à metade; jogos "de média" somados para não exagerar com pouco histórico
LINHAS = [7.5, 8.5, 9.5, 10.5, 11.5, 12.5]
W = .5 ** (1 / MEIA)


def ler(pasta):
    J = collections.defaultdict(list)
    for f in Path(pasta).glob("[0-9][0-9][0-9][0-9]_*.csv"):
        s, lg = f.stem.split("_")
        for r in csv.DictReader(io.StringIO(f.read_bytes().decode("utf-8-sig", "replace"))):
            try:
                d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
                hc, ac = int(float(r["HC"])), int(float(r["AC"]))
                h, e, a = next(tuple(1 / float(r[p + x]) for x in "HDA") for p in ("PS", "Avg", "BbAv", "B365") if all(r.get(p + x) for x in "HDA"))
                x, y = next((1 / float(r[m]), 1 / float(r[n])) for m, n in (("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("BbAv>2.5", "BbAv<2.5"), ("B365>2.5", "B365<2.5")) if r.get(m) and r.get(n))
                if not .2 < x / (x + y) < .92 or hc + ac == 0:
                    continue
                J[lg].append((d, s, r["HomeTeam"], r["AwayTeam"], hc, ac, (h - a) / (h + e + a), x / (x + y)))
            except (StopIteration, KeyError, ValueError, ZeroDivisionError, TypeError):
                pass
    return J


def tabela(J):
    X, y, S, L = [], [], [], []
    for lg, v in J.items():
        T, med = collections.defaultdict(lambda: [0.0, 0.0, 0.0]), collections.deque(maxlen=400)   # time -> soma a favor, contra, peso (acima da média da liga)
        for _, s, c, f, hc, ac, sup, o in sorted(v):
            if len(med) >= 100:
                mc, mf = np.mean([m[0] for m in med]), np.mean([m[1] for m in med])
                a, b = T[c], T[f]
                if a[2] > 3 and b[2] > 3:
                    q = [z / (t[2] + FREIO) for t in (a, b) for z in t[:2]]
                    X.append([1, mc + mf, q[0] + q[3], q[2] + q[1], abs(sup), sup, math.log(o / (1 - o))])
                    y.append(hc + ac), S.append(s), L.append(lg)
                for t, pro, con in ((a, hc - mc, ac - mf), (b, ac - mf, hc - mc)):
                    t[0], t[1], t[2] = t[0] * W + pro, t[1] * W + con, t[2] * W + 1
            med.append((hc, ac))
    return np.array(X), np.array(y, float), np.array(S), np.array(L)


def acima(mu, k):
    """Chance de passar de cada linha: binomial negativa de média mu e variância mu + mu²/k"""
    p, c, out, n = (k / (k + mu)) ** k, 0, [], 0
    for l in LINHAS:
        while n <= l:
            c, p, n = c + p, p * (n + k) / (n + 1) * mu / (k + mu), n + 1
        out.append(1 - c)
    return np.array(out)                                  # linhas x jogos


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    X, y, S, L = tabela(ler(sys.argv[1]))
    tr = S <= "2425"
    w = np.linalg.lstsq(X[tr], y[tr], rcond=None)[0]
    mu = np.clip(X @ w, 5, 16)
    k = float(np.sum(mu[tr] ** 2) / max(1e-9, np.sum((y[tr] - mu[tr]) ** 2 - mu[tr])))
    print(f"{tr.sum()} jogos para ajustar, {(~tr).sum()} para conferir | pesos {np.round(w, 3)} | k {k:.0f} | média {y[tr].mean():.2f}, desvio {y[tr].std():.2f}")
    P, liga = acima(mu, k), acima(np.clip(X[:, 1], 5, 16), k)
    ll = lambda p, v: -np.mean(v * np.log(p) + (1 - v) * np.log(1 - p))
    for s in ("2526", "2627"):
        q = S == s
        V = np.array([y[q] > l for l in LINHAS], float)
        print(f"\n{s}: {q.sum()} jogos | média prevista {mu[q].mean():.2f}, saiu {y[q].mean():.2f} | erro da chance: nossa conta {ll(P[:, q], V):.4f}, só a média da liga {ll(liga[:, q], V):.4f} | correlação {np.corrcoef(mu[q], y[q])[0, 1]:.2f}")
        for i, l in enumerate(LINHAS):
            print(f"   Over {l}: disse {P[i, q].mean():.1%}, saiu {V[i].mean():.1%}")
        p, v = P[:, q].ravel(), V.ravel()
        print("   por chance dita: " + " | ".join(f"{p[z].mean():.0%}->{v[z].mean():.0%} ({z.sum()})" for a in np.arange(.2, .8, .1) for z in [(p >= a) & (p < a + .1)] if z.sum() > 100))
        r = (y[q] - mu[q])
        print("   erro médio por liga: " + " ".join(f"{g} {r[L[q] == g].mean():+.1f}" for g in sorted(set(L[q]))))
    q = ~tr
    m = np.quantile(mu[q], [0, .1, .25, .75, .9, 1])
    print("\nprevisão x real, por faixa: " + " | ".join(f"{mu[q][z].mean():.1f}->{y[q][z].mean():.1f}" for a, b in zip(m, m[1:]) for z in [(mu[q] >= a) & (mu[q] <= b)]))


if __name__ == "__main__":
    main()
