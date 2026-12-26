"""Quem perde por 2 se joga para o ataque? Chutes, cantos e gols até o fim, por diferença no placar (3 gols fica fora). Narração da ESPN.
Uso: python backtest/dois_gols_atras.py <pasta de narrações> <pasta futebol/jogos>
esperado = minuto, ataque e defesa dos dois times, mando e liga, SEM olhar o placar (cada jogo previsto sem ele próprio)."""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
A = {}; F = collections.defaultdict(list); L = collections.defaultdict(list)
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        lg = Path(f).stem[:-5]; a, b = x['c']['gols'], x['f']['gols']; A[x['id']] = (lg, x); F[lg, x['c']['time']].append((x['id'], a, b)); F[lg, x['f']['time']].append((x['id'], b, a)); L[lg].append(a + b)
R = []
for f in sorted(glob.glob(sys.argv[1] + '/*.json')):
    i = Path(f).stem
    if i not in A: continue
    lg, n = json.loads(Path(f).read_text(encoding='utf-8')); x = A[i][1]; nm = (x['c']['time'], x['f']['time']); co, sh, red = [], [], []
    for t, p, tp, tx in n:
        m = re.match(r'(\d+)', t)
        if not m or p not in (1, 2): continue
        m = int(m.group(1)); u = tx.lower()
        if 'red card' in (tp + ' ' + u).lower(): red.append(m)
        if u.startswith('corner,'): co.append((p, m, 0 if tx[8:].startswith(nm[0]) else 1 if tx[8:].startswith(nm[1]) else -1))
        elif u.startswith(('attempt', 'goal!')): sh.append((p, m, 0 if f'({nm[0]})' in tx else 1 if f'({nm[1]})' in tx else -1))
    g = (x['c']['min_gols'], x['f']['min_gols'])
    if len(sh) < 8 or len(co) < 2 or len(g[0]) != x['c']['gols'] or len(g[1]) != x['f']['gols']: continue
    # só jogo com todo lance no time certo: nome que não casa jogaria os lances para o lado errado
    if any(c[2] < 0 for c in co + sh) or x['c'].get('escanteios') is None or x['f'].get('escanteios') is None: continue
    if abs(sum(c[2] == 0 for c in co) - x['c']['escanteios']) + abs(sum(c[2] == 1 for c in co) - x['f']['escanteios']) > 1: continue
    v = lambda k, j, q=5: (sum(z[j] for z in F[lg, nm[k]] if z[0] != i) + q * 1.4) / (sum(z[0] != i for z in F[lg, nm[k]]) + q)
    for T in (30, 45, 50, 55, 60, 65, 70, 75, 80):
        d = sum(m <= T for m in g[0]) - sum(m <= T for m in g[1])
        if abs(d) > 2 or any(q <= T for q in red): continue
        fut = lambda c: c[0] == 2 and (c[1] > T or T == 45) or c[0] == 1 and T < 45 and c[1] > T
        rec = [sum(c[2] == k and T - 10 < c[1] <= T for c in sh) for k in (0, 1)]
        for k in (0, 1):  # uma linha por time
            o = 1 - k; R.append(dict(i=i, T=T, d=d if k == 0 else -d, casa=k == 0, a=math.log(v(k, 1)), df=math.log(v(o, 2)), a2=math.log(v(o, 1)), df2=math.log(v(k, 2)), lg=math.log(np.mean(L[lg]) / 2.8),
                s=sum(c[2] == k and fut(c) for c in sh), c=sum(c[2] == k and fut(c) for c in co), g=sum(m > T for m in g[k]), rec=rec[k], rec2=rec[o]))
X = np.array([[1, math.log(97 - r['T']), r['casa'], r['a'], r['df'], r['a2'], r['df2'], r['lg']] for r in R], float); num = {k: n for n, k in enumerate(sorted({r['i'] for r in R}))}; J = np.array([num[r['i']] for r in R]); fold = J % 5
def fit(X, y):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean())
    for _ in range(40): m = np.exp(np.clip(X @ w, -8, 5)); w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .1, X.T @ (y - m))
    return w
Y, E = {k: np.array([r[k] for r in R], float) for k in 'scg'}, {}
for k, y in Y.items():
    E[k] = np.zeros(len(y))
    for q in range(5): E[k][fold == q] = np.exp(X[fold == q] @ fit(X[fold != q], y[fold != q]))
D, T, rec, rec2 = (np.array([r[k] for r in R]) for k in ('d', 'T', 'rec', 'rec2')); fo = np.array([r['a'] - r['df2'] - r['a2'] + r['df'] for r in R])
rng = np.random.default_rng(1); W = rng.multinomial(len(num), np.ones(len(num)) / len(num), 400)
def raz(k, q):
    a, b = np.bincount(J[q], Y[k][q], len(num)), np.bincount(J[q], E[k][q], len(num)); return f"{a.sum() / b.sum() - 1:+4.0%}±{np.nanstd((W @ a) / np.maximum(W @ b, 1e-9)):.0%}"
print(len(num), 'jogos. Do momento até o fim, real contra esperado (± do acaso)')
def bloco(tit, c):
    print('\n' + tit); print(f"  {'diferença':10}{'jogos':>6} | QUEM PERDE: chutes, cantos, gols     | QUEM GANHA: chutes, cantos, gols     | gols no jogo | sai +1 gol (esp.)")
    for d in (1, 2):
        p, w = (D == -d) & c, (D == d) & c_(c)
        o = p | w; key = lambda q: {(j, t): (y, e) for j, t, y, e in zip(J[q], T[q], Y['g'][q], E['g'][q])}
        a, b = key(p), key(w); z = [(a[k][0] + b[k][0] > 0, 1 - math.exp(-a[k][1] - b[k][1])) for k in a if k in b]
        print(f"  {d} gol(s)  {len(set(J[p])):6} | {raz('s', p):9} {raz('c', p):9} {raz('g', p):10}     | {raz('s', w):9} {raz('c', w):9} {raz('g', w):10}     | {raz('g', o):10}   | {np.mean([t[0] for t in z]):.0%} ({np.mean([t[1] for t in z]):.0%})")
par = np.arange(len(R)) ^ 1  # a outra linha do mesmo momento (casa e fora são gravadas em sequência)
c_ = lambda c: c[par]
um = np.ones(len(R), bool)
bloco('TODOS OS MOMENTOS (30 a 80 min)', um); bloco('INTERVALO', T == 45); bloco('50 a 65 min', (T >= 50) & (T <= 65)); bloco('70 a 80 min', T >= 70)
bloco('quem perde é o mais FORTE', fo > .35); bloco('quem perde é PARELHO', abs(fo) <= .35); bloco('quem perde é o mais FRACO', fo < -.35)
bloco('quem perde JÁ se jogou: 3+ chutes nos 10 min', (rec >= 3)); bloco('quem perde se jogou e quem ganha contra-ataca (3+ e 2+)', (rec >= 3) & (rec2 >= 2)); bloco('quem perde NÃO reagiu: 0-1 chute', rec <= 1)
