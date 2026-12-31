"""(com o relógio do jogo parado ou andando) Nos registros de verdade: a odd em que a conta viu valor ainda existia? Para cada valor visto ("conta", seguiu), procura o preço que a casa tinha de fato (hora da própria casa)
no instante em que o robô viu e 16 s e 30 s depois. Uso: python backtest/odd_existia.py <registros .jsonl>..."""
import collections
import json
import sys
from datetime import datetime
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import odd_propria as op

sys.stdout.reconfigure(encoding="utf-8")
N, ts = NormalDist(), lambda s: datetime.fromisoformat(s[:19] + "+00:00").timestamp()
P = collections.defaultdict(list)
J, O, C = {}, collections.defaultdict(list), []
for f in sys.argv[1:]:
    for l in open(f, encoding="utf-8"):
        x = json.loads(l)
        if x["tipo"] == "jogo":
            J[x["id"]] = x
        elif x["tipo"] == "odd":
            O[x["jogo"], x["casa"], x["merc"]].append((ts(x["h"]), x["linha"], *x["odds"]))
        elif x["tipo"] == "placar":
            P[x["id"]].append((ts(x["t"]), x["min"], *x["placar"]))
        elif x["tipo"] == "conta" and x["fez"] == "seguiu":
            C.append(x)
for v in O.values():
    v.sort()
for v in P.values():
    v.sort()


def na_linha(d, tot, l, primeiro, q, el):
    if d[1] == l:
        return d[2 if primeiro else 3]
    m, sd = 1 / d[2] + 1 / d[3], op.margem("total" if tot else "hcp", q, el)
    h = N.inv_cdf(1 / d[2] / m) * sd + (d[1] if tot else -d[1])
    p = N.cdf((h - l if tot else h + l) / sd)
    return 1 / (max(.01, p if primeiro else 1 - p) * m)


def parado(i, t):
    """Há quantos segundos o relógio está no mesmo ponto, pelas leituras do robô."""
    v = [p for p in P[i] if p[0] <= t + 1]
    k = len(v) - 1
    while k > 0 and v[k - 1][1:] == v[-1][1:]:
        k -= 1
    return t - v[k][0] if v else None


R, falta, visto = collections.defaultdict(list), collections.Counter(), set()
for x in C:
    j = J.get(x["id"])
    if not j or x["ev"] > .15 or not 1.5 <= x["odd"] <= 3.5:
        continue
    el, tot = x["id"].startswith("el"), x["merc"] == "totals"
    mi = (.05 if x["min"] >= 33.98 else .03) if el else .04 if not tot else .05 if x["min"] >= 35.98 else .08
    if x["ev"] < mi:
        continue
    k = x["id"], x["casa"], x["merc"], x["selecao"].rsplit(" ", 1)[0]
    if any(z[0] == k and abs(z[1] - ts(x["t"])) < 120 for z in visto):       # o mesmo valor visto de novo em 2 min conta uma vez
        continue
    visto.add((k, ts(x["t"])))
    cand = [v for (g, c, m), v in O.items() if m == x["merc"] and c == x["casa"].lower().replace(" ", "_") and all(n.split()[-1] in g for n in (j["casa"], j["fora"]))]
    if not cand:
        falta[x["casa"]] += 1
        continue
    lado, l = x["selecao"].rsplit(" ", 1)
    l, pri = float(l), lado == ("Over" if tot else j["casa"])
    lin, q, minima, r = l if tot or pri else -l, x["min"] / (10 if el else 12), x["odd"] * (1 + mi) / (1 + x["ev"]), []
    for d in (0, 16, 30):
        T = ts(x["t"]) + d
        a = [z for z in cand[0] if z[0] <= T]
        r.append(bool(a) and T - a[-1][0] < 60 and na_linha(a[-1], tot, lin, pri, q, el) >= minima - .005 if a and T - a[-1][0] < 60 else None)
    s = parado(x["id"], ts(x["t"]))
    if s is not None:
        R["EuroLeague" if el else "NBA", "total" if tot else "handicap", "parado 30 s ou mais" if s >= 30 else "parado 12 a 30 s" if s >= 12 else "andando"].append((r, x["idade"]))
print("sem preço gravado:", dict(falta))
for k, v in sorted(R.items()):
    t = [[a[i] for a, _ in v if a[i] is not None] for i in range(3)]
    print(k, len(v), "vezes | ainda pagava a mínima: na hora em que o robô viu, 16 s e 30 s depois:", " / ".join(f"{sum(z)}/{len(z)} ({sum(z) / len(z):.0%})" if z else "-" for z in t))
