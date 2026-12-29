"""Minuto em que cada time costuma fazer gol (pedido do usuário, 29/12/2026: "pra auxiliar no alerta respeitando os métodos"). O minuto forte se repete?
Faixas de 15 min, comparadas com o normal da liga e com o ataque do próprio time. Só jogos anteriores preveem os seguintes.
Uso: python backtest/minuto_do_gol_time.py <radar-stats/dados/futebol/jogos>"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

sys.stdout.reconfigure(encoding="utf-8")
random.seed(1)
NOMES = ("1-15", "16-30", "31-45+", "46-60", "61-75", "76-90+")
fx = lambda m: min(5, (max(m, 1) - 1) // 15)
G = []
for f in Path(sys.argv[1]).glob("*.json"):
    for x in json.loads(f.read_text(encoding="utf-8")):
        if all(len(x[k]["min_gols"]) == x[k]["gols"] for k in "cf") and not x.get("prorrogacao"):
            G.append((x["inicio"], f.stem[:-5], x))
G.sort(key=lambda g: g[0])
geral = [0] * 6
for _, _, x in G:
    for k in "cf":
        for m in x[k]["min_gols"]:
            geral[fx(m)] += 1
S = [g / sum(geral) for g in geral]
print(len(G), "jogos |", "gols por faixa:", ", ".join(f"{n} {s:.0%}" for n, s in zip(NOMES, S)))


def corr(a, b):
    ma, mb = fmean(a), fmean(b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** .5


# 1) O perfil se repete? jogos ímpares x pares do mesmo time: gols na faixa menos o esperado pelo total de gols dele
for rot, lados in (("gols FEITOS", "p"), ("gols SOFRIDOS", "c"), ("feitos + sofridos", "pc")):
    T = defaultdict(list)
    for _, _, x in G:
        for k, o in (("c", "f"), ("f", "c")):
            T[x[k]["id"]].append([fx(m) for z in (([k] if "p" in lados else []) + ([o] if "c" in lados else [])) for m in x[z]["min_gols"]])
    T = {t: v for t, v in T.items() if len(v) >= 12}
    d = [[[sum(g.count(b) for g in v[i::2]) - S[b] * sum(map(len, v[i::2])) for v in T.values()] for b in range(6)] for i in (0, 1)]
    print(f"\n{rot}: {len(T)} times com 12+ jogos. Correlação entre metade e metade dos jogos (1 = repete sempre, 0 = sorte)")
    print("   " + " | ".join(f"{NOMES[b]} {corr(d[0][b], d[1][b]):+.2f}" for b in range(6)) + f"   (acaso: até ±{1.96 / len(T) ** .5:.2f})")

# 2) Do jeito que o usuário usaria: a faixa mais forte do time nos jogos anteriores (8+), ele marca mais nela no jogo seguinte?
H, R = defaultdict(list), []
W = {"1T: 15-33 até o intervalo": (24, 45), "2T: 70-80 até o fim": (75, 999)}
Q = {w: [] for w in W}
liga = defaultdict(lambda: [0, 0])
for n, (_, lg, x) in enumerate(G):
    ids = x["c"]["id"], x["f"]["id"]
    for k, i in zip("cf", ids):
        v = H[i]
        if len(v) >= 8:
            tot = sum(len(a) for a, _ in v)
            exc = [sum(fx(m) == b for a, _ in v for m in a) - S[b] * tot for b in range(6)]
            for meio, faixa in (("1T", range(3)), ("2T", range(3, 6))):
                b = max(faixa, key=lambda b: exc[b])
                ata = (tot + 1.35 * 6) / (len(v) + 6)
                R.append((meio, exc[b], sum(fx(m) == b for m in x[k]["min_gols"]), ata * S[b], n % 2))
    if min(len(H[i]) for i in ids) >= 6:
        for w, (T0, fim) in W.items():
            pl = [sum(m <= T0 for m in x[k]["min_gols"]) for k in "cf"]
            if abs(pl[0] - pl[1]) > 2:
                continue
            y = any(T0 < m <= fim for k in "cf" for m in x[k]["min_gols"])
            f = sum((sum(T0 < m <= fim for a, s in H[i] for m in a + s)) / (len(H[i]) + 8) for i in ids)
            base = sum(sum(len(a) + len(s) for a, s in H[i]) / (len(H[i]) + 8) for i in ids)
            Q[w].append((f, base, y, n % 2))
    for k, o, i in zip("cf", "fc", ids):
        H[i].append((x[k]["min_gols"], x[o]["min_gols"]))
print("\nA faixa mais forte do time (jogos anteriores) no JOGO SEGUINTE: gols dele nela por jogo x esperado pelo ataque dele")
for meio in ("1T", "2T"):
    v = [r for r in R if r[0] == meio]
    corte = sorted(r[1] for r in v)[int(len(v) * .8)]
    for rot, z in (("todos", v), ("20% com a faixa mais marcada", [r for r in v if r[1] >= corte]), ("   metade 1", [r for r in v if r[1] >= corte and r[4] == 0]), ("   metade 2", [r for r in v if r[1] >= corte and r[4] == 1])):
        d = [r[2] - r[3] for r in z]
        m = fmean(d)
        e = 1.96 * (fmean((a - m) ** 2 for a in d) / len(d)) ** .5
        print(f"   {meio} {rot:30} {len(z):5} casos | saiu {fmean(r[2] for r in z):.3f} | esperado {fmean(r[3] for r in z):.3f} | diferença {m:+.3f} (±{e:.3f}) = {m / fmean(r[3] for r in z):+.0%}")

# 3) No over limite: os dois times que mais têm gol DEPOIS daquele minuto (feitos + sofridos), descontado quanto gol os jogos deles têm no total
print("\nOver limite: saiu mais um gol? Jogos separados pelo costume dos 2 times NA FAIXA, descontado o total de gols deles")
for w, v in Q.items():
    mx, my = fmean(b for _, b, *_ in v), fmean(f for f, *_ in v)
    k = sum((b - mx) * (f - my) for f, b, *_ in v) / sum((b - mx) ** 2 for _, b, *_ in v)
    v = sorted((f - my - k * (b - mx), y, d) for f, b, y, d in v)
    m = len(v) // 5
    e = lambda z: 1.96 * (.25 / len(z)) ** .5
    print(f"   {w}: {len(v)} jogos, média {fmean(y for _, y, _ in v):.1%} | " + " | ".join(f"{r} {fmean(y for _, y, _ in z):.1%}" for r, z in zip(("menos", "2", "3", "4", "MAIS"), (v[i * m:(i + 1) * m] for i in range(5)))) + f"  (±{e(v[:m]):.1%})")
    z = v[-m:]
    print("      grupo MAIS por metade: " + " e ".join(f"{fmean(y for _, y, d in z if d == h):.1%}" for h in (0, 1)))
