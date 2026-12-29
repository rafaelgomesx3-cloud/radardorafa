"""Canto limite: campeonatos, times e contexto que mais dão o canto que falta (pedido do usuário, 29/12/2026: "faça o mesmo com os cantos limite").
Relógio 38-42' (1T) e 83-87' (FT). Compara com a chance média do mesmo minuto; o placar vem da base própria. Uso: python backtest/cantos_classifica.py <pasta dados> <jogos radar-stats>"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean, pvariance

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1])
V = json.load(open(D / "cantos_minuto.json", encoding="utf-8"))
B = {str(x["id"]): x for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
MS, FIM = {"1T": range(39, 44), "FT": range(84, 89)}, {"1T": 45, "FT": 90}
G = []
for i, j in V.items():
    b, ev = B.get(i), j["ev"]
    if not b or not ev or max(e[1] for e in ev) < 85 or any(e[1] > 90 and not e[2] for e in ev) or any(len(b[q]["min_gols"]) != b[q]["gols"] for q in "cf"):
        continue
    G.append({"id": i, "lg": j["lg"].split("/")[1], "data": j["data"], "ev": ev, "b": b, "C": [e[1] for e in ev if e[0] == "C"]})
G.sort(key=lambda g: g["data"])
# tabela de cada liga na data do jogo, só com jogos anteriores da base
pts, jg = defaultdict(Counter), defaultdict(Counter)
R = sorted(((x["inicio"], str(x["id"]), f.stem.rsplit("_", 1)[0], x) for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))), key=lambda r: r[:2])
pos, alvo = {}, {g["id"] for g in G}
for _, i, l, x in R:
    a, z = x["c"]["time"], x["f"]["time"]
    if i in alvo and len(pts[l]) >= 16 and min(jg[l][a], jg[l][z]) >= 6:
        o = sorted(jg[l], key=lambda t: -pts[l][t] / jg[l][t])
        pos[i] = o.index(a) / len(o), o.index(z) / len(o)
    s = x["c"]["gols"] - x["f"]["gols"]
    for t, d in ((a, s), (z, -s)):
        pts[l][t] += 3 if d > 0 else 1 if d == 0 else 0
        jg[l][t] += 1
print(len(G), "jogos com o minuto dos escanteios")


def linha(nome, v):
    """v = [[saiu - média do minuto, ...] de cada jogo]. Pesa por minuto, com a margem agrupada por jogo: a média por jogo inflaria os grupos de que o jogo sai quando o canto acontece."""
    if len(v) < 15:
        return
    m = lambda w: sum(map(sum, w)) / sum(map(len, w))
    e = 1.96 * sum((sum(x) - m(v) * len(x)) ** 2 for x in v) ** .5 / sum(map(len, v))
    print(f"   {nome:44} {len(v):4} jogos | {m(v) * 100:+5.1f} pts (±{e * 100:.1f}) | metades {m(v[::2]) * 100:+.1f} / {m(v[1::2]) * 100:+.1f}")


for q in ("1T", "FT"):
    pl = lambda g, t: (sum(m <= t for m in g["b"]["c"]["min_gols"]), sum(m <= t for m in g["b"]["f"]["min_gols"]))
    vale = lambda g, t: abs(pl(g, t)[0] - pl(g, t)[1]) <= 2
    sai = lambda g, t: any(t < m <= FIM[q] for m in g["C"])
    med = {t: fmean(sai(g, t) for g in G if vale(g, t)) for t in MS[q]}
    print(f"\n===== {q}: chance média do canto por minuto do relógio: " + " | ".join(f"{t - 1}' {p:.1%}" for t, p in med.items()))
    F = defaultdict(list)       # fator -> [média, no jogo, de (saiu - média do minuto)]
    L = defaultdict(list)
    T = defaultdict(list)
    for g in G:
        r = defaultdict(list)
        for t in MS[q]:
            if not vale(g, t):
                continue
            y, (gc, gf) = sai(g, t) - med[t], pl(g, t)
            d = gc - gf
            pr = Counter((e[0], e[3]) for e in g["ev"] if e[0] in "SC" and t - 10 < e[1] <= t)
            soma = {k: pr["S", k] + pr["C", k] for k in "cf"}
            tot, cs = soma["c"] + soma["f"] + pr["S", None], sum(t - 10 < m <= t for m in g["C"])
            n = sum(m <= t for m in g["C"])
            r["todos"].append(y)
            r[f"pressão (chutes+cantos 10 min) {'0-2' if tot < 3 else '3-5' if tot < 6 else '6+'}"].append(y)
            r[f"cantos nos últimos 10 min {'0' if not cs else '1' if cs == 1 else '2' if cs == 2 else '3+'}"].append(y)
            r[f"cantos no jogo até ali {'poucos' if n < (3 if q == '1T' else 7) else 'muitos' if n > (5 if q == '1T' else 11) else 'médio'}"].append(y)
            r[f"placar: diferença {abs(d)}"].append(y)
            if d:
                a, b = ("c", "f") if d < 0 else ("f", "c")
                if abs(d) == 1:
                    r["quem perde por 1 pressiona mais" if soma[a] > soma[b] else "quem perde por 1 NÃO pressiona mais"].append(y)
                    r[f"{'mandante' if a == 'c' else 'visitante'} perde por 1"].append(y)
                if g["id"] in pos:
                    p = pos[g["id"]][0 if a == "c" else 1]
                    r["perde e está no topo (25%)" if p < .25 else "perde e está no fundo (25%)" if p >= .75 else "perde e está no meio"].append(y)
            else:
                r["empate com pressão 6+" if tot >= 6 else "empate sem pressão 6+"].append(y)
        for k, v in r.items():
            F[k].append(v)
        if r["todos"]:
            y = fmean(r["todos"])
            L[g["lg"]].append(y)
            for k in "cf":
                T[g["lg"], g["b"][k]["time"]].append(y)
    for k in sorted(F):
        linha(k, F[k])
    s2 = pvariance([y for v in L.values() for y in v])
    n, chi = sum(map(len, L.values())), sum(fmean(v) ** 2 * len(v) / s2 for v in L.values()) / (len(L) - 1)
    entre = max(0, (chi - 1) * s2 * (len(L) - 1) / n)
    print(f"   CAMPEONATOS: espalhamento {chi:.2f} (1 = só acaso), diferença real ~{entre ** .5:.1%}")
    for l, v in sorted(L.items(), key=lambda x: -fmean(x[1])):
        a = len(v) * entre / (len(v) * entre + s2)
        linha(f"{l} (ajustada {a * fmean(v) * 100:+.1f})", [[x] for x in v])
    W = [v for v in T.values() if len(v) >= 6]
    x, y = [fmean(v[::2]) for v in W], [fmean(v[1::2]) for v in W]
    mx, my = fmean(x), fmean(y)
    c = sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)) ** .5
    print(f"   TIMES: {len(W)} com 6+ jogos; a fama se repete? correlação entre as metades {c:+.2f} (acaso ±{1.96 / len(W) ** .5:.2f})")
