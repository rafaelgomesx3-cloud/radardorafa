"""O passado dos times ajuda a prever a placa, além da nossa conta? (usuário, 29/12/2026: "pegue o histórico de jogos") Erro da previsão de cada time nos jogos ANTERIORES,
puxado para zero. Uso: python backtest/acrescimo_times.py <pasta dados> <radar-stats/dados/futebol/jogos> <saidas de ticks_cantos.py>..."""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1])
B = {str(x["id"]): x for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
P = {i: x for n in (0, 1) for i, x in json.load(open(D / f"paradas_{n}.json", encoding="utf-8")).items()}
prev = {}
for a in sys.argv[3:]:
    for r in sorted(json.load(open(a)), key=lambda r: r[3]):
        prev.setdefault((r[0], r[2]), r[5])
for q, ini in (("1T", "45"), ("FT", "90")):
    L = []
    for i, x in P.items():
        k = next((int(k[1]) for m, _, _, t in x if m.startswith(ini) and (k := re.search(r"announced (\d+) minute", t or ""))), None)
        if k and i in B and (i, q) in prev:
            L.append((B[i]["inicio"], B[i]["c"]["time"], B[i]["f"]["time"], prev[i, q], k))
    L.sort()
    for puxa in (3, 8):
        H, e0, e1, n = defaultdict(list), [], [], 0
        for _, c, f, p, k in L:
            aj = sum(sum(H[t]) / (len(H[t]) + puxa) for t in (c, f)) / 2
            if len(H[c]) + len(H[f]) >= 4:
                e0.append(abs(k - p)); e1.append(abs(k - p - aj)); n += 1
            H[c].append(k - p); H[f].append(k - p)
        print(f"{q}: {len(L)} jogos, {n} com passado; erro médio {fmean(e0):.2f} min -> {fmean(e1):.2f} com o passado dos times (puxa {puxa}) | viés {fmean(k - p for *_, p, k in L):+.2f}")
