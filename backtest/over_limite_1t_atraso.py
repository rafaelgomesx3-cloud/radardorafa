"""Over limite do 1º tempo com os parâmetros no ar (15-33', 6+ chutes em 10 min, odd 1,50-2,20, nossa+casa até -12%, 11 ligas, sem gol há 3 min): o que o atraso da odd
faz com ele, e estimar a odd ajuda? (usuário, 29/12/2026). Uso: python backtest/over_limite_1t_atraso.py <pasta dados> <saidas de over_limite_atraso.py>..."""
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean, median, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402

LG = {i: x["lg"].split("/")[1] for i, x in json.load(open(Path(sys.argv[1]) / "cantos_minuto.json", encoding="utf-8")).items()}
BOAS = {"eng.1", "eng.2", "esp.1", "ita.1", "ger.1", "fra.1", "ned.1", "por.1", "mex.1", "uefa.champions", "uefa.europa"}
R = sorted((r for a in sys.argv[2:] for r in json.load(open(a)) if 15 <= r[3] <= 33 and LG[r[0]] in BOAS), key=lambda r: (r[0], r[3]))
lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in R}))}
DS = (0, 15, 30, 60, 90)
print(len(lado), "jogos das 11 ligas")
for c in ("unibet", "bet365", "pinnacle"):
    x = [r for r in R if r[1] == c and (r[5] or 0) >= 6]
    for z, d in enumerate(DS):
        y = [r for r in x if r[9][z][0] > 1 and r[9][0][0] <= 3.5]
        f = fmean(r[9][0][0] / r[9][z][0] for r in y)
        for soma in ((0, 1) if d in (30, 60, 90) else (0,)):
            al, od, mi = {}, [], []
            for r in x:
                o, u = r[9][z]
                if r[0] in al or min(o, u) <= 1:
                    continue
                o, u = (o * f, u / f) if soma else (o, u)
                p = op.mista(aovivo.chance_1t(r[3] - 1, r[4]), o, u)
                if 1.5 <= o <= 2.2 and -.12 <= p * o - 1 <= .15:
                    al[r[0]] = (r[9][0][0] - 1 if r[8] else -1) if r[9][0][0] >= 1.5 else None
                    od.append(r[9][0][0]); mi.append(r[3])
            g = [v for v in al.values() if v is not None]
            h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
            print(f"{c} {d:2} s{' + alta' if soma else '':7}: {len(al):3} alertas, paga 1,50+ {len(g) / max(1, len(al)):.0%}, acerto {sum(v > 0 for v in g) / max(1, len(g)):.0%}, odd {fmean(od):.2f}, minuto {median(mi):.0f}, {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5:.0f}) metades {h[0]:+.1f}/{h[1]:+.1f}")
print("\npor faixa de minuto do alerta e de chutes (sem atraso, Unibet):")
for nome, k in (("minuto", lambda r: "15-20" if r[3] <= 20 else "21-26" if r[3] <= 26 else "27-33"), ("chutes", lambda r: "6" if r[5] == 6 else "7" if r[5] == 7 else "8+")):
    for c in ("unibet", "bet365"):
        F, vistos = {}, set()
        for r in R:
            if r[1] == c and (r[5] or 0) >= 6 and r[0] not in vistos and 1.5 <= r[9][0][0] <= 2.2 and op.mista(aovivo.chance_1t(r[3] - 1, r[4]), *r[9][0]) * r[9][0][0] - 1 >= -.12:
                vistos.add(r[0])
                F.setdefault(k(r), []).append(r[9][0][0] - 1 if r[8] else -1)
        print(f"  {nome} {c}: " + " | ".join(f"{a}: {len(v)} ap {sum(y > 0 for y in v)}V {sum(v):+.1f}" for a, v in sorted(F.items())))
