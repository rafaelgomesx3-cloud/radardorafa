"""A conta de gols do futebol (aovivo.chance_mais) diz o que sai? Jogos de 2026/27 com a chance de Over 2.5 da Pinnacle antes do jogo (football-data) e o minuto
de cada gol (radar-stats), dos 10 aos 80'. Uso: python backtest/calibrar_futebol.py <pasta football-data> <radar-stats/dados/futebol/jogos>"""
import collections
import csv
import io
import json
import math
import re
import sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from statistics import fmean

LG = {"eng.1": "E0", "eng.2": "E1", "sco.1": "SC0", "ger.1": "D1", "ger.2": "D2", "ita.1": "I1", "esp.1": "SP1", "fra.1": "F1", "ned.1": "N1", "bel.1": "B1", "por.1": "P1", "tur.1": "T1"}
sim = lambda a, b: SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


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
        for x in json.loads(b.read_text(encoding="utf-8")):
            c, z = x["c"], x["f"]
            if len(c["min_gols"]) != c["gols"] or len(z["min_gols"]) != z["gols"]:
                continue
            d = datetime.fromisoformat(x["inicio"].replace("Z", "+00:00")).replace(tzinfo=None)
            k = max(((sim(c["time"], o[1]) + sim(z["time"], o[2]), o[3]) for o in O[c["gols"], z["gols"]] if abs((o[0] - d).total_seconds()) < 36 * 3600), default=(0, 0))
            if k[0] > 1 and .2 < k[1] < .95:
                G.append((k[1], c["min_gols"] + z["min_gols"]))
    return G


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fonte = (Path(__file__).resolve().parents[1] / "aovivo.py").read_text(encoding="utf-8")
    env = {"math": math}
    exec(re.search(r"^def chance_mais.*?(?=\n\n\n)", fonte, re.S | re.M)[0], env)      # a função do monitor, sem carregar o monitor
    f = env["chance_mais"]
    G = jogos(*sys.argv[1:3])
    print(len(G), "jogos")
    print("minuto | gols que faltam: saiu / conta | mais 1, mais 2, mais 3: disse->saiu")
    F = collections.defaultdict(list)
    for t in range(10, 81, 5):
        fal = [sum(m > t for m in g) for _, g in G]
        mu = fmean(-math.log(1 - f(1, t, p, ajuste=False)) for p, _ in G)
        l = []
        for n in (1, 2, 3):
            ps = [f(n, t, p) for p, _ in G]
            l.append(f"{fmean(ps):.0%}->{fmean(x >= n for x in fal):.0%}")
            for p, x in zip(ps, fal):
                F["10 a 20" if t < 20 else "20 a 60" if t <= 60 else "65 a 80", min(9, int(p * 10))].append((p, x >= n))
        print(f"   {t} | {fmean(fal):.2f} / {mu:.2f} ({fmean(fal) / mu:.2f}) | " + ", ".join(l))
    for faixa in ("10 a 20", "20 a 60", "65 a 80"):
        print(f"{faixa}': " + " | ".join(f"{fmean(x[0] for x in v):.0%}->{fmean(x[1] for x in v):.0%}" for (a, _), v in sorted(F.items()) if a == faixa and len(v) > 60))


if __name__ == "__main__":
    main()
