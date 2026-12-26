"""O jogo já teve Over 1.5 recomendado e depois chega aos 70-80 min: o over limite (mais 1 gol) piora por causa disso?
Uso: python backtest/limite_depois_over15.py <pasta futebol/jogos>"""
import collections
import glob
import json
import math
import sys
from pathlib import Path

import numpy as np

R = []
for f in glob.glob(sys.argv[1] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        c, z = x['c'], x['f']
        if len(c['min_gols']) == c['gols'] and len(z['min_gols']) == z['gols']:
            R.append((Path(f).stem[:-5], sorted(c['min_gols']), sorted(z['min_gols'])))
liga = collections.defaultdict(list)
for lg, a, b in R:
    liga[lg].append(sum(m > 70 for m in a + b))
media = {k: (sum(v) + 30 * 0.85) / (len(v) + 30) for k, v in liga.items()}
print(len(R), 'jogos')


def mostra(n, js, T):
    y = np.array([sum(m > T for m in a + b) for _, a, b in js])
    p = np.mean(y >= 1)
    e = np.mean([1 - math.exp(-media[lg] * (97 - T) / 27) for lg, _, _ in js])
    print(f"  {n:52}{len(js):5} jogos | sai mais 1 gol: {p:.0%} ±{math.sqrt(p * (1 - p) / len(js)):.0%} (média da liga {e:.0%}) | odd justa {1 / p:.2f}")


for T in (70, 75, 80):
    g = lambda a, b, t: sum(m <= t for m in a + b)
    perto = [r for r in R if abs(sum(m <= T for m in r[1]) - sum(m <= T for m in r[2])) <= 2]
    print(f"\nAOS {T}', até 2 de diferença")
    mostra('todos', perto, T)
    mostra('0 gol (Over 1.5 ainda aberto)', [r for r in perto if g(r[1], r[2], T) == 0], T)
    mostra('1 gol (o over limite é o próprio Over 1.5)', [r for r in perto if g(r[1], r[2], T) == 1], T)
    dois = [r for r in perto if g(r[1], r[2], T) >= 2]
    mostra('2+ gols (Over 1.5 já ganho)', dois, T)
    ap = [r for r in dois if g(r[1], r[2], 45) <= 1]
    mostra('  0 ou 1 gol no intervalo e 2+ agora', ap, T)
    mostra('  já tinha 2+ no intervalo (sem Over 1.5 ao vivo)', [r for r in dois if g(r[1], r[2], 45) >= 2], T)
    mostra('  0 ou 1 no intervalo, exatamente 2 agora', [r for r in ap if g(r[1], r[2], T) == 2], T)
    mostra('  o 2º gol saiu nos últimos 10 min', [r for r in ap if T - 10 < sorted(r[1] + r[2])[1] <= T], T)
