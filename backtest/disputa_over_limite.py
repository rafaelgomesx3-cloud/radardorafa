"""Disputa de título, vaga ou rebaixamento muda os gols? (pedido do usuário, 28/12/2026). Tabela montada na data de cada jogo, últimos 30% da temporada, 5 temporadas de 12 ligas.
Esperado = regressão com a chance de Over 2.5 antes do jogo. Sem o minuto dos gols nas temporadas antigas: 1º tempo e 2º tempo inteiros. Uso: python backtest/disputa_over_limite.py <football-data>"""
import csv
import io
import math
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import fmean

sys.stdout.reconfigure(encoding="utf-8")
CAI = {"E0": 3, "E1": 3, "SP1": 3, "I1": 3, "D1": 3, "D2": 3, "F1": 3, "N1": 3, "B1": 3, "P1": 3, "T1": 3, "SC0": 2}
R = []
for f in Path(sys.argv[1]).glob("*.csv"):
    m = re.fullmatch(r"(\d{4})_([A-Z]+\d?)", f.stem)
    if not m or m[1] not in ("2122", "2223", "2324", "2425", "2526") or m[2] not in CAI:
        continue
    J = []
    for r in csv.DictReader(io.StringIO(f.read_bytes().decode("utf-8-sig", "replace"))):
        try:
            d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
            a, b = next((1 / float(r[x]), 1 / float(r[y])) for x, y in (("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("B365>2.5", "B365<2.5")) if r.get(x) and r.get(y))
            h, w = next((float(r[x]), float(r[y])) for x, y in (("PSH", "PSA"), ("AvgH", "AvgA"), ("B365H", "B365A")) if r.get(x) and r.get(y))
            J.append((d, r["HomeTeam"], r["AwayTeam"], *(int(r[k]) for k in ("HTHG", "HTAG", "FTHG", "FTAG")), a / (a + b), h, w))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError, TypeError):
            pass
    J.sort(key=lambda j: j[0])
    pts, n = defaultdict(int), defaultdict(int)
    times = {x for j in J for x in j[1:3]}
    total = 2 * len(J) / max(1, len(times))
    for dia in sorted({j[0] for j in J}):
        hoje = [j for j in J if j[0] == dia]
        T = sorted(times, key=lambda t: -pts[t])
        P = [pts[t] for t in T]
        for _, c, v, hc, hv, fc, fv, o, h, w in hoje:
            if n[c] < .7 * total:
                continue

            def luta(t):
                falta, k = 3 * (total - n[t]), len(P)
                corta = P[k - CAI[m[2]] - 1], P[k - CAI[m[2]]]            # último fora da zona e primeiro dentro
                if (pts[t] <= corta[1] and corta[0] - pts[t] <= min(6, falta)) or (pts[t] >= corta[0] and pts[t] - corta[1] <= 3):
                    return "queda"
                if P[0] - pts[t] <= min(5, falta) or abs(pts[t] - P[3]) <= 3 or abs(pts[t] - P[4]) <= 3:
                    return "topo"
            R.append(dict(o=o, g1=hc + hv, g2=fc + fv - hc - hv, dif=hc - hv, lc=luta(c), lv=luta(v), fav=1 if h <= 2 else -1 if w <= 2 else 0, d=len(R) % 2))
        for _, c, v, _, _, fc, fv, *_ in hoje:
            pts[c] += 3 if fc > fv else fc == fv
            pts[v] += 3 if fv > fc else fc == fv
            n[c] += 1
            n[v] += 1
print(len(R), "jogos dos últimos 30% da temporada")
lg = lambda p: math.log(p / (1 - p))
for nome, k in (("GOLS DO 1º TEMPO", "g1"), ("GOLS DO 2º TEMPO", "g2")):
    X = [lg(r["o"]) for r in R]
    mx, my = fmean(X), fmean(r[k] for r in R)
    b = sum((x - mx) * (r[k] - my) for x, r in zip(X, R)) / sum((x - mx) ** 2 for x in X)
    for x, r in zip(X, R):
        r["r"] = r[k] - (my + b * (x - mx))
    print(nome, f"(média {my:.2f})")
    atras = lambda r: r["lc"] if r["dif"] < 0 else r["lv"] if r["dif"] > 0 else None
    C = [("ninguém disputa nada", lambda r: not r["lc"] and not r["lv"]), ("um dos dois disputa", lambda r: bool(r["lc"]) != bool(r["lv"])), ("os dois disputam", lambda r: r["lc"] and r["lv"]), ("alguém contra a queda", lambda r: "queda" in (r["lc"], r["lv"])), ("os dois contra a queda", lambda r: r["lc"] == r["lv"] == "queda"), ("alguém no topo", lambda r: "topo" in (r["lc"], r["lv"]))]
    if k == "g2":
        C += [("perdendo no intervalo: contra a queda", lambda r: atras(r) == "queda"), ("perdendo no intervalo: topo", lambda r: atras(r) == "topo"), ("perdendo no intervalo: sem disputa", lambda r: r["dif"] and not atras(r)),
              ("empate no intervalo, alguém disputa", lambda r: not r["dif"] and (r["lc"] or r["lv"])), ("empate no intervalo, sem disputa", lambda r: not r["dif"] and not (r["lc"] or r["lv"])), ("favorito perdendo no intervalo", lambda r: r["fav"] * r["dif"] < 0),
              ("favorito perdendo e disputando", lambda r: r["fav"] * r["dif"] < 0 and atras(r))]
    for rot, f in C:
        v = [r["r"] for r in R if f(r)]
        if len(v) < 60:
            print(f"   {rot:42} {len(v)} jogos")
            continue
        e = fmean(v)
        print(f"   {rot:42} {len(v):5} jogos | {e / my:+.1%} de gols (±{1.96 * (fmean((x - e) ** 2 for x in v) / len(v)) ** .5 / my:.1%}) | metades " + " ".join(f"{fmean(r['r'] for r in R if f(r) and r['d'] == z) / my:+.1%}" for z in (0, 1)))
