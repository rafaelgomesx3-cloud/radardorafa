"""Canto limite sem a linha na fonte: dá para estimar a odd da casa só pelo minuto? (usuário, 29/12/2026: "o alerta pode sair, você estimando a odd")
Odd típica = mediana da outra metade dos jogos. Entra na odd REAL, só quando ela paga a mínima. Uso: python backtest/canto_odd_estimada.py <saidas de ticks_cantos.py>..."""
import json
import sys
from statistics import fmean, median, pstdev, quantiles

sys.stdout.reconfigure(encoding="utf-8")
R = [r for a in sys.argv[1:] for r in json.load(open(a))]
CORTE = {"1T": 3, "FT": 5}
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        x = sorted((r for r in R if r[1] == casa and r[2] == q and r[7][0]), key=lambda r: (r[0], r[3]))
        lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in x}))}
        ms = sorted({r[3] for r in x})
        tip = {(m, k): median(o) for m in ms for k in (0, 1) if len(o := [r[7][0] for r in x if r[3] == m and lado[r[0]] != k]) > 9}
        print(f"\n{casa} {q}: odd típica (1/4 a 3/4 dos jogos) no relógio: " + ", ".join(f"{m - 1}' {median(o):.2f} ({quantiles(o)[0]:.2f}-{quantiles(o)[2]:.2f})" for m in ms if len(o := [r[7][0] for r in x if r[3] == m]) > 9))
        for nome in ("odd real", "estimada"):
            for ev in (.05, .10):
                al = {}
                for r in x:
                    m = max(1.57, (1 + .05) / r[4])
                    o = r[7][0] if nome == "odd real" else tip.get((r[3], lado[r[0]]), 0)
                    if r[0] not in al and r[5] >= CORTE[q] and max(1.57, (1 + ev) / r[4]) <= o <= 3.5:
                        al[r[0]] = (r[7][0] - 1 if r[6] else -1) if r[7][0] >= m - .005 else None
                g = [v for v in al.values() if v is not None]
                h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
                if g:
                    print(f"  {nome}, valor {ev:.0%}+: {len(al)} alertas, {len(g)} pagam a mínima ({len(g) / len(al):.0%}), {sum(v > 0 for v in g)}V{sum(v < 0 for v in g)}D {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5:.0f}) metades {h[0]:+.1f}/{h[1]:+.1f}")
