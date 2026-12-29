"""Canto limite: entrar na 1ª odd até X% abaixo da mínima, em vez de esperar a de valor? Uma aposta por jogo e tempo (pedido do usuário, 29/12/2026).
Uso: python backtest/cantos_entrada_metodo.py <pasta dados>"""
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import canto_limite as cl  # noqa: E402

C = [r for n in (1, 2) for r in json.load(open(Path(sys.argv[1]) / f"cantos_regra_{n}.json"))]
minima = lambda r: max(1.57, 1.05 / r[5])
un = lambda l: sum(r[11] - 1 if r[14] else -1 for r in l)
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        J = defaultdict(list)
        for r in C:
            if r[3] == q and r[1] == casa and r[6] >= cl.ACR_BOM[q]:
                J[r[0]].append(r)
        for f in (0, .02, .04, .06, .08, .12):
            ap = [r for r in (next((r for r in sorted(v, key=lambda r: r[4]) if max(1.57, minima(r) * (1 - f)) <= r[11] <= 3.5), None) for v in J.values()) if r]
            extra = [r for r in ap if r[11] < minima(r)]
            print(f"{casa} {q} folga {f:3.0%}: {len(ap):3} ap, {sum(r[14] for r in ap):3}V, {un(ap):+6.1f} un ({un(ap) / max(1, len(ap)):+.0%}) | abaixo da mínima: {len(extra):3} ap, {sum(r[14] for r in extra):3}V, {un(extra):+6.1f} un")
