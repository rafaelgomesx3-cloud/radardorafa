"""Over 2.5 antes do jogo: casa comum (Bet365, no lugar da Unibet) x Pinnacle sem margem. Retorno e CLV por valor e por faixa de chance.
Uso: python backtest/over25_pre.py <pasta football-data temporada_divisao.csv>"""
import csv, glob, io, math, re, sys
from pathlib import Path
import numpy as np
R = []
for f in glob.glob(sys.argv[1] + '/*.csv'):
    m = re.fullmatch(r'(\d{4})_([A-Z]+\d?)', Path(f).stem)
    if not m: continue
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            v = [float(r[k]) for k in ('P>2.5', 'P<2.5', 'B365>2.5', 'B365<2.5')]; g = int(r['FTHG']) + int(r['FTAG'])
        except (KeyError, ValueError, TypeError): continue
        if min(v) <= 1.05 or not 1.0 < 1 / v[0] + 1 / v[1] < 1.1 or not 1.0 < 1 / v[2] + 1 / v[3] < 1.15: continue
        try: fe = [float(r[k]) for k in ('PC>2.5', 'PC<2.5')]; fe = fe if min(fe) > 1.05 else None
        except (KeyError, ValueError, TypeError): fe = None
        p = (1 / v[0]) / (1 / v[0] + 1 / v[1]); pf = None if fe is None else (1 / fe[0]) / (1 / fe[0] + 1 / fe[1])
        for lado, pr, o, y, pc in (('Over', p, v[2], g > 2.5, pf), ('Under', 1 - p, v[3], g < 2.5, None if pf is None else 1 - pf)): R.append((lado, m[1], m[2], pr, o, pr * o - 1, y, np.nan if pc is None else pc * o - 1))
L = np.array([r[0] for r in R]); te = np.array([r[1] for r in R]); lg = np.array([r[2] for r in R]); p, o, ev, y, clv = (np.array([r[k] for r in R], float) for k in range(3, 8))
print(len(R) // 2, 'jogos com odds das duas casas,', min(set(te)), 'a', max(set(te)))
def lin(n, q):
    if q.sum() < 30: return print(f"  {n:34}{q.sum():5}  poucos")
    l = np.where(y[q] == 1, o[q] - 1, -1); c = clv[q][~np.isnan(clv[q])]
    print(f"  {n:34}{q.sum():5} apostas | acerto {y[q].mean():.0%} (esperado {p[q].mean():.0%}) | odd {o[q].mean():.2f} | retorno {l.mean():+.1%} ±{l.std() / math.sqrt(q.sum()):.1%} | contra o fechamento {c.mean() if len(c) else float('nan'):+.1%} ({len(c)})")
for lado in ('Over', 'Under'):
    print(f"\n{lado.upper()} 2.5, odd de 1.50 a 3.50, por valor contra a Pinnacle"); b = (L == lado) & (o >= 1.5) & (o <= 3.5)
    lin('todas, sem critério', b)
    for a, z in ((0, .01), (.01, .02), (.02, .03), (.03, .05), (.05, .15)): lin(f"valor {a:.0%} a {z:.0%}", b & (ev >= a) & (ev < z))
    lin('VALOR 2% OU MAIS', b & (ev >= .02) & (ev < .15)); lin('valor 3% ou mais', b & (ev >= .03) & (ev < .15)); lin('valor 1% ou mais', b & (ev >= .01) & (ev < .15))
b = (L == 'Over') & (o >= 1.5) & (o <= 3.5) & (ev >= .02) & (ev < .15)
print('\nOVER 2.5 com 2% ou mais, por chance da Pinnacle')
for a, z in ((.25, .45), (.45, .50), (.50, .55), (.55, .60), (.60, .70)): lin(f"chance {a:.0%} a {z:.0%}", b & (p >= a) & (p < z))
print('por período'); lin('até 2020/21', b & (te < '2122')); lin('de 2021/22 em diante', b & (te >= '2122')); print('por campeonato (60+ apostas)')
for l in sorted(set(lg)):
    if (b & (lg == l)).sum() >= 60: lin(l, b & (lg == l))
