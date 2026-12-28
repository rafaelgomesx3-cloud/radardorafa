"""Under de gols ao vivo com os jogos da temporada 2026/27 como base (pedido do usuário, 28/12/2026): a nossa conta (1 - aovivo.chance_mais) acerta o Under?
E o histórico de poucos gols dos dois times (só jogos anteriores) acrescenta algo à odd de antes do jogo?
Uso: python backtest/under_temporada.py <pasta football-data> <radar-stats/dados/futebol/jogos>"""
import collections
import csv
import io
import json
import math
import random
import re
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean

from calibrar_futebol import LG, sim

R = Path(__file__).resolve().parents[1]


def jogos(fd, js):
    G = []
    for lg, cod in LG.items():
        a, b = Path(fd) / f"2627_{cod}.csv", next(iter(Path(js).glob(f"{lg}_*.json")), None)
        if not a.exists() or not b:
            continue
        O = collections.defaultdict(list)
        for r in csv.DictReader(io.StringIO(a.read_bytes().decode("utf-8-sig", "replace"))):
            try:
                d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
                x, y = next((1 / float(r[m]), 1 / float(r[n])) for m, n in (("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("B365>2.5", "B365<2.5")) if r.get(m) and r.get(n))
                O[int(r["FTHG"]), int(r["FTAG"])].append((d, r["HomeTeam"], r["AwayTeam"], x / (x + y)))
            except (StopIteration, KeyError, ValueError, ZeroDivisionError):
                pass
        ant, lig = collections.defaultdict(list), []
        for x in sorted(json.loads(b.read_text(encoding="utf-8")), key=lambda x: x["inicio"]):
            c, z = x["c"], x["f"]
            tot = c["gols"] + z["gols"]
            d = datetime.fromisoformat(x["inicio"].replace("Z", "+00:00")).replace(tzinfo=None)
            k = max(((sim(c["time"], o[1]) + sim(z["time"], o[2]), o[3]) for o in O[c["gols"], z["gols"]] if abs((o[0] - d).total_seconds()) < 36 * 3600), default=(0, 0))
            hc, hz = ant[c["id"]], ant[z["id"]]
            if k[0] > 1 and .2 < k[1] < .95 and len(c["min_gols"]) == c["gols"] and len(z["min_gols"]) == z["gols"]:
                # taxa de Under 2.5 dos dois times nos jogos anteriores, menos a da liga até ali (None com menos de 6 jogos)
                h = fmean([v < 3 for v in hc + hz]) - fmean([v < 3 for v in lig]) if min(len(hc), len(hz)) >= 6 else None
                G.append({"p": k[1], "c": c["min_gols"], "f": z["min_gols"], "h": h})
            hc.append(tot)
            hz.append(tot)
            lig.append(tot)
    return G


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    env = {"math": math}
    exec(re.search(r"^def chance_mais.*?(?=\n\n\n)", (R / "aovivo.py").read_text(encoding="utf-8"), re.S | re.M)[0], env)
    f = env["chance_mais"]
    G = jogos(*sys.argv[1:3])
    print(f"{len(G)} jogos; {sum(g['h'] is not None for g in G)} com 6+ jogos anteriores dos dois times")
    L = []  # uma linha por jogo, minuto e aposta
    for i, g in enumerate(G):
        for t in range(10, 81, 5):
            a, b = sum(m <= t for m in g["c"]), sum(m <= t for m in g["f"])
            if abs(a - b) > 1:
                continue
            falta = len(g["c"]) + len(g["f"]) - a - b
            for n in (1, 2):
                L.append({"i": i, "t": t, "n": n, "ja": a + b, "emp": a == b, "o": g["p"], "p": 1 - f(n, t, g["p"]), "s": falta < n, "h": g["h"]})

    def linha(nome, x):
        if len({v["i"] for v in x}) < 40:
            return
        d, s = fmean(v["p"] for v in x), fmean(v["s"] for v in x)
        por = collections.defaultdict(list)
        for v in x:
            por[v["i"]].append(v["s"] - v["p"])
        m = s - d
        ep = math.sqrt(sum(sum(e - m for e in v) ** 2 for v in por.values())) / len(x)       # erro padrão por jogo
        print(f"   {nome}: disse {d:.1%}, saiu {s:.1%} ({m * 100:+.1f} ± {ep * 196:.1f}) | {len(por)} jogos")

    for n, nome in ((1, "não sair mais gol"), (2, "sair no máximo mais 1")):
        x = [v for v in L if v["n"] == n]
        print(f"\nUnder: {nome}")
        for a, b in ((10, 25), (30, 45), (50, 60), (65, 80)):
            linha(f"{a} a {b}'", [v for v in x if a <= v["t"] <= b])
        for q in range(0, 5):
            linha(f"{q} gols no placar", [v for v in x if v["ja"] == q])
        linha("empatado", [v for v in x if v["emp"]])
        linha("1 de diferença", [v for v in x if not v["emp"]])
        for a, b in ((.2, .45), (.45, .52), (.52, .6), (.6, .95)):
            linha(f"Over 2.5 pré {a:.0%} a {b:.0%}", [v for v in x if a <= v["o"] < b])
        for a, b in ((0, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .7), (.7, .8), (.8, 1)):
            linha(f"conta diz {a:.0%} a {b:.0%}", [v for v in x if a <= v["p"] < b])
        for nome2, c in (("times de MUITO Under (10+ pts acima da liga)", lambda h: h >= .10), ("times na média", lambda h: -.10 < h < .10), ("times de pouco Under", lambda h: h <= -.10)):
            linha(nome2, [v for v in x if v["h"] is not None and c(v["h"])])

    print("\nSomar o histórico dos times à conta (peso medido em 4/5 dos jogos, conferido no 1/5 que ficou de fora):")
    x = [v for v in L if v["h"] is not None]
    lg = lambda p: math.log(p / (1 - p))
    lo = lambda v, w: 1 / (1 + math.exp(-lg(min(.99, max(.01, v["p"]))) - w[0] - w[1] * v["h"]))
    perda = lambda xs, w: -fmean(math.log(lo(v, w) if v["s"] else 1 - lo(v, w)) for v in xs)
    ids = sorted({v["i"] for v in x})
    random.Random(1).shuffle(ids)
    grupo = {j: k % 5 for k, j in enumerate(ids)}
    tot = {"conta": 0, "só nível": 0, "nível + times": 0}
    for q in range(5):
        A, B = [v for v in x if grupo[v["i"]] != q], [v for v in x if grupo[v["i"]] == q]

        def ajustar(livres):
            w = [0.0, 0.0]
            for _ in range(8):  # Newton
                g0 = [0, 0]
                H = [[1e-9, 0], [0, 1e-9]]
                for v in A:
                    p, u = lo(v, w), (1, v["h"])
                    for a in range(livres):
                        g0[a] += (v["s"] - p) * u[a]
                        for b in range(livres):
                            H[a][b] += p * (1 - p) * u[a] * u[b]
                if livres == 1:
                    w[0] += g0[0] / H[0][0]
                else:
                    det = H[0][0] * H[1][1] - H[0][1] ** 2
                    w = [w[0] + (H[1][1] * g0[0] - H[0][1] * g0[1]) / det, w[1] + (H[0][0] * g0[1] - H[0][1] * g0[0]) / det]
            return w
        w1, w2 = ajustar(1), ajustar(2)
        for k, w in (("conta", (0, 0)), ("só nível", w1), ("nível + times", w2)):
            tot[k] += perda(B, w) / 5
        print(f"   parte {q + 1}: nível {w1[0]:+.3f}; com times: nível {w2[0]:+.3f}, peso {w2[1]:+.2f}")
    print("   erro da chance: " + ", ".join(f"{k} {v:.5f}" for k, v in tot.items()))


if __name__ == "__main__":
    main()
