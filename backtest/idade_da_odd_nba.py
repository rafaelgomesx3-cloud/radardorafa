"""Quanto a odd vista envelhece com o atraso da fonte? NBA, jogos encerrados, Unibet segundo a segundo (usuário, 29/12/2026: "refine a props com jogos encerrados
da NBA gravados, estimar o atraso"). A cada minuto de jogo dos 24 aos 44: a linha principal vista há D segundos, e quanto ELA paga agora.
Uso: python backtest/idade_da_odd_nba.py ler <relogio.json> <saida.json> <parte.json.gz>... --fatia n/3   |   ... medir <saida.json>...
EuroLeague: acrescente --el no fim (minutos 20 a 38)."""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
EL = "--el" in sys.argv
if EL:
    sys.argv.remove("--el")
DS = (10, 20, 30, 45, 60, 75, 90, 120, 150, 180)
if sys.argv[1] == "ler":
    from nba_enxugar import em, jogos
    k = sys.argv.index("--fatia")
    n, de = map(int, sys.argv[k + 1].split("/"))
    N, out = json.load(open(sys.argv[2])), []
    for arq in sys.argv[4:k]:
        for i, j in jogos(arq, n, de):
            o = j["odds"].get("unibet")
            if i not in N or not o:
                continue
            ini = datetime.fromisoformat(j["ini"].replace("Z", "+00:00")).timestamp()
            for m, a, b in (("p", "over", "under"), ("s", "home", "away")):
                pares = [(float(q.split("|")[1]), s, o[q[:-len(a)] + b]) for q, s in o.items() if q.startswith(m + "|") and q.endswith("|" + a) and q[:-len(a)] + b in o]
                for t in range(20, 39) if EL else range(24, 45):
                    T = next((x[0] for x in N[i]["p"] if x[1] >= t * 60), None)
                    if T is None:
                        continue
                    T -= ini
                    ve = lambda h: min(((abs(u - v), l, u, v, s, z) for l, s, z in pares for u, v in [(em(s, h), em(z, h))] if u and v), default=None, key=lambda x: x[:2])
                    agora = ve(T)
                    for d in DS:
                        x = ve(T - d)
                        if x and agora:
                            out.append([i, m, t, d, x[1], x[2], x[3], em(x[4], T), em(x[5], T), agora[1]])
    json.dump(out, open(sys.argv[3], "w"))
    sys.exit(print(n, len({r[0] for r in out}), "jogos"))
R = [r for a in sys.argv[2:] for r in json.load(open(a))]
print(len({r[0] for r in R}), "jogos")
for m, nome in (("p", "TOTAL"), ("s", "HANDICAP")):
    for a, b in ((20, 29), (30, 37)) if EL else ((24, 35), (36, 41), (42, 44)):
        print(f"{nome} {a}-{b}'  (atraso: igual até 0,03 | caiu ou subiu mais de 4% | linha fora do ar ou suspensa | pontos que a linha principal andou)")
        for d in DS:
            x = [r for r in R if r[1] == m and a <= r[2] <= b and r[3] == d]
            fora = [r for r in x if not r[7] or not r[8]]
            v = [r for r in x if r[7] and r[8]]
            print(f"   {d:3} s: {sum(abs(r[7] - r[5]) <= .03 for r in v) / len(x):.0%} | {sum(abs(r[7] / r[5] - 1) > .04 for r in v) / len(x):.0%} | {len(fora) / len(x):.0%} | {sum(abs(r[9] - r[4]) for r in x) / len(x):.1f}   ({len(x)})")
