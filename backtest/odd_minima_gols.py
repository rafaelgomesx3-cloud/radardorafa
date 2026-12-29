"""A odd mínima pedida nos gols está alta demais? (pergunta do usuário, 28/12/2026) Chance da nossa conta x chance da casa x o que saiu, por chutes nos últimos 10 min.
Uso: python backtest/odd_minima_gols.py <pasta dados>   (tabelas de gols_odd_real.py)"""
import json
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[1]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
placar = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if placar.get((x[0], x[1] - 3)) == x[2] + x[3] == placar.get((x[0], x[1] - 1)) and abs(x[2] - x[3]) <= 2]
for nome, q, de, ate, minimo in (("1º TEMPO, mais um gol até o intervalo, 15 a 33'", "g1", 15, 33, .03), ("JOGO, mais um gol, 48 a 69'", "g", 48, 69, .03), ("JOGO, mais um gol, 70 a 80'", "g", 70, 80, .03)):
    print("\n" + nome)
    for casa in ("unibet", "bet365", "pinnacle"):
        for r, lo, hi in (("0 a 2 chutes", 0, 2), ("3 e 4", 3, 4), ("5 ou mais", 5, 99)):
            Y = [x for x in X if de <= x[1] <= ate and lo <= x[5] <= hi and f"{casa}|{q}|0" in x[7]]
            if len({x[0] for x in Y}) < 15:
                continue
            L = []
            for x in Y:
                o, u = x[7][f"{casa}|{q}|0"][:2]
                p = aovivo.chance_1t(x[1], x[4]) if q == "g1" else aovivo.chance_mais(1, x[1], x[4])
                m = op.mista(p, o, u)
                L.append((p, (1 / o) / (1 / o + 1 / u), (x[9] if q == "g1" else x[8]) > 0, o, (1 + minimo) / m, 1 / o + 1 / u - 1, o >= (1 + minimo) / m))
            j = {}
            for x, l in zip(Y, L):
                j.setdefault(x[0], []).append(l[2])
            e = 1.96 * (fmean(l[2] for l in L) * (1 - fmean(l[2] for l in L)) / len(j)) ** .5
            c = [fmean(l[k] for l in L) for k in range(7)]
            print(f"  {casa:8} {r:12} ({len(j):3} jogos): nossa {c[0]:.0%} | casa {c[1]:.0%} | saiu {c[2]:.0%} (±{e:.0%}) | odd da casa {c[3]:.2f}, mínima pedida {c[4]:.2f} | margem da casa {c[5]:.1%} | a odd chega à mínima em {c[6]:.1%} dos minutos")
