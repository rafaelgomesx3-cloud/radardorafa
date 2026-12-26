"""Mais 3 gols (e mais 2) com o jogo rolando, dos 20 aos 60 min, até 2 de diferença, pela chance de Over 2.5 antes do jogo e pelo ataque de agora.
Uso: python backtest/mais3_ao_vivo.py <pasta football-data> <pasta futebol/jogos> <pasta de narrações>"""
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
        if k and max(k, key=lambda t: t[0])[0] > 1.0: G.append((x['id'], max(k, key=lambda t: t[0])[1][5], c, z))
print(f"{len(G)} de {tot} jogos da temporada casados com a odd de antes do jogo")
S = {}
for x in G:
    p = Path(sys.argv[3]) / f"{x[0]}.json"
    if not p.exists(): continue
    s, red, ok = [], [], True
    for t, per, tp, tx in json.loads(p.read_text(encoding='utf-8'))[1]:
        m = re.match(r'(\d+)', t); u = tx.lower()
        if not m or per not in (1, 2): continue
        if 'red card' in (tp + ' ' + u).lower(): red.append(int(m[1]))
        if u.startswith(('attempt', 'goal!')):
            l = 0 if f"({x[2]['time']})" in tx else 1 if f"({x[3]['time']})" in tx else -1; ok &= l >= 0; s.append((int(m[1]), l, u.startswith(('goal!', 'attempt saved'))))
    if ok and len(s) >= 8: S[x[0]] = (s, red)
R = []
for i, po, c, z in G:
    for T in range(20, 61, 5):
        a, b = sum(m <= T for m in c['min_gols']), sum(m <= T for m in z['min_gols'])
        if abs(a - b) > 2: continue
        s, red = S.get(i, (None, [])); 
        if any(r <= T for r in red): continue
        w = [k for k in s if T - 10 < k[0] <= T] if s else None
        R.append(dict(i=i, T=T, po=po, ja=a + b, d=abs(a - b), y=c['gols'] + z['gols'] - a - b, ch=len(w) if w is not None else None, sg=sum(k[2] for k in w) if w is not None else None, mn=min(sum(k[1] == 0 for k in w), sum(k[1] == 1 for k in w)) if w is not None else None))
ids = {j: n for n, j in enumerate(sorted({r['i'] for r in R}))}; J = np.array([ids[r['i']] for r in R]); T, po, y, ja, d = (np.array([r[k] for r in R], float) for k in ('T', 'po', 'y', 'ja', 'd'))
X = np.c_[np.ones(len(R)), np.log(97 - T), np.log(po / (1 - po))]; e = np.zeros(len(R))
def fit(X, y):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean())
    for _ in range(30): m = np.exp(X @ w); w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .01, X.T @ (y - m))
    return w
for q in range(5): t = J % 5 == q; e[t] = np.exp(X[t] @ fit(X[~t], y[~t]))
print('conta: gols que faltam = exp(', np.round(fit(X, y), 3), '· [1, ln(97-min), logit da chance de Over 2.5])')
w_ = fit(X, y); h = np.array(share); eh = np.exp(np.c_[np.ones(len(h)), np.full(len(h), math.log(97 - 45)), np.log(h[:, 0] / (1 - h[:, 0]))] @ w_); fator = h[:, 1].sum() / eh.sum()
print(f"3 temporadas fechadas ({len(h)} jogos): depois do intervalo saem {fator:.2f} dos gols que a conta desta temporada daria")
pq = lambda mu, k: 1 - sum(np.exp(-mu) * mu ** i / math.factorial(i) for i in range(k))
p2, p3 = pq(e, 2), pq(e, 3); err = lambda v, q: math.sqrt(v * (1 - v) / max(1, len(set(J[q]))))
F = [('menos de 52%', po < .52), ('52 a 58%', (po >= .52) & (po < .58)), ('58 a 65%', (po >= .58) & (po < .65)), ('65% ou mais', po >= .65)]
print('\nMAIS 3 GOLS por minuto e chance de Over 2.5 antes do jogo: saiu (conta) -> odd justa pela conta')
for n, c in F:
    print(f"  {n:13}{len(set(J[c])):4} jogos | " + ' | '.join(f"{t:.0f}' {np.mean(y[q] >= 3):.0%}±{err(np.mean(y[q] >= 3), q):.0%} ({p3[q].mean():.0%}) {1 / p3[q].mean():.2f}" for t in (20, 30, 40, 50, 60) for q in [c & (T == t)]))
print('MAIS 2 GOLS')
for n, c in F: print(f"  {n:13}{len(set(J[c])):4} jogos | " + ' | '.join(f"{t:.0f}' {np.mean(y[q] >= 2):.0%} ({p2[q].mean():.0%}) {1 / p2[q].mean():.2f}" for t in (20, 30, 40, 50, 60) for q in [c & (T == t)]))
print('\nCONTEXTO dos 20 aos 60: gols que faltam real/esperado | +3 saiu (conta)')
rng = np.random.default_rng(1); W = rng.multinomial(len(ids), np.ones(len(ids)) / len(ids), 400)
def lin(n, q):
    a, b = np.bincount(J[q], y[q], len(ids)), np.bincount(J[q], e[q], len(ids)); print(f"  {n:38}{len(set(J[q])):5} jogos | {a.sum() / b.sum() - 1:+4.0%}±{np.std((W @ a) / (W @ b)):.0%} | {np.mean(y[q] >= 3):.0%} ({p3[q].mean():.0%})")
for k in (0, 1, 2, 3): lin(f"{k}{'+' if k == 3 else ''} gol(s) no jogo", (ja == k) if k < 3 else ja >= 3)
for k in (0, 1, 2): lin(f"diferença de {k}", d == k)
tem = np.array([r['ch'] is not None for r in R]); v = lambda k: np.array([-1 if r[k] is None else r[k] for r in R]); ch, sg, mn = v('ch'), v('sg'), v('mn')
lin('0-1 chute em 10 min (os dois somados)', tem & (ch <= 1)); lin('2-3 chutes', tem & (ch >= 2) & (ch <= 3)); lin('4+ chutes', ch >= 4); lin('6+ chutes', ch >= 6); lin('2+ no gol', sg >= 2); lin('os dois atacam (2+ cada)', mn >= 2)
b = po >= .58; lin('58%+ e 4+ chutes', b & (ch >= 4)); lin('58%+ e 2+ no gol', b & (sg >= 2)); lin('58%+ e 2+ gols já no jogo', b & (ja >= 2)); lin('58%+, 2+ gols até os 30 min', b & (ja >= 2) & (T <= 30)); lin('65%+ e 4+ chutes', (po >= .65) & (ch >= 4))

print('\nODD MÍNIMA DE VALOR, já com o desconto das temporadas normais e 6% de folga: chance -> odd mínima')
for k in (3, 2):
    print(f' mais {k}:'); print('   Over 2.5 antes | ' + ' | '.join(f"{t:>9}'" for t in range(20, 61, 5)))
    for o in (.55, .60, .65, .70, .75):
        mu = [math.exp(w_ @ [1, math.log(97 - t), math.log(o / (1 - o))]) * fator for t in range(20, 61, 5)]; P = [float(pq(np.array(m), k)) for m in mu]
        print(f"   {o:13.0%} | " + ' | '.join(f"{a:4.0%} {1.06 / a:5.2f}" for a in P))
print('w', w_.round(4), 'fator', round(fator, 4), 'intercepto final', round(w_[0] + math.log(fator), 4))
