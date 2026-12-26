"""Equação do Over 1.5 dos 46 aos 65' (0 ou 1 gol no jogo): minuto, chance de Over 2.5 antes do apito, placar e chutes dos últimos 10 min.
Uso: python backtest/over15_equacao.py <pasta football-data> <pasta futebol/jogos> <pasta de narrações>"""
import collections
import csv
import glob
import io
import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

LG = {'eng.1': 'E0', 'eng.2': 'E1', 'sco.1': 'SC0', 'ger.1': 'D1', 'ger.2': 'D2', 'ita.1': 'I1', 'esp.1': 'SP1', 'fra.1': 'F1', 'ned.1': 'N1', 'bel.1': 'B1', 'por.1': 'P1', 'tur.1': 'T1'}
O, H = collections.defaultdict(list), []
for f in glob.glob(sys.argv[1] + '/*.csv'):
    m = re.fullmatch(r'(\d{4})_([A-Z]+\d?)', Path(f).stem)
    if not m:
        continue
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            a, b = next((1 / float(r[a]), 1 / float(r[b])) for a, b in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('B365>2.5', 'B365<2.5')) if r.get(a) and r.get(b))
            p, ft, ht = a / (a + b), int(r['FTHG']) + int(r['FTAG']), int(r['HTHG']) + int(r['HTAG'])
            if not .2 < p < .92:
                continue
            if m[1] == '2627':
                O[m[2]].append((datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'), r['HomeTeam'], r['AwayTeam'], int(r['FTHG']), int(r['FTAG']), p))
            else:
                H.append((p, ht, ft - ht))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError):
            pass


def sim(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


def narra(i):
    p = Path(sys.argv[3]) / f'{i}.json'
    if not p.exists():
        return None
    s, verm = [], 999
    for t, per, tp, tx in json.loads(p.read_text(encoding='utf-8'))[1]:
        m, u = re.match(r'(\d+)', t), tx.lower()
        if m and per in (1, 2) and u.startswith(('attempt', 'goal!')):
            s.append((int(m[1]) if per == 2 else min(45, int(m[1])), u.startswith(('goal!', 'attempt saved'))))
        if m and 'red card' in (tp + ' ' + u).lower():
            verm = min(verm, int(m[1]))
    return s, verm


G = []
for f in glob.glob(sys.argv[2] + '/*.json'):
    lg = Path(f).stem[:-5]
    for x in json.loads(Path(f).read_text(encoding='utf-8')) if lg in LG else []:
        c, z = x['c'], x['f']
        if len(c['min_gols']) != c['gols'] or len(z['min_gols']) != z['gols']:
            continue
        d = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
        k = [(sim(c['time'], o[1]) + sim(z['time'], o[2]), o[5]) for o in O[LG[lg]] if abs((o[0] - d).total_seconds()) < 36 * 3600 and (o[3], o[4]) == (c['gols'], z['gols'])]
        if k and max(k)[0] > 1:
            G.append((x['id'], max(k)[1], c['min_gols'] + z['min_gols']))
with ThreadPoolExecutor(8) as ex:
    S = dict(zip([g[0] for g in G], ex.map(narra, [g[0] for g in G])))


def mu0(t, p):  # aovivo.chance_mais, sem o fator dos chutes
    return np.exp(-3.6988 + 1.0352 * np.log(97 - t) + .3746 * np.log(p / (1 - p)))


def po(mu, k):
    return 1 - np.exp(-mu) * (1 + mu if k == 2 else 1)


H = np.array(H, float)
print(len(G), 'jogos da temporada com odd e minuto;', len(H), 'jogos de temporadas fechadas')
print('\nTEMPORADAS FECHADAS: gols depois do intervalo, real / equação atual')
ADJ = {}
for k in (0, 1):
    q = H[H[:, 1] == k]
    e = mu0(45, q[:, 0])
    ADJ[k] = q[:, 2].sum() / e.sum()
    y = q[:, 2] >= 2 - k
    print(f"  {k} gol: {ADJ[k]:.3f} ±{math.sqrt(q[:, 2].sum()) / e.sum():.3f} ({len(q)}) | Over 1.5 bateu {y.mean():.1%}, equação {po(e, 2 - k).mean():.1%}, com o ajuste {po(e * ADJ[k], 2 - k).mean():.1%}")
    for a, b in ((0, .45), (.45, .52), (.52, .58), (.58, .65), (.65, 1)):
        w = (q[:, 0] >= a) & (q[:, 0] < b)
        print(f"     Over 2.5 antes {a:.0%}-{b:.0%}: bateu {y[w].mean():.1%} | com o ajuste {po(e[w] * ADJ[k], 2 - k).mean():.1%} ({w.sum()})")
R = []
for i, p, mg in G:
    s = S[i]
    for t in range(46, 66):
        k = sum(m <= t for m in mg)
        if k <= 1 and not (s and s[1] <= t):
            R.append((i, t, p, k, len(mg) - k, *((sum(t - 10 < q[0] <= t for q in s[0]), sum(t - 10 < q[0] <= t and q[1] for q in s[0]), sum(q[0] <= 45 and q[1] for q in s[0]), sum(q[0] <= 45 for q in s[0])) if s and len(s[0]) >= 8 else (-1,) * 4)))
ids = {j: n for n, j in enumerate(sorted({r[0] for r in R}))}
J = np.array([ids[r[0]] for r in R])
T, P, K, Y, C, CG, G1, C1 = (np.array([r[c] for r in R], float) for c in range(1, 9))
E = mu0(T, P) * np.where(K == 0, ADJ[0], ADJ[1])
V = np.where(K == 0, Y >= 2, Y >= 1)
Q = np.where(K == 0, po(E, 2), po(E, 1))
W = np.random.default_rng(1).multinomial(len(ids), np.ones(len(ids)) / len(ids), 400)


def lin(n, q):
    a, b = np.bincount(J[q], Y[q], len(ids)), np.bincount(J[q], E[q], len(ids))
    v, c = np.bincount(J[q], V[q], len(ids)), np.bincount(J[q], None, len(ids))
    with np.errstate(all='ignore'):
        print(f"  {n:34}{len(set(J[q])):5} jogos | bateu {V[q].mean():.1%} ±{np.nanstd((W @ v) / (W @ c)):.1%} equação {Q[q].mean():.1%} | gols real/equação {a.sum() / b.sum():.2f} ±{np.nanstd((W @ a) / (W @ b)):.2f}")


print("\nESTA TEMPORADA (não usada no ajuste do placar), 46 a 65':")
for k in (0, 1):
    q = K == k
    lin(f'{k} gol', q)
    for a, b in ((46, 49), (50, 54), (55, 59), (60, 65)):
        lin(f"   {a}-{b}'", q & (T >= a) & (T <= b))
    for a, b in ((0, .5), (.5, .58), (.58, 1)):
        lin(f'   Over 2.5 antes {a:.0%}-{b:.0%}', q & (P >= a) & (P < b))
    for n, w in (('0-1 chute em 10 min', (C >= 0) & (C <= 1)), ('2-3 chutes', (C >= 2) & (C <= 3)), ('4-5 chutes', (C >= 4) & (C <= 5)), ('6+ chutes', C >= 6), ('com pressão (2+ no gol ou 4+ chutes)', (C >= 4) | (CG >= 2)), ('sem pressão', (C >= 0) & (C < 4) & (CG < 2)),
                 ('1T: 0-1 no gol', (G1 >= 0) & (G1 <= 1)), ('1T: 2-3 no gol', (G1 >= 2) & (G1 <= 3)), ('1T: 4+ no gol', G1 >= 4), ('1T: até 9 chutes', (C1 >= 0) & (C1 <= 9)), ('1T: 10+ chutes', C1 >= 10)):
            lin('   ' + n, q & w)
            lin('      46-54\'', q & w & (T < 55))
print('\nCHANCE E ODD MÍNIMA (5% de folga), por Over 2.5 antes do apito')
for k in (0, 1):
    for p in (.45, .52, .58, .65, .72):
        print(f"  {k} gol, {p:.0%}: " + ' | '.join(f"{t}' {c:.0%} {1.05 / c:.2f}" for t in (46, 50, 55, 60, 65) for c in [float(po(mu0(t, p) * ADJ[k], 2 - k))]))
