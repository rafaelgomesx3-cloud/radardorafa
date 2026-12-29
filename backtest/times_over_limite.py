"""Times e contexto no over limite (pedido do usuário, 28/12/2026): o histórico do time NA FAIXA ajuda a prever mais um gol? E o placar com quem está atrás?
Só usa jogos anteriores de cada time (sem olhar o futuro). Uso: python backtest/times_over_limite.py <radar-stats/dados/futebol/jogos>"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

sys.stdout.reconfigure(encoding="utf-8")
J = {"1T": (range(15, 34), 45), "2T": (range(70, 81), 999)}
G = []
for f in Path(sys.argv[1]).glob("*.json"):
    for x in json.loads(f.read_text(encoding="utf-8")):
        c, z = x["c"], x["f"]
        if len(c["min_gols"]) == c["gols"] and len(z["min_gols"]) == z["gols"] and not x.get("prorrogacao"):
            G.append((x["inicio"], f.stem[:-5], x))
G.sort(key=lambda g: g[0])


def linha(rot, v, base):
    """v = [(jogo, saiu?, esperado do campeonato)]"""
    if len(v) < 60:
        return print(f"   {rot:44} {len(v)} jogos")
    d = [y - e for _, y, e in v]
    m = fmean(d)
    print(f"   {rot:44} {len(v):4} jogos | saiu {fmean(y for _, y, _ in v):.1%} | normal do campeonato {fmean(e for *_, e in v):.1%} | diferença {m:+.1%} (±{1.96 * (fmean((x - m) ** 2 for x in d) / len(d)) ** .5:.1%})")


for k, (ts, fim) in J.items():
    liga, time, gd, tot, R = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), []
    for n, (_, lg, x) in enumerate(G):
        c, z = x["c"], x["f"]
        ev = sorted([(m, 1) for m in c["min_gols"]] + [(m, -1) for m in z["min_gols"]])
        L = [t for t in ts if abs(sum(s for m, s in ev if m <= t)) <= 2]
        a, b = c["id"], z["id"]
        e = (sum(liga[lg]) + 30 * (.507 if k == "1T" else .518)) / (len(liga[lg]) + 30)
        if L:
            y = fmean(any(t < m <= fim for m, _ in ev) for t in L)
            if min(len(time[a]), len(time[b])) >= 6:
                enc = lambda v: sum(v) / (len(v) + 8)            # puxado para zero: poucos jogos
                T = L[len(L) // 2]
                p = sum(s for m, s in ev if m <= T)
                R.append(dict(n=n, y=y, e=e, t=enc(time[a]) + enc(time[b]), g=enc(tot[a]) + enc(tot[b]), forca=fmean(gd[a]) - fmean(gd[b]) + .35, p=p, d=n % 2, ym=any(T < m <= fim for m, _ in ev), gols=sum(m <= T for m, _ in ev),
                              nomes=(c["time"], z["time"]), lg=lg))
            liga[lg].append(y)
            for i in (a, b):
                time[i].append(y - e)
        for i, s in ((a, 1), (b, -1)):
            gd[i].append(s * (c["gols"] - z["gols"]))
            tot[i].append(c["gols"] + z["gols"] - 2.65)
    print(f"\n===== {k}: {len(R)} jogos com 6+ jogos anteriores de cada time")
    J3 = lambda ch: [sorted(R, key=lambda r: r[ch])[i * len(R) // 5:(i + 1) * len(R) // 5] for i in range(5)]
    for nome, ch in (("gols NA FAIXA nos jogos anteriores dos 2 times", "t"), ("gols no jogo TODO, jogos anteriores", "g")):
        print("  " + nome)
        for i, q in enumerate(J3(ch)):
            linha(("menos over", "2", "3", "4", "MAIS OVER")[i], [(r["n"], r["y"], r["e"]) for r in q], 0)
        for d in (0, 1):
            q = [r for r in J3(ch)[4] if r["d"] == d]
            linha(f"   mais over, metade {d + 1}", [(r["n"], r["y"], r["e"]) for r in q], 0)
    print(f"  CONTEXTO, no meio da faixa ({ts[len(ts) // 2]}')")
    fav = lambda r: (r["forca"] > .8) - (r["forca"] < -.8)
    C = (("empate", lambda r: r["p"] == 0), ("empate com favorito claro", lambda r: r["p"] == 0 and fav(r)), ("empate, jogo equilibrado", lambda r: r["p"] == 0 and not fav(r)), ("mandante perdendo por 1", lambda r: r["p"] == -1), ("visitante perdendo por 1", lambda r: r["p"] == 1),
         ("favorito claro perdendo por 1 ou 2", lambda r: fav(r) * r["p"] < 0), ("favorito claro ganhando por 1", lambda r: fav(r) * r["p"] == 1), ("favorito claro ganhando por 2", lambda r: fav(r) * r["p"] == 2), ("diferença de 2", lambda r: abs(r["p"]) == 2), ("0 x 0", lambda r: r["gols"] == 0), ("3+ gols já", lambda r: r["gols"] >= 3))
    for nome, f in C:
        linha(nome, [(r["n"], r["ym"], r["e"]) for r in R if f(r)], 0)
    base = fmean(r["ym"] - r["e"] for r in R)
    print(f"   (todos, no meio da faixa: {base:+.1%})")
    Z = J3("g")[4]
    ids = {r["n"] for r in Z}
    for nome, f in (("times over + favorito perdendo", lambda r: r["n"] in ids and fav(r) * r["p"] < 0), ("times over + empate", lambda r: r["n"] in ids and r["p"] == 0), ("times over + diferença de 1", lambda r: r["n"] in ids and abs(r["p"]) == 1)):
        linha(nome, [(r["n"], r["ym"], r["e"]) for r in R if f(r)], 0)
