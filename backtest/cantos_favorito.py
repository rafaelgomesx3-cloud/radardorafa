"""Over de cantos do FAVORITO (odd de antes até 1.80) que está empatando ou perdendo por 1 ou 2: a conta acerta? Quantos greens e reds?
Uso: python backtest/cantos_favorito.py <pasta de narrações> <pasta futebol/jogos> <pasta football-data>"""
import collections
import csv
import glob
import io
import json
import math
import re
import sys
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

LG = {'eng.1': 'E0', 'eng.2': 'E1', 'sco.1': 'SC0', 'ger.1': 'D1', 'ger.2': 'D2', 'ita.1': 'I1', 'esp.1': 'SP1', 'fra.1': 'F1', 'ned.1': 'N1', 'bel.1': 'B1', 'por.1': 'P1', 'tur.1': 'T1'}
O = collections.defaultdict(list)
for f in glob.glob(sys.argv[3] + '/2627_*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            d = datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y')
            a = next([float(r[k]) for k in ks] for ks in (('PSH', 'PSD', 'PSA'), ('AvgH', 'AvgD', 'AvgA'), ('B365H', 'B365D', 'B365A')) if all(r.get(k) for k in ks))
            O[Path(f).stem[5:]].append((d, r['HomeTeam'], r['AwayTeam'], int(r['FTHG']), int(r['FTAG']), a))
        except (StopIteration, KeyError, ValueError):
            pass


def sim(a, b):
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])


A, G, C, S, LL = {}, *(collections.defaultdict(list) for _ in range(4))
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        i, lg = str(x['id']), Path(f).stem[:-5]
        A[i] = (lg, x)
        if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None:
            continue
        for a, b in (('c', 'f'), ('f', 'c')):
            k = (lg, x[a]['time'])
            G[k].append((i, x[a]['gols'] - x[b]['gols']))
            C[k].append((i, x[a]['escanteios']))
            S[k].append((i, x[b]['escanteios']))
            LL[lg].append(x[a]['escanteios'])
geral = np.mean([v for q in LL.values() for v in q])
mliga = {q: (sum(v) + 40 * geral) / (len(v) + 40) for q, v in LL.items()}


def med(D, k, i, base, p):
    v = [t for j, t in D[k] if j != i]
    return (sum(v) + p * base) / (len(v) + p)


R, casados = [], 0
for f in glob.glob(sys.argv[1] + '/*.json'):
    i = Path(f).stem
    if i not in A:
        continue
    lg, x = A[i]
    if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None or len(x['c']['min_gols']) != x['c']['gols'] or len(x['f']['min_gols']) != x['f']['gols']:
        continue
    nm, co, sh, red, ruim = (x['c']['time'], x['f']['time']), [], [], [], False
    for t, p, tp, tx in json.loads(Path(f).read_text(encoding='utf-8'))[1]:
        m = re.match(r'(\d+)', t)
        if not m or p not in (1, 2):
            continue
        m, u = int(m[1]), tx.lower()
        if 'red card' in (tp + ' ' + u).lower():
            red.append(m)
        if u.startswith('corner,'):
            co.append((p, m, 0 if tx[8:].startswith(nm[0]) else 1 if tx[8:].startswith(nm[1]) else -1))
        elif u.startswith(('attempt', 'goal!')):
            q = 0 if f'({nm[0]})' in tx else 1 if f'({nm[1]})' in tx else -1
            ruim |= q < 0
            sh.append((m, q))
    if ruim or not co or any(sum(c[2] == q for c in co) != x[z]['escanteios'] for q, z in ((0, 'c'), (1, 'f'))):
        continue
    d0 = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
    k = [(sim(nm[0], o[1]) + sim(nm[1], o[2]), o) for o in O[LG.get(lg, '')] if abs((o[0] - d0).total_seconds()) < 36 * 3600 and (o[3], o[4]) == (x['c']['gols'], x['f']['gols'])]
    od = max(k, key=lambda t: t[0])[1][5] if k and max(k, key=lambda t: t[0])[0] > 1 else None
    casados += od is not None
    g = (x['c']['min_gols'], x['f']['min_gols'])
    fo, ml = med(G, (lg, nm[0]), i, 0, 5) - med(G, (lg, nm[1]), i, 0, 5), mliga[lg]
    for T in range(20, 81, 5):
        d = sum(m <= T for m in g[0]) - sum(m <= T for m in g[1])
        if abs(d) > 2 or any(r <= T for r in red):
            continue
        for lado in (0, 1):
            s = d if lado == 0 else -d
            if s > 0:
                continue
            falta = [c for c in co if c[2] == lado and (c[0] == 2 and (c[1] > T or T == 45) or c[0] == 1 and c[1] > T)]
            ja = x['cf'[lado]]['escanteios'] - len(falta)
            ch = [sum(q == z and T - 10 < m <= T for m, q in sh) for z in (lado, 1 - lado)]
            a, b = (lg, nm[lado]), (lg, nm[1 - lado])
            R.append((i, T, len(falta), s, fo if lado == 0 else -fo, lado == 0, ch[0], ch[1], ja, math.log(med(C, a, i, ml, 10) / ml * med(S, b, i, ml, 10) / ml), math.log(ml / geral), od[0 if lado == 0 else 2] if od else 0))
ids = {j: n for n, j in enumerate(sorted({r[0] for r in R}))}
J = np.array([ids[r[0]] for r in R])
T, y, s, fo, casa, c1, c2, ja, per, lig, odd = (np.array([r[k] for r in R], float) for k in range(1, 12))
at = np.where((c1 >= 3) & (c2 <= 1), 1, np.where((c2 >= 3) & (c1 <= 1), -1, 0))
fav, emp = (odd > 1) & (odd <= 1.8), s == 0
print(len(ids), 'jogos conferidos;', casados, 'com a odd de antes;', len(set(J[fav])), 'com favorito empatando ou perdendo em algum momento')
um = np.ones(len(R))
simples = np.c_[um, np.log(97 - T), fo, casa, at > 0, at < 0]
rica = np.c_[simples, per, lig, np.log1p(c1), np.log1p(c2), np.log((ja + 1.5) / (T + 30))]


def fit(X, y):
    w = np.zeros(X.shape[1])
    w[0], w[1] = math.log(y.mean() + .01) - 3.7, 1
    for _ in range(40):
        m = np.exp(np.clip(X @ w, -8, 4))
        w += np.clip(np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .5, X.T @ (y - m)), -1, 1)
    return w


def disp(m, y):
    return float(np.clip((m ** 2).sum() / max(1e-9, ((y - m) ** 2 - m).sum()), 2, 60))


def cauda(mu, r):
    P, p = np.ones((len(mu), 10)), r / (r + mu)
    t = p ** r
    a = t.copy()
    for k in range(1, 10):
        P[:, k] = 1 - a
        t = t * (r + k - 1) / k * (1 - p)
        a = a + t
    return P


def prever(X):
    mu, r = np.zeros(len(y)), np.zeros(len(y))
    for g in (True, False):
        for q in range(5):
            tr, te = (emp == g) & (J % 5 != q), (emp == g) & (J % 5 == q)
            w = fit(X[tr], y[tr])
            mu[te], r[te] = np.exp(X[te] @ w), disp(np.exp(X[tr] @ w), y[tr])
    return mu, cauda(mu, r)


m1, P1 = prever(simples)
m2, P2 = prever(rica)
W = np.random.default_rng(1).multinomial(len(ids), np.ones(len(ids)) / len(ids), 400)
print('\nA) CANTOS QUE AINDA SAEM: real contra a nossa conta (jogos não vistos)')
for n, q in (('empatando, todos', emp), ('empatando, favorito (1.80)', emp & fav), ('  super favorito (1.40)', emp & fav & (odd <= 1.4)), ('  favorito 1.41 a 1.80', emp & fav & (odd > 1.4)), ('perdendo, todos', ~emp), ('perdendo, favorito', ~emp & fav),
             ('  super favorito', ~emp & fav & (odd <= 1.4)), ('  favorito 1.41 a 1.80 ', ~emp & fav & (odd > 1.4)), ('perdendo, não favorito', ~emp & (odd > 1.8))):
    a, b = np.bincount(J[q], y[q], len(ids)), np.bincount(J[q], m1[q], len(ids))
    p, z = P1[q][:, 1:].ravel(), (y[q][:, None] >= np.arange(1, 10)).ravel()
    print(f"  {n:28}{len(set(J[q])):4} jogos | {y[q].mean():.2f} cantos, {a.sum() / b.sum() - 1:+.0%} ±{np.nanstd((W @ a) / np.maximum(W @ b, 1e-9)):.0%} | " + ' | '.join(f"{p[c].mean():.0%} -> {z[c].mean():.0%}" for l in (.45, .55, .65) for c in [(p >= l) & (p < l + .1)] if c.sum()))


def apostas(P, h, sel, p_min=.55, ev_min=.05):
    out, visto = [], set()
    for k in np.lexsort((T, J)):
        ch = (J[k], T[k] >= 45)
        if not sel[k] or ch in visto:
            continue
        melhor = None
        for n in range(1, 10):
            o = 1 / (h[k, n] * 1.07)
            e = P[k, n] * o - 1
            if 1.57 <= o <= 3.5 and ev_min <= e <= .25 and P[k, n] >= p_min and abs(P[k, n] - h[k, n]) <= .15 and (not melhor or e > melhor[4]):
                melhor = (J[k], y[k] >= n, o, P[k, n], e)
        if melhor:
            visto.add(ch)
            out.append(melhor)
    return np.array(out, float).reshape(-1, 5)


def lin(n, b):
    if len(b) < 10:
        return print(f"  {n:36}{len(b):4} apostas (poucas)")
    l = np.where(b[:, 1] == 1, b[:, 2] - 1, -1)
    print(f"  {n:36}{len(b):4} apostas em {len(set(b[:, 0]))} jogos | {int(b[:, 1].sum())} greens x {int((1 - b[:, 1]).sum())} reds ({b[:, 1].mean():.0%}) | conta {b[:, 3].mean():.0%}, empata com {np.mean(1 / b[:, 2]):.0%} | retorno {l.mean():+.1%} ±{l.std() / math.sqrt(len(b)):.1%}")


print('\nB) GREENS x REDS com chance de 55%+, odd simulada de casa mais bem informada')
Pd = np.where(emp[:, None], P1, P1 - .05)
Pd[:, 0] = 1
lin('favorito empatando ou perdendo', apostas(Pd, P2, fav))
lin('  empatando', apostas(Pd, P2, fav & emp))
lin('  perdendo', apostas(Pd, P2, fav & ~emp))
lin('  perdendo, sem o desconto de 5', apostas(P1, P2, fav & ~emp))
lin('quem perde e não é favorito', apostas(Pd, P2, ~emp & (odd > 1.8) & (fo > 0)))
lin('empate, quem não é favorito', apostas(Pd, P2, emp & (odd > 1.8)))
print('\nC) SEM ESCOLHER PELO PREÇO (linhas com 55 a 70% de chance)')
for n, q0 in (('favorito empatando', fav & emp), ('favorito perdendo', fav & ~emp), ('empatando, todos', emp)):
    q = np.array([(J[k], y[k] >= n_, Pd[k, n_]) for k in np.where(q0)[0] for n_ in range(1, 10) if .55 <= Pd[k, n_] < .70], float)
    cl = np.bincount(q[:, 0].astype(int), q[:, 1] - q[:, 2])
    print(f"  {n:22}{len(set(q[:, 0])):4} jogos | previsto {q[:, 2].mean():.0%}, saiu {q[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(q):.0%}")
w = fit(simples[emp], y[emp])
print('\nEMPATA =', tuple(w.round(4)), 'dispersão', round(disp(np.exp(simples[emp] @ w), y[emp]), 1))
print('\nD) FAVORITO EMPATANDO com desconto na conta')
for dsc in (0, .05, .08):
    Pe = np.where(emp[:, None], P1 - dsc, P1 - .05)
    Pe[:, 0] = 1
    lin(f"desconto {dsc * 100:.0f} pontos", apostas(Pe, P2, fav & emp))
    lin('   super favorito', apostas(Pe, P2, fav & emp & (odd <= 1.4)))
    lin('   em pressão (4+ chutes em 10 min)', apostas(Pe, P2, fav & emp & (c1 >= 4)))
    lin('   3+ chutes em 10 min', apostas(Pe, P2, fav & emp & (c1 >= 3)))
    lin('   2º tempo', apostas(Pe, P2, fav & emp & (T >= 45)))
    lin('   1º tempo', apostas(Pe, P2, fav & emp & (T < 45)))
print('\nE) FAVORITO, cantos que faltam contra a conta, por pressão dele nos últimos 10 min')
for n, q in (('empatando, 0-1 chute', fav & emp & (c1 <= 1)), ('empatando, 2 chutes', fav & emp & (c1 == 2)), ('empatando, 3+ chutes', fav & emp & (c1 >= 3)), ('perdendo, 0-1 chute', fav & ~emp & (c1 <= 1)), ('perdendo, 2+ chutes', fav & ~emp & (c1 >= 2))):
    a, b = np.bincount(J[q], y[q], len(ids)), np.bincount(J[q], m1[q], len(ids))
    print(f"  {n:24}{len(set(J[q])):4} jogos | {a.sum() / b.sum() - 1:+.0%} ±{np.nanstd((W @ a) / np.maximum(W @ b, 1e-9)):.0%}")
print('\nF) IMPORTÂNCIA DO JOGO (tabela na data): título (até 6 pts do líder), vaga em copas (até 4 pts do corte) ou rebaixamento (na zona ou até 4 pts)')
VAGAS = {'eng.1': 6, 'eng.2': 6, 'sco.1': 4, 'ger.1': 6, 'ger.2': 3, 'ita.1': 6, 'esp.1': 7, 'fra.1': 6, 'ned.1': 6, 'bel.1': 6, 'por.1': 5, 'tur.1': 4}
porliga = collections.defaultdict(list)
for i, (lg, x) in A.items():
    if lg in VAGAS:
        porliga[lg].append((x['inicio'], i, x['c']['time'], x['f']['time'], x['c']['gols'], x['f']['gols']))
IMP = {}
for lg, js in porliga.items():
    pts, n = collections.Counter(), collections.Counter()
    times = {t for j in js for t in j[2:4]}
    for ini, i, a, b, ga, gb in sorted(js):
        if min(n[a], n[b]) >= 5:
            tab = sorted((pts[t] for t in times), reverse=True)
            for t in (a, b):
                p = pts[t]
                titulo, vaga, queda = tab[0] - p <= 6, tab[VAGAS[lg] - 1] - p <= 4 and p - tab[VAGAS[lg]] <= 3, p - tab[-3] <= 4
                IMP[i, t] = 'titulo' if titulo else 'queda' if queda else 'vaga' if vaga else 'nada'
        pts[a] += 3 * (ga > gb) + (ga == gb)
        pts[b] += 3 * (gb > ga) + (ga == gb)
        n[a] += 1
        n[b] += 1
imp = np.array([IMP.get((r[0], A[r[0]][1]['cf'[0 if r[5] else 1]]['time']), '') for r in R])
tem = imp != ''


def linha(n, q):
    if len(set(J[q])) < 8:
        return print(f"  {n:44}{len(set(J[q])):4} jogos (poucos)")
    a, b = np.bincount(J[q], y[q], len(ids)), np.bincount(J[q], m1[q], len(ids))
    v = np.array([(J[k], y[k] >= n_, Pd[k, n_]) for k in np.where(q)[0] for n_ in range(1, 10) if .55 <= Pd[k, n_] < .70] or [(0, 0, 0)], float)
    print(f"  {n:44}{len(set(J[q])):4} jogos | cantos {a.sum() / b.sum() - 1:+.0%} ±{np.nanstd((W @ a) / np.maximum(W @ b, 1e-9)):.0%} | 55 a 70%: previsto {v[:, 2].mean():.0%}, saiu {v[:, 1].mean():.0%}")


for nome, q in (('todos, sem vencer', tem), ('todos, perdendo', tem & ~emp), ('favorito, sem vencer', tem & fav), ('favorito, perdendo', tem & fav & ~emp), ('favorito, empatando', tem & fav & emp)):
    linha(nome + ': disputa algo', q & (imp != 'nada'))
    linha(nome + ': não disputa nada', q & (imp == 'nada'))
for k, n in (('titulo', 'título'), ('vaga', 'vaga em copas'), ('queda', 'rebaixamento')):
    linha('todos, sem vencer: ' + n, tem & (imp == k))
    linha('favorito, sem vencer: ' + n, tem & fav & (imp == k))
lin('favorito PERDENDO e disputando algo', apostas(Pd, P2, tem & fav & ~emp & (imp != 'nada'), ev_min=.02))
lin('favorito EMPATANDO e disputando algo', apostas(Pd, P2, tem & fav & emp & (imp != 'nada')))
lin('todos PERDENDO e disputando algo', apostas(Pd, P2, tem & ~emp & (imp != 'nada')))
lin('todos PERDENDO sem disputar nada', apostas(Pd, P2, tem & ~emp & (imp == 'nada')))
print('\nG) QUALQUER TIME PERDENDO por 1 ou 2, com 5 pontos de desconto e chance de 55%+')
per_ = ~emp
for n, q in (('todos', per_), ('mais forte (força > 0)', per_ & (fo > 0)), ('mais fraco (força <= 0)', per_ & (fo <= 0)), ('bem mais fraco (<= -0.6)', per_ & (fo <= -.6)), ('1º tempo', per_ & (T < 45)), ('2º tempo', per_ & (T >= 45))):
    lin(n, apostas(Pd, P2, q))
    v = np.array([(J[k], y[k] >= n_, Pd[k, n_]) for k in np.where(q)[0] for n_ in range(1, 10) if .55 <= Pd[k, n_] < .70], float)
    cl = np.bincount(v[:, 0].astype(int), v[:, 1] - v[:, 2])
    print(f"      sem escolher pelo preço: {len(set(v[:, 0]))} jogos, previsto {v[:, 2].mean():.0%}, saiu {v[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(v):.0%}")

print('\nH) FORÇA PELA ODD DE ANTES no lugar do saldo de gols (só quem perde; jogos não vistos)')
h = ~emp & (odd > 1)
lo = np.log(np.maximum(odd, 1.01))
MOD = {'saldo de gols (hoje)': np.c_[um, np.log(97 - T), fo, casa, at > 0, at < 0], 'odd de antes': np.c_[um, np.log(97 - T), lo, casa, at > 0, at < 0], 'as duas': np.c_[um, np.log(97 - T), lo, casa, at > 0, at < 0, fo]}
PH = {}
for n, X in MOD.items():
    mu, r = np.ones(len(y)), np.full(len(y), 8.)
    for q in range(5):
        tr, te = h & (J % 5 != q), h & (J % 5 == q)
        w = fit(X[tr], y[tr])
        mu[te], r[te] = np.exp(X[te] @ w), disp(np.exp(X[tr] @ w), y[tr])
    PH[n] = mu, cauda(mu, r)
    w = fit(X[h], y[h])
    print(f"  {n:22} pesos {w.round(4)} dispersão {disp(np.exp(X[h] @ w), y[h]):.1f} | jogos {len(set(J[h]))}")
base = PH['saldo de gols (hoje)'][0]
for n in ('odd de antes', 'as duas'):
    g = np.bincount(J[h], (y * np.log(PH[n][0]) - PH[n][0] - y * np.log(base) + base)[h], len(ids))
    b = (W @ g) / h.sum() * 1000
    print(f"  ganho de '{n}' por 1000 momentos: {g.sum() / h.sum() * 1000:+.1f} ±{b.std():.1f}")
FX = (('favorito (até 1.80)', odd <= 1.8), ('1.81 a 2.50', (odd > 1.8) & (odd <= 2.5)), ('2.51 a 3.50', (odd > 2.5) & (odd <= 3.5)), ('3.51 a 5.00', (odd > 3.5) & (odd <= 5)), ('acima de 5.00', odd > 5),
      ('odd 3.50+ mas força parecida (> -0,3)', (odd > 3.5) & (fo > -.3)), ('odd até 2.00 mas força parecida (< 0,3)', (odd <= 2) & (fo < .3)))
for n in PH:
    mu, P = PH[n]
    P = P - .05
    print('  --', n)
    for f, q0 in FX:
        q = h & q0
        a, b = np.bincount(J[q], y[q], len(ids)), np.bincount(J[q], mu[q], len(ids))
        v = np.array([(J[k], y[k] >= n_, P[k, n_]) for k in np.where(q)[0] for n_ in range(1, 10) if .55 <= P[k, n_] < .75] or [(0, 0, 0)], float)
        cl = np.bincount(v[:, 0].astype(int), v[:, 1] - v[:, 2])
        print(f"    {f:42}{len(set(J[q])):4} jogos | cantos real/conta {a.sum() / b.sum():.2f} ±{np.nanstd((W @ a) / np.maximum(W @ b, 1e-9)):.2f} | 55 a 75%: previsto {v[:, 2].mean():.0%}, saiu {v[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(v):.0%}")
