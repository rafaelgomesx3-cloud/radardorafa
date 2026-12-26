"""Onde cortar super favorito e favorito: reação de quem perde (ou empata) no intervalo, por odd de antes. Uso: python backtest/faixas_favorito.py <pasta football-data>"""
import csv
import glob
import io
import math
import sys
from pathlib import Path

import numpy as np

R = []
for f in glob.glob(sys.argv[1] + '/*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            o = next([float(r[k]) for k in ks] for ks in (('PSH', 'PSD', 'PSA'), ('AvgH', 'AvgD', 'AvgA'), ('B365H', 'B365D', 'B365A')) if all(r.get(k) for k in ks))
            h, a, x, y = (int(r[k]) for k in ('HTHG', 'HTAG', 'FTHG', 'FTAG'))
            s = sum(1 / v for v in o)
        except (StopIteration, KeyError, ValueError, ZeroDivisionError):
            continue
        try:
            u, v = next((1 / float(r[p]), 1 / float(r[q])) for p, q in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('B365>2.5', 'B365<2.5')) if r.get(p) and r.get(q))
            o25 = u / (u + v)
        except (StopIteration, ValueError, ZeroDivisionError):
            continue
        if not .2 < o25 < .92:
            continue
        for od, g, c, m, n in ((o[0], h, a, x, y), (o[2], a, h, y, x)):
            R.append((od, g - c, m - g, n - c, m > n, m == n, o25))
R = np.array(R, float)
o, d, gm, gs, v, e, p = R.T
base = np.exp(-3.6988 + 1.0352 * math.log(52) + .3746 * np.log(p / (1 - p)))
print(len(R) // 2, 'jogos')
FX = ((1, 1.25), (1.25, 1.4), (1.4, 1.5), (1.5, 1.6), (1.6, 1.8), (1.8, 2.0), (2.0, 2.3), (2.3, 3), (3, 5), (5, 99))
for nome, q0 in (('PERDENDO por 1 ou 2 no intervalo', (d <= -1) & (d >= -2)), ('EMPATANDO no intervalo', d == 0)):
    ref = (gm + gs)[q0].sum() / base[q0].sum()
    print('\n' + nome)
    for a, b in FX:
        q = q0 & (o > a) & (o <= b)
        n = q.sum()
        t = (gm + gs)[q]
        print(f"  {a:.2f} a {b:.2f}: {n:5} jogos | vira/vence {v[q].mean():.0%}, empata {e[q].mean():.0%} | ele marca {gm[q].mean():.2f}, sofre {gs[q].mean():.2f} | gols contra o que a odd de Over já previa {t.sum() / base[q].sum() / ref - 1:+.0%} ±{t.std() * math.sqrt(n) / base[q].sum() / ref:.0%}")
