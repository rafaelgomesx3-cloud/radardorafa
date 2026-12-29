"""Antecipar a placa: com acréscimo longo PREVISTO, quanto a linha do canto limite está desajustada em cada minuto, quando ela fecha em relação à placa, e
quanto disso o atraso da fonte come? (usuário, 29/12/2026). Uso: python backtest/placa_e_atraso.py <pasta dados> <saidas de ticks_cantos.py>..."""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean, median, pstdev

sys.stdout.reconfigure(encoding="utf-8")
D, DS = Path(sys.argv[1]), (0, 15, 30, 60, 90, 120)
R = [r for a in sys.argv[2:] for r in json.load(open(a))]
CORTE = {"1T": 3, "FT": 5}
P = {i: x for n in (0, 1) for i, x in json.load(open(D / f"paradas_{n}.json", encoding="utf-8")).items()}
placa = {}
for i, x in P.items():
    for m, seg, per, t in x:
        k = re.search(r"announced (\d+) minute", t or "")
        if k and m:
            q = "1T" if m.startswith("45") else "FT" if m.startswith("90") else None
            if q:
                placa.setdefault((i, q), (int(k[1]), seg))
print("placas lidas:", len(placa))
for q in ("1T", "FT"):
    v = [(s - (2700 if q == "1T" else 5400)) for (i, k), (a, s) in placa.items() if k == q and s]
    print(f"  {q}: a placa aparece na narração {median(v):+.0f} s depois dos {45 if q == '1T' else 90}:00 (metade entre {sorted(v)[len(v) // 4]:+.0f} e {sorted(v)[3 * len(v) // 4]:+.0f})")
    pr = {}
    for r in R:
        if r[2] == q and (r[0], q) in placa:
            pr[r[0]] = max(pr.get(r[0], (0, 0)), (r[3], r[5]))
    L = [placa[i, q][0] for i, (_, a) in pr.items() if a >= CORTE[q]]
    C = [placa[i, q][0] for i, (_, a) in pr.items() if a < CORTE[q]]
    print(f"     previsto {CORTE[q]}+: {len(L)} jogos, placa média {fmean(L):.1f}, veio {CORTE[q]}+ em {sum(a >= CORTE[q] for a in L) / len(L):.0%} | previsto menos: {len(C)}, média {fmean(C):.1f}, veio {CORTE[q]}+ em {sum(a >= CORTE[q] for a in C) / len(C):.0%}")
print("\nLINHA DESAJUSTADA: 1/odd da casa (com a margem dela) x o que saiu, por minuto")
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        for nome, f in (("longo", lambda r: r[5] >= CORTE[q]), ("curto", lambda r: r[5] < CORTE[q])):
            t = []
            for m in sorted({r[3] for r in R if r[2] == q}):
                g = [r for r in R if r[1] == casa and r[2] == q and r[3] == m and f(r) and r[7][0]]
                if len(g) >= 15:
                    e = 1.96 * pstdev([r[6] - 1 / r[7][0] for r in g]) / len(g) ** .5
                    t.append(f"{m}': {len(g)} j, casa {fmean(1 / r[7][0] for r in g):.0%} saiu {fmean(r[6] for r in g):.0%} ({100 * fmean(r[6] - 1 / r[7][0] for r in g):+.0f}±{100 * e:.0f})")
            print(f"{casa} {q} acréscimo {nome}: " + " | ".join(t))
print("\nO ATRASO COME A FOLGA? Só acréscimo longo: retorno médio por entrada na odd de AGORA, quando ela ainda existe, 1,57+ na odd vista; e quanto dura")
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        t = []
        for z, d in enumerate(DS):
            J = defaultdict(list)
            for r in sorted((r for r in R if r[1] == casa and r[2] == q and r[5] >= CORTE[q]), key=lambda r: r[3]):
                if max(1.57, 1.05 / r[4]) <= r[7][z] <= 3.5 and not r[8][z]:
                    J[r[0]].append(r)
            t.append(f"{d} s {len(J)}")
        print(f"{casa} {q}: jogos em que o alerta sai, por atraso: " + ", ".join(t))
