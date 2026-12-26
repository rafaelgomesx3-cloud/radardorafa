"""Pedido do usuário (26/12/2026): 2 gols de diferença por campeonato, favorito perdendo e a "fome" (objetividade: chutes no gol) de quem perde.
Uso: python backtest/fome_e_diferenca.py <pasta football-data> <pasta futebol/jogos> <pasta de narrações>"""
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

NOME = {'E0': 'Inglaterra 1', 'E1': 'Inglaterra 2', 'D1': 'Alemanha 1', 'D2': 'Alemanha 2', 'I1': 'Itália 1', 'I2': 'Itália 2', 'SP1': 'Espanha 1', 'SP2': 'Espanha 2', 'F1': 'França 1', 'F2': 'França 2',
        'N1': 'Holanda', 'B1': 'Bélgica', 'P1': 'Portugal', 'T1': 'Turquia', 'SC0': 'Escócia', 'G1': 'Grécia'}
LG = {'eng.1': 'E0', 'eng.2': 'E1', 'sco.1': 'SC0', 'ger.1': 'D1', 'ger.2': 'D2', 'ita.1': 'I1', 'esp.1': 'SP1', 'fra.1': 'F1', 'ned.1': 'N1', 'bel.1': 'B1', 'por.1': 'P1', 'tur.1': 'T1'}
logit = lambda p: np.log(p / (1 - p))
R, O = [], collections.defaultdict(list)
for f in sorted(glob.glob(sys.argv[1] + '/*.csv')):
    lg = Path(f).stem[5:]
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            h, d, a = next([1 / float(r[k]) for k in ks] for ks in (('PSH', 'PSD', 'PSA'), ('AvgH', 'AvgD', 'AvgA'), ('B365H', 'B365D', 'B365A')) if all(r.get(k) for k in ks))
            u, v = next((1 / float(r[p]), 1 / float(r[q])) for p, q in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('B365>2.5', 'B365<2.5')) if r.get(p) and r.get(q))
            hh, ha, x, y = (int(r[k]) for k in ('HTHG', 'HTAG', 'FTHG', 'FTAG'))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError):
            continue
        p = u / (u + v)
        if not .2 < p < .92 or x < hh or y < ha:
            continue
        R.append((lg, p, 1 / h, 1 / a, hh - ha, x + y - hh - ha, x - hh, y - ha, x - y, x + y))
        if '2627_' in Path(f).name:
            O[lg].append((datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'), r['HomeTeam'], r['AwayTeam'], x, y, p, 1 / h, 1 / a))
L = np.array([r[0] for r in R])
P, OH, OA, DIF, Y, YH, YA, FIM, TOT = np.array([r[1:] for r in R], float).T


def fit(X, y):
    w = np.zeros(X.shape[1])
    w[0] = math.log(y.mean())
    for _ in range(40):
        m = np.exp(np.clip(X @ w, -8, 4))
        w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .01, X.T @ (y - m))
    return w


X = np.c_[np.ones(len(P)), logit(P)]
E = np.exp(X @ fit(X, Y))  # gols do 2º tempo que a odd de antes já previa, em qualquer placar
print(len(R), 'jogos, 2017-2026\n\n2 GOLS DE DIFERENÇA NO INTERVALO, por campeonato (ordem: gols por jogo)')


def lin(n, q):
    k, r = q.sum(), Y[q].sum() / E[q].sum() - 1
    print(f"  {n:34}{k:6} jogos | +1 gol {np.mean(Y[q] >= 1):.0%} (odd previa {np.mean(1 - np.exp(-E[q])):.0%}) | +2 gols {np.mean(Y[q] >= 2):.0%} ({np.mean(1 - np.exp(-E[q]) * (1 + E[q])):.0%}) | gols x previsto {r:+.0%} ±{1.96 * (Y[q] - E[q]).std() * math.sqrt(k) / E[q].sum():.0%}")


D2, D1, D0 = abs(DIF) == 2, abs(DIF) == 1, DIF == 0
for lg in sorted(NOME, key=lambda g: -TOT[L == g].mean()):
    lin(f"{NOME[lg]} ({TOT[L == lg].mean():.2f} gols/jogo)", D2 & (L == lg))
over, ing_ale = np.isin(L, [g for g in NOME if TOT[L == g].mean() >= 2.85]), np.isin(L, ['E0', 'D1'])
print('  campeonatos over (2,85+):', [NOME[g] for g in NOME if TOT[L == g].mean() >= 2.85])
for n, q in (('Inglaterra 1 + Alemanha 1', ing_ale), ('Inglaterra e Alemanha, 1 e 2', np.isin(L, ['E0', 'E1', 'D1', 'D2'])), ('campeonatos over', over), ('os outros', ~over)):
    print(' ' + n)
    for m, z in (('empate', D0), ('1 gol de diferença', D1), ('2 gols', D2), ('3+ gols', abs(DIF) >= 3)):
        lin('  ' + m, q & z)
print('\nFAVORITO PERDENDO NO INTERVALO')
OP, YP, FP = np.where(DIF < 0, OH, OA), np.where(DIF < 0, YH, YA), np.where(DIF < 0, FIM, -FIM)
for g in (1, 2):
    for a, b, n in ((1, 1.5, 'super favorito (até 1.50)'), (1.5, 2, 'favorito (1.50 a 2.00)'), (2, 3, 'parelho (2.00 a 3.00)'), (3, 99, 'azarão (3.00+)')):
        q = (abs(DIF) == g) & (OP > a) & (OP <= b)
        lin(f'por {g}: {n}', q)
        print(f"{'':36}quem perde marca {np.mean(YP[q] >= 1):.0%}, empata ou vira {np.mean(FP[q] >= 0):.0%}, vira {np.mean(FP[q] > 0):.0%}")
print(' favorito até 2.00 perdendo por 1 ou 2')
for n, q in (('campeonatos over', over), ('os outros', ~over)):
    lin('  ' + n, q & (D1 | D2) & (OP <= 2))


# ---------------- fome: lances de quem perde, com o relógio dos 50 aos 75'
def sim(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


def narra(x):
    p = Path(sys.argv[3]) / f"{x['id']}.json"
    if not p.exists():
        return None
    s, verm = [], 999
    for t, per, tp, tx in json.loads(p.read_text(encoding='utf-8'))[1]:
        m, u = re.match(r'(\d+)', t or ''), (tx or '').lower()
        if not m or per not in (1, 2):
            continue
        if 'red card' in (tp + ' ' + u).lower():
            verm = min(verm, int(m[1]))
        if u.startswith(('attempt', 'goal!')):
            q = re.findall(r'\(([^()]+)\)', tx)
            if q:
                s.append((int(m[1]) if per == 2 else min(45, int(m[1])), q[0], u.startswith(('goal!', 'attempt saved'))))
    ns = {q[1] for q in s}
    if len(ns) != 2 or len(s) < 8:
        return None
    n1, n2 = sorted(ns)
    c, z = x['c']['time'], x['f']['time']
    d = sim(n1, c) + sim(n2, z) - sim(n2, c) - sim(n1, z)
    if abs(d) < .3:
        return None
    casa = n1 if d > 0 else n2
    return [(m, 0 if q == casa else 1, g) for m, q, g in s], verm


G = []
for f in glob.glob(sys.argv[2] + '/*.json'):
    lg = LG.get(Path(f).stem[:-5])
    for x in json.loads(Path(f).read_text(encoding='utf-8')) if lg else ():
        c, z = x['c'], x['f']
        if len(c['min_gols']) != c['gols'] or len(z['min_gols']) != z['gols']:
            continue
        d = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
        k = [(sim(c['time'], o[1]) + sim(z['time'], o[2]), o[5:]) for o in O[lg] if abs((o[0] - d).total_seconds()) < 36 * 3600 and o[3:5] == (c['gols'], z['gols'])]
        if k and max(k)[0] > 1:
            G.append((x, *max(k)[1], lg))
with ThreadPoolExecutor(8) as ex:
    S = list(ex.map(narra, [g[0] for g in G]))
Q = []
for i, ((x, p, oh, oa, lg), s) in enumerate(zip(G, S)):
    if not s:
        continue
    mg = x['c']['min_gols'], x['f']['min_gols']
    for T in range(50, 76, 5):
        a, b = (sum(m <= T for m in q) for q in mg)
        if a == b or abs(a - b) > 2 or s[1] <= T:
            continue
        l = int(a > b)  # quem perde
        jan = [q for q in s[0] if T - 15 < q[0] <= T]
        ch, no, og = sum(q[1] == l for q in jan), sum(q[1] == l and q[2] for q in jan), sum(q[1] != l and q[2] for q in jan)
        tc, tn = sum(q[1] == l and q[0] <= T for q in s[0]), sum(q[1] == l and q[2] and q[0] <= T for q in s[0])
        Q.append((i, T, p, abs(a - b), len(mg[0]) + len(mg[1]) - a - b, len(mg[l]) - (b if l else a), ch, no, og, tc, tn, oa if l else oh, lg in ('E0', 'D1', 'E1', 'D2')))
J, T, P, DIF, Y, YP, CH, NO, OG, TC, TN, OD, IA = np.array(Q, float).T
J = np.unique(J, return_inverse=True)[1]
nj = J.max() + 1


def previsto(y, extra):
    X = np.c_[np.ones(len(J)), np.log(97 - T), logit(P), extra]
    e = np.zeros(len(J))
    for k in range(5):
        t = J % 5 == k
        e[t] = np.exp(X[t] @ fit(X[~t], y[~t]))
    return e


ET, EP = previsto(Y, DIF == 2), previsto(YP, np.c_[DIF == 2, np.log(OD)])
W = np.random.default_rng(1).multinomial(nj, np.ones(nj) / nj, 500)
print(f'\nFOME DE QUEM PERDE por 1 ou 2, dos 50 aos 75 ({nj} jogos, sem expulsão). Previsto = minuto, odds de antes e diferença; ± é 95%')


def dif(q, y, e):
    a, b = np.bincount(J[q], y[q], nj), np.bincount(J[q], e[q], nj)
    with np.errstate(all='ignore'):
        return f"{a.sum() / b.sum() - 1:+.0%} ±{1.96 * np.nanstd((W @ a) / (W @ b)):.0%}"


def lf(n, q):
    k = len(set(J[q]))
    print(f"  {n:52}{k:4} jogos" + (' (poucos)' if k < 25 else f" | gols no jogo {dif(q, Y, ET)} | gols de quem perde {dif(q, YP, EP)} | +1 gol {np.mean(Y[q] >= 1):.0%} (previsto {np.mean(1 - np.exp(-ET[q])):.0%})"))


ob = TN / np.maximum(TC, 1)
for n, q in (('todos', J >= 0), ('chutes em 15 min: 0 ou 1', CH <= 1), ('chutes: 2 ou 3', (CH >= 2) & (CH <= 3)), ('chutes: 4 ou mais', CH >= 4),
             ('no gol em 15 min: 0', NO == 0), ('no gol: 1', NO == 1), ('no gol: 2 ou mais', NO >= 2),
             ('muito chute, nada no gol (4+ e 0)', (CH >= 4) & (NO == 0)), ('objetivo (metade no gol, 2+ chutes)', (CH >= 2) & (NO * 2 >= CH)),
             ('jogo todo: menos de 1/4 no gol (5+ chutes)', (TC >= 5) & (ob < .25)), ('jogo todo: 40%+ no gol (5+ chutes)', (TC >= 5) & (ob >= .4)),
             ('os dois acertam o gol em 15 min', (NO >= 1) & (OG >= 1)), ('ninguém acerta o gol em 15 min', (NO == 0) & (OG == 0)),
             ('favorito até 2.00 perdendo', OD <= 2), ('favorito perdendo, 1+ no gol', (OD <= 2) & (NO >= 1)), ('favorito perdendo, 0 no gol', (OD <= 2) & (NO == 0)),
             ('2 de diferença', DIF == 2), ('2 de diferença, quem perde acerta 1+', (DIF == 2) & (NO >= 1)), ('2 de diferença, quem perde não acerta', (DIF == 2) & (NO == 0)),
             ('2 de diferença, Inglaterra e Alemanha', (DIF == 2) & (IA == 1)), ('2 de diferença, outros', (DIF == 2) & (IA == 0))):
    lf(n, q)
