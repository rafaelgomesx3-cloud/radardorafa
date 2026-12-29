"""Pré-jogo do basquete: Unibet e bet365 contra a Pinnacle sem margem, na mesma linha principal, margem de 0 a 5%. Uso: python backtest/margem_basquete_pre.py <leve.json>..."""
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coletor  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
L = [j for x in sys.argv[1:] for j in json.load(open(x)).values()]
print(len(L), "jogos; exemplo:", dict(list(L[0]["pre"].items())[:4]))
for casa in ("unibet", "bet365"):
    for nome, ms in (("Total", "p"), ("Handicap", "s"), ("Pontos de um time", ("pc", "pf"))):
        X, n, mesma = [], 0, 0
        for i, j in enumerate(L):
            fc, ff = j["fim"]
            for m in ms:
                a, b = j["pre"].get(f"{casa}|{m}"), j["pre"].get(f"pinnacle|{m}")
                if not a or not b:
                    continue
                n += 1
                if a[0] != b[0] or min(*a[1:3], *b[1:3]) <= 1:
                    continue
                mesma += 1
                p = coletor._shin({"a": b[1], "b": b[2]})
                r = {"p": fc + ff - a[0], "s": fc - ff + a[0], "pc": fc - a[0], "pf": ff - a[0]}[m]
                X += [(i, p["a"] * a[1] - 1, a[1], r), (i, p["b"] * a[2] - 1, a[2], -r)]
        print(f"\n{nome} | {casa}: {n} comparações, mesma linha em {mesma}" + (f" | odd da casa {fmean(x[2] for x in X):.2f}" if X else ""))
        for v in (0, .01, .02, .03, .05):
            g = [0 if r == 0 else o - 1 if r > 0 else -1 for _, ev, o, r in X if v <= ev <= .15 and 1.5 <= o <= 3.5]
            print(f"   {v:.0%}: {len(g)} ap" + (f" {sum(x > 0 for x in g)}V {sum(x < 0 for x in g)}D {sum(g):+.1f} un ROI {fmean(g):+.0%}±{1.96 * pstdev(g) / len(g) ** .5:.0%}" if g else ""))
