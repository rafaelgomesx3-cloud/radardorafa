"""Gols no fim, campeonato por campeonato: algum tem mais gol tarde do que a odd de antes do jogo já previa? E a conta de mais 3 vale nas odds altas?
Uso: python backtest/gols_no_fim.py <pasta football-data> <pasta futebol/jogos>"""
import collections, csv, glob, io, json, math, re, sys
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
import numpy as np
LG = {'eng.1':'E0','eng.2':'E1','sco.1':'SC0','ger.1':'D1','ger.2':'D2','ita.1':'I1','esp.1':'SP1','fra.1':'F1','ned.1':'N1','bel.1':'B1','por.1':'P1','tur.1':'T1'}
O = collections.defaultdict(list); share = []
for f in glob.glob(sys.argv[1] + '/*.csv'):
    m = re.fullmatch(r'(\d{4})_([A-Z]+\d?)', Path(f).stem)
    if not m: continue
    if m[1] in ('2324', '2425', '2526'):  # 3 temporadas fechadas: gols depois do intervalo, para saber se a atual está acima do normal
        for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
            try:
                a, b = next((1/float(r[a]), 1/float(r[b])) for a, b in (('P>2.5','P<2.5'),('Avg>2.5','Avg<2.5'),('B365>2.5','B365<2.5')) if r.get(a) and r.get(b)); h = int(r['HTHG']) - int(r['HTAG'])
                if .2 < a / (a + b) < .92 and abs(h) <= 2: share.append((a / (a + b), int(r['FTHG']) + int(r['FTAG']) - int(r['HTHG']) - int(r['HTAG'])))
            except (StopIteration, KeyError, ValueError, ZeroDivisionError): pass
    if m[1] != '2627': continue
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try: d = datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'); p = next((1/float(r[a])) / (1/float(r[a]) + 1/float(r[b])) for a, b in (('P>2.5','P<2.5'),('Avg>2.5','Avg<2.5'),('B365>2.5','B365<2.5')) if r.get(a) and r.get(b)); .2 < p < .92 and O[m[2]].append((d, r['HomeTeam'], r['AwayTeam'], int(r['FTHG']), int(r['FTAG']), p))
        except (StopIteration, KeyError, ValueError, ZeroDivisionError): pass
sim = lambda a, b: SequenceMatcher(None, a.lower(), b.lower()).ratio() + (a.lower().split()[0][:4] == b.lower().split()[0][:4])
G = []; tot = 0
for f in glob.glob(sys.argv[2] + '/*.json'):
    lg = Path(f).stem[:-5]
    if lg not in LG: continue
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        c, z = x['c'], x['f']
        if len(c['min_gols']) != c['gols'] or len(z['min_gols']) != z['gols']: continue
        tot += 1; d = datetime.fromisoformat(x['inicio'].replace('Z', '+00:00')).replace(tzinfo=None)
        k = [(sim(c['time'], o[1]) + sim(z['time'], o[2]), o) for o in O[LG[lg]] if abs((o[0] - d).total_seconds()) < 36 * 3600 and (o[3], o[4]) == (c['gols'], z['gols'])]
        if k and max(k, key=lambda t: t[0])[0] > 1.0: G.append((lg, max(k, key=lambda t: t[0])[1][5], c, z))
print(f"{len(G)} de {tot} jogos da temporada casados com a odd de antes do jogo")

T0 = []  # todos os campeonatos, com ou sem odd
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        c, z = x['c'], x['f']
        if len(c['min_gols']) == c['gols'] and len(z['min_gols']) == z['gols']: T0.append((Path(f).stem[:-5], x['inicio'], sorted(c['min_gols'] + z['min_gols'])))
rng = np.random.default_rng(1); por = collections.defaultdict(list); [por[l].append(g) for l, _, g in T0]
tot = np.concatenate([g for _, _, g in T0]); med = [np.mean(tot > m) for m in (60, 75, 85)]
print(f"\n1) PARTE DOS GOLS QUE SAI TARDE ({len(T0)} jogos, {len(tot)} gols). Média: depois dos 60' {med[0]:.0%}, dos 75' {med[1]:.0%}, dos 85' (com acréscimos) {med[2]:.0%}")
z = []
for l, gs in sorted(por.items(), key=lambda t: -np.mean(np.concatenate(t[1]) > 75) if len(t[1]) >= 80 else 0):
    if len(gs) < 80: continue
    g = np.concatenate(gs); p = [np.mean(g > m) for m in (60, 75, 85)]; e = math.sqrt(med[1] * (1 - med[1]) / len(g)); z.append((p[1] - med[1]) / e)
    print(f"  {l:18}{len(gs):4} jogos, {len(g) / len(gs):.2f} gols/jogo | 60'+ {p[0]:.0%} | 75'+ {p[1]:.0%}±{e:.0%} | 85'+ {p[2]:.0%} | jogos com gol depois dos 75': {np.mean([max(a, default=0) > 75 for a in gs]):.0%}, dos 85': {np.mean([max(a, default=0) > 85 for a in gs]):.0%}")
print(f"  espalhamento entre campeonatos: {np.std(z):.2f} (1,00 = só acaso; {len(z)} campeonatos)")
a, b = [], []
for l, gs in por.items():
    if len(gs) >= 120: g1, g2 = np.concatenate(gs[::2]), np.concatenate(gs[1::2]); a.append(np.mean(g1 > 75)); b.append(np.mean(g2 > 75))
print(f"  metade dos jogos prevê a outra metade? correlação {np.corrcoef(a, b)[0, 1]:+.2f} ({len(a)} campeonatos)")
R = []
for n, (l, po, c, z_) in enumerate(G):
    for T in range(20, 81, 5):
        a, b = sum(m <= T for m in c['min_gols']), sum(m <= T for m in z_['min_gols'])
        if abs(a - b) <= 2: R.append((n, l, T, po, c['gols'] + z_['gols'] - a - b))
J, T, po, y = (np.array([r[k] for r in R], float) for k in (0, 2, 3, 4)); lig = np.array([r[1] for r in R]); J = J.astype(int); N = J.max() + 1
X = np.c_[np.ones(len(R)), np.log(97 - T), np.log(po / (1 - po))]
def fit(X, y):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean())
    for _ in range(30): m = np.exp(X @ w); w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .01, X.T @ (y - m))
    return w
e = np.zeros(len(R))
for q in range(5): t = J % 5 == q; e[t] = np.exp(X[t] @ fit(X[~t], y[~t]))
W = rng.multinomial(N, np.ones(N) / N, 400); raz = lambda q: (lambda a, b: f"{a.sum() / b.sum() - 1:+4.0%}±{np.std((W @ a) / (W @ b)):.0%}")(np.bincount(J[q], y[q], N), np.bincount(J[q], e[q], N))
print("\n2) CONTRA A ODD DE ANTES DO JOGO (até 2 de diferença): gols que faltam, real/previsto pela conta única")
for l in sorted(set(lig), key=lambda l: -y[(lig == l) & (T >= 60)].sum() / e[(lig == l) & (T >= 60)].sum()):
    q = lig == l; print(f"  {l:8}{len(set(J[q])):4} jogos | dos 20 aos 40' {raz(q & (T <= 40))} | dos 45 aos 60' {raz(q & (T >= 45) & (T <= 60))} | dos 65 aos 80' {raz(q & (T >= 65))} | sai +1 aos 75': {np.mean(y[q & (T == 75)] >= 1):.0%}, aos 80': {np.mean(y[q & (T == 80)] >= 1):.0%}")
ing = np.char.startswith(lig, 'eng'); print(f"  INGLATERRA (1+2) | 45 a 60' {raz(ing & (T >= 45) & (T <= 60))} | 65 a 80' {raz(ing & (T >= 65))}\n  TODOS | " + ' | '.join(f"{t:.0f}' {raz(T == t)}" for t in (20, 40, 60, 70, 75, 80)))
pq = lambda mu, k: 1 - sum(np.exp(-mu) * mu ** i / math.factorial(i) for i in range(k)); p3 = pq(e * .9771, 3); q0 = (T <= 60)
print("\n3) A CONTA DE MAIS 3 NAS ODDS ALTAS (20 a 60', jogos de 58% ou mais): odd justa -> previsto x saiu")
for a, b in ((1.5, 2.5), (2.5, 3.5), (3.5, 4.5), (4.5, 6), (6, 8), (8, 15)):
    q = q0 & (po >= .58) & (1 / p3 >= a) & (1 / p3 < b); n = len(set(J[q])); v = np.mean(y[q] >= 3); print(f"  {a:.1f} a {b:.1f}: {n:4} jogos | {p3[q].mean():.1%} x {v:.1%} (±{math.sqrt(v * (1 - v) / n):.1%})")
