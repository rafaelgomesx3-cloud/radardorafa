"""Canto limite: tabela de odd justa e mínima por acréscimo, efeito do campeonato além da conta, e se vale avisar antes de a odd chegar ao mínimo (29/12/2026).
Usa cantos_regra_1/2.json (backtest/cantos_regra.py tabela). Uso: python backtest/cantos_preco_janela.py <pasta dados>"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import canto_limite as cl  # noqa: E402

C = [r for n in (1, 2) for r in json.load(open(Path(sys.argv[1]) / f"cantos_regra_{n}.json"))]
for q, acrs in (("1T", (3, 4, 5)), ("FT", (5, 6, 7))):
    print(f"\n{q}: relógio | " + " | ".join(f"acréscimo {a}: chance, justa, entrar com" for a in acrs))
    for t in (range(39, 44) if q == "1T" else range(84, 89)):
        P = [1 - math.exp(math.log(1 - cl.BASE[q][t]) - cl.EFEITO[q] * (a - cl.ACR_MEDIA[q])) for a in acrs]
        print(f"   {t - 1}' | " + " | ".join(f"{p:.0%} {1 / p:.2f} {max(1.57, 1.05 / p):.2f}" for p in P))
    U = {(r[0], r[4]): r for r in C if r[3] == q}                    # um por jogo e minuto, qualquer casa
    L = defaultdict(lambda: defaultdict(list))
    for r in U.values():
        L[r[2]][r[0]].append((r[14] - r[5], r[6]))
    print("   campeonato: o que saiu menos a nossa conta (já com o acréscimo)")
    for l, g in sorted(L.items(), key=lambda x: -fmean(y for v in x[1].values() for y, _ in v)):
        n = sum(map(len, g.values()))
        m = sum(y for v in g.values() for y, _ in v) / n
        e = 1.96 * sum((sum(y for y, _ in v) - m * len(v)) ** 2 for v in g.values()) ** .5 / n
        print(f"      {l:16} {len(g):3} jogos | {m * 100:+5.1f} pts (±{e * 100:.0f}) | acréscimo previsto {fmean(a for v in g.values() for _, a in v):.1f}")
    for casa in ("unibet", "bet365"):
        J = defaultdict(list)
        for r in C:
            if r[3] == q and r[1] == casa and r[6] >= cl.ACR_BOM[q]:
                J[r[0]].append(r)
        ja = perto = chegou = 0
        lucro, cedo = [], []
        for v in J.values():
            v.sort(key=lambda r: r[4])
            minima = lambda r: max(1.57, 1.05 / r[5])
            i = next((k for k, r in enumerate(v) if r[11] >= minima(r) or r[11] >= minima(r) * .88), None)
            if i is None:
                continue
            if v[i][11] >= minima(v[i]):
                ja += 1
                continue
            perto += 1
            cedo.append(v[i][11] - 1 if v[i][14] else -1)
            k = next((r for r in v[i + 1:] if minima(r) <= r[11] <= 3.5), None)
            if k:
                chegou += 1
                lucro.append(k[11] - 1 if k[14] else -1)
        print(f"   {casa}: {len(J)} jogos de acréscimo longo | já no mínimo: {ja} | perto (12%): {perto}, chegou depois: {chegou}, lucro esperando {sum(lucro):+.1f} un, entrando sem esperar {sum(cedo):+.1f} un ({fmean(cedo or [0]):+.0%})")
