"""Campeonatos com mais gol nas janelas do over limite (pedido do usuário, 28/12/2026): dos 15-33' até o intervalo e dos 70-80' até o fim.
Classifica com a taxa puxada para a média conforme o nº de jogos; mede se a diferença se repete (metade x metade) e, nas ligas com histórico, contra temporadas antigas.
Uso: python backtest/campeonatos_over_limite.py <radar-stats/dados/futebol/jogos> <football-data>"""
import csv
import io
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean, pvariance

sys.stdout.reconfigure(encoding="utf-8")
LG = {"eng.1": "E0", "eng.2": "E1", "sco.1": "SC0", "ger.1": "D1", "ger.2": "D2", "ita.1": "I1", "esp.1": "SP1", "fra.1": "F1", "ned.1": "N1", "bel.1": "B1", "por.1": "P1", "tur.1": "T1"}
J = {"1T": (range(15, 34), 45), "2T": (range(70, 81), 999)}
G = defaultdict(list)
for f in Path(sys.argv[1]).glob("*.json"):
    for x in json.loads(f.read_text(encoding="utf-8")):
        c, z = x["c"], x["f"]
        if len(c["min_gols"]) != c["gols"] or len(z["min_gols"]) != z["gols"] or x.get("prorrogacao"):
            continue
        ev = sorted([(m, 1) for m in c["min_gols"]] + [(m, -1) for m in z["min_gols"]])
        r = {}
        for k, (ts, fim) in J.items():
            v = [any(t < m <= fim for m, _ in ev) for t in ts if abs(sum(s for m, s in ev if m <= t)) <= 2]
            r[k] = fmean(v) if v else None
        G[f.stem[:-5]].append((x["inicio"], r))
H = defaultdict(list)
for f in Path(sys.argv[2]).glob("*.csv"):
    m = re.fullmatch(r"(\d{4})_([A-Z]+\d?)", f.stem)
    if m and m[1] in ("2122", "2223", "2324", "2425", "2526"):
        for r in csv.DictReader(io.StringIO(f.read_bytes().decode("utf-8-sig", "replace"))):
            try:
                H[m[2]].append((m[1], int(r["HTHG"]) + int(r["HTAG"]), int(r["FTHG"]) + int(r["FTAG"]) - int(r["HTHG"]) - int(r["HTAG"])))
            except (KeyError, ValueError, TypeError):
                pass


def corr(a, b):
    x, y = fmean(a), fmean(b)
    return sum((p - x) * (q - y) for p, q in zip(a, b)) / (sum((p - x) ** 2 for p in a) * sum((q - y) ** 2 for q in b)) ** .5


for k, n in (("1T", 1), ("2T", 2)):
    V = {l: [r[k] for _, r in sorted(g, key=lambda x: x[0]) if r[k] is not None] for l, g in G.items()}
    todos = [y for v in V.values() for y in v]
    med, s2 = fmean(todos), pvariance(todos)
    W = {l: v for l, v in V.items() if len(v) >= 80}
    entre = max(0, sum(len(v) * (fmean(v) - med) ** 2 for v in W.values()) / sum(map(len, W.values())) - s2 * len(W) / sum(map(len, W.values())))
    chi = sum((fmean(v) - med) ** 2 / (s2 / len(v)) for v in W.values()) / (len(W) - 1)
    print(f"\n===== {k}: {len(todos)} jogos, média {med:.1%} | espalhamento {chi:.2f} (1 = só acaso) | diferença real entre ligas ~{entre ** .5:.1%} | metades (pares x ímpares) correlação {corr([fmean(v[::2]) for v in W.values()], [fmean(v[1::2]) for v in W.values()]):+.2f}")
    L = [l for l in LG if len(H[LG[l]]) > 500 and l in W]
    h = {l: fmean(x[n] for x in H[LG[l]]) for l in L}
    print(f"   contra os gols do mesmo tempo em 5 temporadas antigas ({len(L)} ligas): correlação {corr([fmean(V[l]) for l in L], [h[l] for l in L]):+.2f}")
    for l, v in sorted(V.items(), key=lambda x: -(fmean(x[1]) * len(x[1]) * entre + med * s2) / (len(x[1]) * entre + s2)):
        a = len(v) * entre / (len(v) * entre + s2)
        print(f"   {l:24} {len(v):4} jogos | saiu {fmean(v):.1%} (±{1.96 * (s2 / len(v)) ** .5:.0%}) | ajustada {a * fmean(v) + (1 - a) * med:.1%}" + (f" | antigas: {h[l]:.2f} gols no tempo ({len(H[LG[l]])} jogos)" if l in h else ""))

    # as duas fontes juntas: a taxa esperada vem das temporadas antigas (ou da média, sem histórico) e os jogos desta temporada a corrigem
    mu, mh = -math.log(1 - med), fmean(h.values())
    taxa = lambda g: 1 - math.exp(-mu * g / mh)
    ano = {l: [fmean(y[n] for y in H[LG[l]] if y[0] == t) for t in sorted({y[0] for y in H[LG[l]]})] for l in L}
    muda = fmean(pvariance([taxa(g) for g in a]) * len(a) / (len(a) - 1) for a in ano.values())     # quanto a mesma liga muda de um ano para outro
    F = {}
    for l, v in V.items():
        m0, v0 = (taxa(h[l]), muda) if l in h else (med, max(entre, 1e-6))
        a = v0 / (v0 + s2 / len(v))
        F[l] = (m0 + a * (fmean(v) - m0), (v0 * (1 - a)) ** .5)
    print(f"   --- FINAL {k} (muda ~{muda ** .5:.1%} de um ano para outro)")
    for l, (x, e) in sorted(F.items(), key=lambda y: -y[1][0]):
        print(f"   {l:24} {x:.1%} (±{1.96 * e:.0%}), {len(V[l])} jogos")
