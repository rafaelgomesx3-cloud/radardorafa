"""Acréscimo CURTO previsto: o Under do canto limite paga? Uma aposta por jogo e tempo, odd de agora e a odd exigida pela nossa conta (usuário, 29/12/2026).
Uso: python backtest/placa_curta_under.py <pasta dados>"""
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean, pstdev

sys.stdout.reconfigure(encoding="utf-8")
C = [r for n in (1, 2) for r in json.load(open(Path(sys.argv[1]) / f"cantos_regra_{n}.json"))]
for casa in ("unibet", "bet365"):
    for q, cortes in (("1T", (1, 1.5, 2, 3)), ("FT", (3.5, 4, 5))):
        x = sorted((r for r in C if r[1] == casa and r[3] == q and r[13]), key=lambda r: (r[0], r[4]))
        lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in x}))}
        for c in cortes:
            for ev in (-9, .05, .10):
                J = {}
                for r in x:
                    u = r[11] * r[13] / (1 - r[13])
                    if r[0] not in J and r[6] < c and 1.5 <= u <= 3.5 and (1 - r[5]) * u - 1 >= ev:
                        J[r[0]] = (-1 if r[14] else u - 1, u)
                g = [v for v, _ in J.values()]
                if len(g) > 9:
                    h = [sum(v for i, (v, _) in J.items() if lado[i] == k) for k in (0, 1)]
                    print(f"{casa} {q} previsto < {c} valor {'qualquer' if ev < 0 else f'{ev:.0%}+'}: {len(g)} ap, {sum(v > 0 for v in g)}V, odd {fmean(u for _, u in J.values()):.2f}, {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5:.0f}) ROI {fmean(g):+.0%} metades {h[0]:+.1f}/{h[1]:+.1f}")
