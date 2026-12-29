"""Filtro do aviso de canto limite: quantos avisos saem e quantas odds que chegam se perdem, por folga até a mínima (pedido do usuário, 29/12/2026: "coloque um filtro também").
Uso: python backtest/cantos_filtro_aviso.py <pasta dados>"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import canto_limite as cl  # noqa: E402

C = [r for n in (1, 2) for r in json.load(open(Path(sys.argv[1]) / f"cantos_regra_{n}.json"))]
minima = lambda r: max(1.57, 1.05 / r[5])
for casa in ("unibet", "bet365"):
    n = len({r[0] for r in C if r[1] == casa})
    for q in ("1T", "FT"):
        J = defaultdict(list)
        for r in C:
            if r[3] == q and r[1] == casa and r[6] >= cl.ACR_BOM[q]:
                J[r[0]].append(r)
        ap = [next((r for r in sorted(v, key=lambda r: r[4]) if minima(r) <= r[11] <= 3.5), None) for v in J.values()]
        ap = [r for r in ap if r]
        print(f"\n{casa} {q}: {n} jogos | apostas {len(ap)} ({len(ap) / n * 40:.1f} em 40 jogos), {sum(r[14] for r in ap)}V, {sum(r[11] - 1 if r[14] else -1 for r in ap):+.1f} un")
        for ult in (0, 1):
            for f in (.12, .08, .06, .04, .03, .02):
                av = ok = 0
                for v in J.values():
                    v.sort(key=lambda r: r[4])
                    for k, r in enumerate(v):
                        if r[11] >= minima(r):
                            break
                        if r[11] >= minima(r) * (1 - f) and not (ult and r[4] == (43 if q == "1T" else 88)):
                            av += 1
                            ok += any(minima(x) <= x[11] <= 3.5 for x in v[k + 1:])
                            break
                print(f"   folga {f:.0%}{', sem o último minuto' if ult else ''}: {av} avisos ({av / n * 40:.1f} em 40 jogos), a odd chegou em {ok} ({ok / max(av, 1):.0%})")
