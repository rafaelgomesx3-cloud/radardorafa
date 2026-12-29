"""Uns 6 alertas de mais um gol por dia com boa chance de acerto (pedido do usuário, 28/12/2026: "busque essa equação"). Regras simples (faixa, chutes, favorito, chance, folga até a odd
mínima, odd), escolhidas numa metade dos jogos e conferidas na OUTRA, nos dois sentidos. Volume pedido: 12 a 30% dos jogos. Uso: python backtest/seis_por_dia.py <pasta dados> <casa>"""
import functools
import itertools
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D, CASA = Path(sys.argv[1]), sys.argv[2]
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8")) if abs(x[2] - x[3]) <= 2]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
N = [sum(v == z for v in lado.values()) for z in (0, 1)]
C = []   # (jogo, minuto, faixa, chance, valor nossa+casa, chutes, situação do favorito, odd, saiu)
for x in X:
    for q, z, faixas in (("g1", 9, ((15, 33, "1T"),)), ("g", 8, ((20, 43, "FT cedo"), (48, 69, "48-69"), (70, 80, "70-80")))):
        v = x[7].get(f"{CASA}|{q}|0")
        fx = next((n for a, b, n in faixas if a <= x[1] <= b), None)
        if not v or not fx or not 1.4 <= v[0] <= 3.5:
            continue
        p = aovivo.chance_1t(x[1], x[4]) if q == "g1" else aovivo.chance_mais(1, x[1], x[4])
        p = 1 - (1 - p) ** 1.1 if (x[6] or 0) < 0 else p
        if op.mista(p, v[0], v[1]) * v[0] - 1 < -.12:
            continue                    # nenhuma regra aceita
        C.append((x[0], x[1], fx, p, op.mista(p, v[0], v[1]) * v[0] - 1, x[5], -1 if (x[6] or 0) < 0 else 0 if x[6] == 0 else 1 if x[6] else None, v[0], x[z] > 0))
FX = {"1T": ("1T",), "48-69": ("48-69",), "70-80": ("70-80",), "1T e 48-69": ("1T", "48-69"), "1T e 70-80": ("1T", "70-80"), "48-80": ("48-69", "70-80"), "as três": ("1T", "48-69", "70-80")}
FAV = {"todos": lambda f: True, "fav. não ganha": lambda f: f in (-1, 0), "fav. perdendo": lambda f: f == -1}


@functools.lru_cache(None)
def parte(fx, ch, fav):
    return [c for c in C if c[2] in FX[fx] and c[5] >= ch and FAV[fav](c[6])]


@functools.lru_cache(None)
def todas(r):
    fx, ch, fav, ev, o = r
    feito, g = set(), []
    for c in parte(fx, ch, fav):
        if c[4] >= ev and o[0] <= c[7] <= o[1] and (c[0], c[2][0]) not in feito:
            feito.add((c[0], c[2][0]))
            g.append(c)
    return g


def roda(r, metade=None):
    return [c for c in todas(r) if metade is None or lado[c[0]] == metade]


def txt(g, n):
    if len(g) < 10:
        return f"{len(g)} alertas"
    l = [c[7] - 1 if c[8] else -1 for c in g]
    return f"{len(g):3} alertas ({len(g) / n:.0%} dos jogos) | acerto {fmean(c[8] for c in g):.0%} | odd {fmean(c[7] for c in g):.2f} | {sum(l):+.1f} un ({fmean(l):+.1%} ±{1.96 * pstdev(l) / len(l) ** .5:.0%})"


R = list(itertools.product(FX, (0, 3, 4, 5, 6), FAV, (-.12, -.08, -.06, -.04, -.02), ((1.4, 1.6), (1.5, 1.8), (1.5, 2.2), (1.4, 3.5))))
print(f"===== {CASA}: {sum(N)} jogos, {len(R)} regras testadas")
for alvo, nota in (("LUCRO", lambda g: fmean(c[7] - 1 if c[8] else -1 for c in g)), ("ACERTO", lambda g: fmean(c[8] for c in g))):
    for z in (0, 1):
        V = [(nota(g), r) for r in R for g in [roda(r, z)] if .12 <= len(g) / N[z] <= .30]
        V.sort(key=lambda x: -x[0])
        print(f"melhores por {alvo} na metade {z + 1}:")
        for _, r in V[:3]:
            print(f"   {r[0]}, {r[1]}+ chutes, {r[2]}, valor {r[3]:+.0%}+, odd {r[4][0]}-{r[4][1]}\n      escolhida: {txt(roda(r, z), N[z])}\n      CONFERIDA: {txt(roda(r, 1 - z), N[1 - z])}")
        print(f"   média das 30 melhores: na metade da escolha {fmean(x[0] for x in V[:30]):+.1%}, na outra {fmean(nota(g) for _, r in V[:30] for g in [roda(r, 1 - z)] if len(g) > 9):+.1%}")
print("regras simples, sem escolher pelos dados:")
for r in (("as três", 4, "todos", -.12, (1.5, 2.2)), ("as três", 0, "fav. perdendo", -.12, (1.4, 3.5)), ("48-69", 0, "fav. perdendo", -.12, (1.4, 3.5)), ("1T", 6, "todos", -.12, (1.5, 2.2)), ("1T e 48-69", 4, "fav. não ganha", -.12, (1.5, 2.2)), ("1T e 48-69", 4, "fav. não ganha", -.06, (1.5, 2.2)), ("1T e 48-69", 4, "todos", -.04, (1.5, 2.2)), ("1T e 48-69", 4, "todos", -.06, (1.5, 2.2)), ("1T e 48-69", 4, "todos", -.08, (1.5, 2.2)),
          ("48-69", 3, "todos", -.04, (1.4, 3.5)), ("48-69", 4, "todos", -.06, (1.5, 2.2)), ("48-69", 4, "todos", -.08, (1.4, 2.2)), ("1T", 6, "todos", -.12, (1.4, 3.5))):
    print("  ", r, "\n      ", txt(roda(r), sum(N)))
