"""Trocação no EMPATE (aovivo.trocacao_ok + perfil dos times + necessidade): sai mais gol do que a odd de antes do jogo já previa?
Uso: python backtest/trocacao_empate.py <pasta football-data> <pasta futebol/jogos> <pasta de narrações> [todos]
"todos" = todos os campeonatos com narração, sem a odd: o previsto vem da média de gols da liga e do ataque x defesa dos times (jogos anteriores)."""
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
VAGAS = {'eng.1': 6, 'eng.2': 6, 'sco.1': 4, 'ger.1': 6, 'ger.2': 3, 'ita.1': 6, 'esp.1': 7, 'fra.1': 6, 'ned.1': 6, 'bel.1': 6, 'por.1': 5, 'tur.1': 4}
TODOS = len(sys.argv) > 4
O = collections.defaultdict(list)
for f in glob.glob(sys.argv[1] + '/2627_*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            a, b = next((1 / float(r[a]), 1 / float(r[b])) for a, b in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('B365>2.5', 'B365<2.5')) if r.get(a) and r.get(b))
            if .2 < a / (a + b) < .92:
                O[Path(f).stem[5:]].append((datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'), r['HomeTeam'], r['AwayTeam'], int(r['FTHG']), int(r['FTAG']), a / (a + b)))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError):
            pass


def sim(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


def narra(x):
    p = Path(sys.argv[3]) / f"{x['id']}.json"
    if not p.exists():
        return None
    s, verm, ruim = [], 999, 0
    for t, per, tp, tx in json.loads(p.read_text(encoding='utf-8'))[1]:
        m, u = re.match(r'(\d+)', t), tx.lower()
        if not m or per not in (1, 2):
            continue
        if 'red card' in (tp + ' ' + u).lower():
            verm = min(verm, int(m[1]))
        if u.startswith(('attempt', 'goal!')):
            q = 0 if f"({x['c']['time']})" in tx else 1 if f"({x['f']['time']})" in tx else -1
            ruim += q < 0
            s.append((int(m[1]) if per == 2 else min(45, int(m[1])), q, u.startswith(('goal!', 'attempt saved'))))
    return (s, verm) if len(s) >= 8 and not ruim else None


G = []
for f in glob.glob(sys.argv[2] + '/*.json'):
    lg = Path(f).stem[:-5]
    if lg not in LG and not TODOS:
        continue
    js = sorted(json.loads(Path(f).read_text(encoding='utf-8')), key=lambda x: x['inicio'])
    H, A = collections.defaultdict(list), collections.defaultdict(list)  # só jogos anteriores: (feitos, sofridos) em casa e fora
    pts, n = collections.Counter(), collections.Counter()
    times = {x[l]['time'] for x in js for l in 'cf'}
    todos, conf = [], None
    for x in js:
        c, z = x['c'], x['f']
        a, b, ga, gb = c['time'], z['time'], c['gols'], z['gols']
        cen = prec = conf = forca = None
        if min(n[a], n[b]) >= 5 and H[a] and A[b]:
            m = np.mean([v for q in todos for v in q])
            mh, ma = np.mean([q[0] for q in todos]), np.mean([q[1] for q in todos])
            ta, tb = H[a] + A[a], H[b] + A[b]
            at = lambda t, q, ref: .5 * np.mean([v[0] for v in t]) / m + .5 * np.mean([v[0] for v in q]) / ref
            df = lambda t, q, ref: .5 * np.mean([v[1] for v in t]) / m + .5 * np.mean([v[1] for v in q]) / ref
            fc, ff, rc, rf = at(ta, H[a], mh) >= 1.25, at(tb, A[b], ma) >= 1.25, df(ta, H[a], ma) >= 1.2, df(tb, A[b], mh) >= 1.2
            forca = at(ta, H[a], mh), at(tb, A[b], ma), df(ta, H[a], ma), df(tb, A[b], mh)
            conf = (max(.4, np.mean(at(ta, H[a], mh))) * max(.4, df(tb, A[b], mh)) + max(.4, at(tb, A[b], ma)) * max(.4, df(ta, H[a], ma))) / 2, 2 * m
            cen = bool((fc and ff) or (fc and rf) or (ff and rc))
            tab = sorted((pts[t] for t in times), reverse=True)
            prec = any(tab[0] - pts[t] <= 6 or pts[t] - tab[-3] <= 4 or (tab[VAGAS.get(lg, 5) - 1] - pts[t] <= 4 and pts[t] - tab[VAGAS.get(lg, 5)] <= 3) for t in (a, b))
        H[a].append((ga, gb))
        A[b].append((gb, ga))
        todos.append((ga, gb))
        pts[a] += 3 * (ga > gb) + (ga == gb)
        pts[b] += 3 * (gb > ga) + (ga == gb)
        n[a] += 1
        n[b] += 1
        if len(c['min_gols']) != ga or len(z['min_gols']) != gb:
            continue
        if TODOS:
            if conf:
                G.append((x, conf, cen, prec, forca))
            continue
        d = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
        k = [(sim(a, o[1]) + sim(b, o[2]), o[5]) for o in O[LG[lg]] if abs((o[0] - d).total_seconds()) < 36 * 3600 and (o[3], o[4]) == (ga, gb)]
        if k and max(k)[0] > 1:
            G.append((x, max(k)[1], cen, prec, forca))
with ThreadPoolExecutor(8) as ex:
    S = list(ex.map(narra, [g[0] for g in G]))
R = []
for i, ((x, p, cen, prec, _), s) in enumerate(zip(G, S)):
    if not s:
        continue
    mc, mf = x['c']['min_gols'], x['f']['min_gols']
    for T in range(15, 71, 5):
        a, b = sum(m <= T for m in mc), sum(m <= T for m in mf)
        if a != b or s[1] <= T:
            continue
        w = [q for q in s[0] if T - 10 < q[0] <= T]
        cc, cf, sg = sum(q[1] == 0 for q in w), sum(q[1] == 1 for q in w), sum(q[2] for q in w)
        R.append((i, T, p[0] if TODOS else p, a, len(mc) + len(mf) - 2 * a, cc, cf, sg, -1 if cen is None else cen, -1 if prec is None else prec, p[1] if TODOS else 0))
J, T, P, GA, Y, CC, CF, SG, CEN, PREC, LIGA = np.array(R, float).T
J = np.unique(J, return_inverse=True)[1]
nj = J.max() + 1
X = np.c_[np.ones(len(J)), np.log(97 - T), np.log(P), GA == 0, np.log(LIGA)] if TODOS else np.c_[np.ones(len(J)), np.log(97 - T), np.log(P / (1 - P)), GA == 0]


def fit(X, y):
    w = np.zeros(X.shape[1])
    w[0] = math.log(y.mean())
    for _ in range(40):
        m = np.exp(np.clip(X @ w, -8, 4))
        w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .01, X.T @ (y - m))
    return w


E = np.zeros(len(J))
for q in range(5):
    t = J % 5 == q
    E[t] = np.exp(X[t] @ fit(X[~t], Y[~t]))
W = np.random.default_rng(1).multinomial(nj, np.ones(nj) / nj, 500)
p1, p2 = 1 - np.exp(-E), 1 - np.exp(-E) * (1 + E)
print(len(G), 'jogos;', nj, 'com narração e empate em algum momento')


def lin(n, q):
    if len(set(J[q])) < 15:
        return print(f"  {n:46}{len(set(J[q])):4} jogos (poucos)")
    a, b = np.bincount(J[q], Y[q], nj), np.bincount(J[q], E[q], nj)
    with np.errstate(all='ignore'):
        dp = np.nanstd((W @ a) / (W @ b))
    print(f"  {n:46}{len(set(J[q])):4} jogos | gols contra o previsto {a.sum() / b.sum() - 1:+4.0%} ±{dp:.0%} | +1 gol {np.mean(Y[q] >= 1):.0%} (previsto {p1[q].mean():.0%}) | +2 gols {np.mean(Y[q] >= 2):.0%} ({p2[q].mean():.0%})")


tr = (CC >= 2) & (CF >= 2) & ((CC + CF >= 5) | (SG >= 2))
um = (CC + CF >= 4) & ~tr
print('\nCADA CRITÉRIO SOZINHO (empate, sem expulsão, 15 a 70 min)')
lin('todos os empates', T > 0)
lin('trocação agora (2+ cada, 5+ ou 2 no gol)', tr)
lin('sem trocação', ~tr)
lin('mesma pressão, mas de um lado só (4+ chutes)', um)
lin('jogo morno (0-1 chute)', CC + CF <= 1)
lin('perfil ofensivo', CEN == 1)
lin('sem perfil ofensivo', CEN == 0)
lin('alguém precisa do resultado', PREC == 1)
lin('ninguém precisa', PREC == 0)
print('\nJUNTOS')
lin('trocação + perfil', tr & (CEN == 1))
lin('trocação sem perfil', tr & (CEN == 0))
lin('trocação + precisa', tr & (PREC == 1))
lin('A REGRA DE HOJE (trocação + perfil + precisa)', tr & (CEN == 1) & (PREC == 1))
if not TODOS:
    lin('trocação + Over 2.5 antes de 58%+', tr & (P >= .58))
    lin('trocação + Over 2.5 antes abaixo de 52%', tr & (P < .52))
lin('perfil, SEM trocação', ~tr & (CEN == 1))
lin('perfil + 4+ chutes somados', (CC + CF >= 4) & (CEN == 1))
lin('perfil + trocação leve (1+ de cada, 3+ somados)', (CC >= 1) & (CF >= 1) & (CC + CF >= 3) & (CEN == 1))
lin('trocação leve (1+ de cada, 3+ somados)', (CC >= 1) & (CF >= 1) & (CC + CF >= 3))
print('\nTROCAÇÃO POR MINUTO E PLACAR')
for n, q in (("15-30'", T <= 30), ("35-45'", (T >= 35) & (T <= 45)), ("50-60'", (T >= 50) & (T <= 60)), ("65-70'", T >= 65), ('0 x 0', GA == 0), ('1 x 1 ou mais', GA >= 1)):
    lin(n, tr & q)
print('\nTROCAÇÃO MAIS FORTE')
for n, q in (('3+ de cada lado', (CC >= 3) & (CF >= 3)), ('7+ chutes, 2+ cada', tr & (CC + CF >= 7)), ('3+ no gol, 2+ chutes cada', tr & (SG >= 3))):
    lin(n, q)

# ataque x defesa: não precisa da narração, então usa todos os jogos com o minuto dos gols
R = []
for i, (x, p, _, _, fo) in enumerate(G):
    if not fo:
        continue
    mc, mf = x['c']['min_gols'], x['f']['min_gols']
    for t in range(15, 71, 5):
        a, b = sum(m <= t for m in mc), sum(m <= t for m in mf)
        R.append((i, t, p[0] if TODOS else p, a + b, len(mc) + len(mf) - a - b, a == b, *fo, p[1] if TODOS else 1))
J, T, P, GA, Y, EMP, AC, AF, DC, DF, LIGA = np.array(R, float).T
J = np.unique(J, return_inverse=True)[1]
nj = J.max() + 1
X = np.c_[np.ones(len(J)), np.log(97 - T), np.log(P) if TODOS else np.log(P / (1 - P)), GA == 0, np.log(LIGA)][:, :5 if TODOS else 4]
E = np.zeros(len(J))
for q in range(5):
    t = J % 5 == q
    E[t] = np.exp(X[t] @ fit(X[~t], Y[~t]))
W = np.random.default_rng(1).multinomial(nj, np.ones(nj) / nj, 500)
p1, p2 = 1 - np.exp(-E), 1 - np.exp(-E) * (1 + E)
fc, ff, rc, rf, bc, bf = AC >= 1.2, AF >= 1.2, DC >= 1.2, DF >= 1.2, DC <= .8, DF <= .8
for nome, base in (('QUALQUER PLACAR', T > 0), ('EMPATE', EMP == 1)):
    print(f'\nATAQUE x DEFESA, {nome} (15 a 70 min; forte/fraco = 20% da média da liga; {nj} jogos)')
    lin('todos', base)
    lin('ataque forte x defesa fraca', base & ((fc & rf) | (ff & rc)))
    lin('ataque forte x defesa forte', base & ((fc & bf) | (ff & bc)))
    lin('dois ataques fortes', base & fc & ff)
    lin('dois ataques fortes, duas defesas fracas', base & fc & ff & rc & rf)
    lin('duas defesas fracas', base & rc & rf)
    lin('duas defesas fortes', base & bc & bf)
    lin('nenhum ataque forte x defesa fraca', base & ~((fc & rf) | (ff & rc)))
