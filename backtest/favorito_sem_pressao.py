"""Jogo por jogo: favorito (até 2.00) perdendo por 1 ou 2, Over de mais um gol na primeira vez em que a situação aparece, sem olhar a pressão.
Uso: python backtest/favorito_sem_pressao.py <pasta football-data> <pasta futebol/jogos> [saida.csv]"""
import collections
import csv
import glob
import io
import json
import math
import sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

LG = {'eng.1': 'E0', 'eng.2': 'E1', 'sco.1': 'SC0', 'ger.1': 'D1', 'ger.2': 'D2', 'ita.1': 'I1', 'esp.1': 'SP1', 'fra.1': 'F1', 'ned.1': 'N1', 'bel.1': 'B1', 'por.1': 'P1', 'tur.1': 'T1'}
O = collections.defaultdict(list)
for f in glob.glob(sys.argv[1] + '/2627_*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            h, a = next((float(r[x]), float(r[y])) for x, y in (('PSH', 'PSA'), ('AvgH', 'AvgA'), ('B365H', 'B365A')) if r.get(x) and r.get(y))
            u, v = next((1 / float(r[p]), 1 / float(r[q])) for p, q in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('B365>2.5', 'B365<2.5')) if r.get(p) and r.get(q))
            O[Path(f).stem[5:]].append((datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'), r['HomeTeam'], r['AwayTeam'], int(r['FTHG']), int(r['FTAG']), u / (u + v), h, a))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError):
            pass


def sim(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


G = []
for f in glob.glob(sys.argv[2] + '/*.json'):
    lg = Path(f).stem[:-5]
    for x in json.loads(Path(f).read_text(encoding='utf-8')) if lg in LG else ():
        c, z = x['c'], x['f']
        if len(c['min_gols']) != c['gols'] or len(z['min_gols']) != z['gols']:
            continue
        d = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
        k = [(sim(c['time'], o[1]) + sim(z['time'], o[2]), o[5:]) for o in O[LG[lg]] if abs((o[0] - d).total_seconds()) < 36 * 3600 and o[3:5] == (c['gols'], z['gols'])]
        if k and max(k)[0] > 1:
            G.append((lg, x, *max(k)[1]))
mu = lambda t, p: math.exp(-3.6988 + 1.0352 * math.log(97 - t) + .3746 * math.log(p / (1 - p)))
B = []
for lg, x, p, h, a in G:
    fav, odd = (0, h) if h < a else (1, a)
    if odd > 2:
        continue
    mg = x['c']['min_gols'], x['f']['min_gols']
    for ini, fim, fx in ((10, 39, "10 a 39'"), (46, 65, "46 a 65'"), (66, 80, "66 a 80'")):
        for t in range(ini, fim + 1):
            g = [sum(m <= t for m in q) for q in mg]
            if g[1 - fav] - g[fav] in (1, 2):
                m, r = mu(t, p), len(mg[0]) + len(mg[1]) - sum(g)
                B.append((fx, lg, x['inicio'][:10], x['c']['time'] + ' x ' + x['f']['time'], t, f'{g[0]} x {g[1]}', odd, g[1 - fav] - g[fav], 1 - math.exp(-m), 1 - math.exp(-m) * (1 + m), r, m, f"{x['c']['gols']} x {x['f']['gols']}"))
                break
print(len(G), 'jogos com odd e minuto dos gols;', sum(min(g[3], g[4]) <= 2 for g in G), 'com favorito até 2.00')


def lin(n, q):
    if len(q) < 15:
        return print(f'  {n:34}{len(q):4} jogos (poucos)')
    p, r = np.array([b[8] for b in q]), np.array([b[10] for b in q])
    ac = r >= 1
    e2, m = np.array([b[9] for b in q]), np.array([b[11] for b in q])
    luc = np.where(ac, 1 / p * 1.03 - 1, -1)
    print(f'  {n:34}{len(q):4} jogos | +1 gol: {ac.sum()}V {(~ac).sum()}D = {ac.mean():.0%} (previsto {p.mean():.0%}) | +2 gols {np.mean(r >= 2):.0%} ({e2.mean():.0%}) | gols x previsto {r.sum() / m.sum() - 1:+.0%} ±{1.96 * (r - m).std() * math.sqrt(len(q)) / m.sum():.0%} | com 3% de valor {luc.mean():+.1%} ±{1.96 * luc.std() / math.sqrt(len(q)):.0%} por aposta')


for fx in ("10 a 39'", "46 a 65'", "66 a 80'"):
    q = [b for b in B if b[0] == fx]
    print('\n' + fx)
    lin('todos', q)
    lin('super favorito (até 1.50)', [b for b in q if b[6] <= 1.5])
    lin('favorito (1.50 a 2.00)', [b for b in q if b[6] > 1.5])
    lin('perdendo por 1', [b for b in q if b[7] == 1])
    lin('perdendo por 2', [b for b in q if b[7] == 2])
lin('\nTODAS AS ENTRADAS', B)
if len(sys.argv) > 3:
    with open(sys.argv[3], 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.writer(fh, delimiter=';')
        w.writerow(['faixa', 'liga', 'data', 'jogo', 'minuto', 'placar', 'odd do favorito', 'chance prevista de +1 gol', 'gols depois', 'final', 'resultado'])
        for b in sorted(B, key=lambda b: (b[2], b[3], b[4])):
            w.writerow([b[0], b[1], b[2], b[3], b[4], b[5], f'{b[6]:.2f}'.replace('.', ','), f'{b[8]:.0%}', b[10], b[12], 'green' if b[10] else 'red'])
