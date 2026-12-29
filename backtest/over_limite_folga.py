"""Over limite do 2º tempo (70-80'): quanto custa aceitar odd abaixo da mínima (folga)? Pressão 4+ chutes ou favorito perdendo, 1 por jogo (usuário, 29/12/2026:
"sem deixar de priorizar o método e a precificação"). Uso: python backtest/over_limite_folga.py <saidas de over_limite_atraso.py>..."""
import json
import sys
from pathlib import Path
from statistics import pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402

R = sorted((r for a in sys.argv[1:] for r in json.load(open(a)) if 70 <= r[3] <= 80), key=lambda r: (r[0], r[3]))
lado, MIN = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in R}))}, {}
for z, d in ((0, 0), (2, 30)):
    for folga in (0, .03, .06, .09, .12):
        txt, tudo = [], []
        for c in ("unibet", "bet365", "pinnacle"):
            al = {}
            for r in R:
                if r[1] != c or r[0] in al or not ((r[5] or 0) >= 4 or (r[6] or 0) < 0) or min(r[9][z]) <= 1:
                    continue
                p = aovivo.chance_mais(1, r[3] - 1, r[4])
                p = 1 - (1 - p) ** 1.1 if (r[6] or 0) < 0 else p
                k = round(p, 2)
                MIN.setdefault(k, max(1.5, aovivo.odd_de_entrada(k)))
                piso, (o, u) = max(1.5, MIN[k] * (1 - folga)), r[9][z]
                if piso <= o <= 3.5 and op.mista(p, o, u) * o - 1 <= .15:
                    al[r[0]] = (r[9][0][0] - 1 if r[8] else -1) if r[9][0][0] >= piso - .005 else None
            g = [v for v in al.values() if v is not None]
            h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
            txt.append(f"{c} {len(g)} ap {sum(v > 0 for v in g)}V {sum(g):+.1f} (±{1.96 * pstdev(g) * len(g) ** .5 if len(g) > 1 else 0:.0f}; {h[0]:+.0f}/{h[1]:+.0f})")
        print(f"atraso {d:2} s, até {folga:.0%} abaixo da mínima: " + " | ".join(txt))
