"""Aviso de janela de over limite: filtrar pela distância entre a odd da casa e a odd mínima (pedido do usuário, 28/12/2026: "tem que ter um filtro, muita exposição de capital, mas não perder oportunidades").
Para cada folga: quantos avisos, quantas vezes a odd chegou à mínima depois, e quantas dessas chegadas o filtro perderia. Uso: python backtest/janela_filtro.py <pasta dados>"""
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1])
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8")) if abs(x[2] - x[3]) <= 2]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
TOTAL = len({x[0] for x in X})
MIN = {}


def minima(t1, T, o25, atras):
    k = (t1, T, round(o25, 2), atras)
    if k not in MIN:
        p = aovivo.favorito_atras_preco({}, aovivo.chance_1t(T, k[2]) if t1 else aovivo.chance_mais(1, T, k[2]), atras, True, False)
        MIN[k] = max(1.5, aovivo.odd_de_entrada(p))
    return MIN[k]


for nome, q, a, b, z in (("1º TEMPO", "g1", 15, 33, 9), ("2º TEMPO", "g", 70, 80, 8)):
    for casa in ("unibet", "bet365", "pinnacle"):
        J = {}
        for x in X:
            v = x[7].get(f"{casa}|{q}|0")
            if v and a <= x[1] <= b and (x[5] >= 4 or (x[6] or 0) < 0):
                m = minima(q == "g1", x[1], x[4], (x[6] or 0) < 0 or None)
                J.setdefault(x[0], []).append((x[1], v[0] / m - 1, v[0], x[z] > 0))
        chegou = {i for i, l in J.items() if any(f >= 0 for _, f, *_ in l)}
        print(f"\n{nome} {casa}: {len(J)} jogos com pressão ou favorito perdendo ({len(J) / TOTAL:.0%}); a odd chegou à mínima em {len(chegou)}")
        for folga in (1, .15, .12, .10, .08, .06, .04, .02, 0):
            av = {i: next((l_ for l_ in l if l_[1] >= -folga), None) for i, l in J.items()}
            av = {i: y for i, y in av.items() if y}
            g = [y[2] - 1 if y[3] else -1 for y in av.values() if y[2] >= 1.5]
            print(f"   odd até {folga:4.0%} abaixo da mínima: {len(av):4} avisos ({len(av) / TOTAL:.0%} dos jogos) | perderia {len(chegou - set(av))} | entrando já no aviso: {len(g)} ap, {sum(g):+.1f} un ({sum(g) / max(1, len(g)):+.1%})")
