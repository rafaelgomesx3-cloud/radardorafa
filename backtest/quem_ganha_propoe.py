"""Quem ganha por 1 ou 2 segue atacando e quem perde se abre: sai mais gol ou canto? De quem? Narração da ESPN.
Uso: python backtest/quem_ganha_propoe.py <pasta de narrações> <pasta futebol/jogos>
esperado = minuto, força dos times, mando, diferença e médias da liga (cada jogo previsto sem ele próprio), sem olhar quem ataca."""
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
    if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None: continue
    for t, p, tp, tx in n:
        m = re.match(r'(\d+)', t)
        if not m or p not in (1, 2): continue
        m = int(m.group(1)); u = tx.lower()
        if 'red card' in (tp + ' ' + u).lower(): red.append(m)
        if u.startswith('corner,'): co.append((p, m, 0 if tx[8:].startswith(nm[0]) else 1 if tx[8:].startswith(nm[1]) else -1))
        elif u.startswith(('attempt', 'goal!')): sh.append((m, 0 if f'({nm[0]})' in tx else 1 if f'({nm[1]})' in tx else -1, u.startswith(('goal!', 'attempt saved'))))
    if not sh or not co or any(z[1] < 0 for z in sh) or abs(sum(c[2] == 0 for c in co) - x['c']['escanteios']) + abs(sum(c[2] == 1 for c in co) - x['f']['escanteios']) > 1: continue
    g = (x['c']['min_gols'], x['f']['min_gols'])
    if len(g[0]) != x['c']['gols'] or len(g[1]) != x['f']['gols']: continue
    v = lambda k, j, q: (sum(z[j] for z in F[lg, nm[k]] if z[0] != i) + q * 1.4) / (sum(z[0] != i for z in F[lg, nm[k]]) + q)
    for T in range(30, 81, 5):
        if T == 45: continue
        d = sum(m <= T for m in g[0]) - sum(m <= T for m in g[1])
        if not 1 <= abs(d) <= 2 or any(q <= T for q in red): continue
        w = 0 if d > 0 else 1; l = 1 - w; fut = lambda c: c[0] == 2 and c[1] > T or c[0] == 1 and c[1] > T
        J = [s for s in sh if T - 10 < s[0] <= T and not any(s[0] == m for m in g[s[1]])]  # o próprio gol não conta como pressão
        R.append(dict(i=i, T=T, d2=abs(d) == 2, casa=w == 0, aw=math.log(v(w, 1, 5) * v(l, 2, 5)), al=math.log(v(l, 1, 5) * v(w, 2, 5)), fo=(v(w, 1, 5) - v(w, 2, 5)) - (v(l, 1, 5) - v(l, 2, 5)),
            lg=math.log(np.mean(L[lg]) / 2.8), cw=sum(s[1] == w for s in J), cl=sum(s[1] == l for s in J),
            gw=sum(m > T for m in g[w]), gl=sum(m > T for m in g[l]), kw=sum(c[2] == w and fut(c) for c in co), kl=sum(c[2] == l and fut(c) for c in co)))
X = np.array([[1, math.log(97 - r['T']), r['d2'], r['casa'], r['aw'], r['al'], r['fo'], r['lg']] for r in R], float)
ids = sorted({r['i'] for r in R}); num = {k: n for n, k in enumerate(ids)}; J = np.array([num[r['i']] for r in R]); fold = J % 5
def fit(X, y):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean())
    for _ in range(40): m = np.exp(np.clip(X @ w, -8, 5)); w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .1, X.T @ (y - m))
    return w
Y = {k: np.array([r[k] for r in R], float) for k in ('gw', 'gl', 'kw', 'kl')}; Y['g'] = Y['gw'] + Y['gl']; E = {}
for k, y in Y.items():
    E[k] = np.zeros(len(y))
    for q in range(5): E[k][fold == q] = np.exp(X[fold == q] @ fit(X[fold != q], y[fold != q]))
rng = np.random.default_rng(1); W = rng.multinomial(len(ids), np.ones(len(ids)) / len(ids), 400)
def raz(k, q):
    a, b = np.bincount(J[q], Y[k][q], len(ids)), np.bincount(J[q], E[k][q], len(ids)); return f"{Y[k][q].sum() / E[k][q].sum() - 1:+4.0%}±{np.std((W @ a) / (W @ b)):.0%}"
V = {k: np.array([r[k] for r in R]) for k in ('T', 'cw', 'cl', 'fo', 'd2')}
print(len(ids), 'jogos;', len(R), 'momentos. Real contra esperado (± do acaso). Chutes nos 10 min anteriores')
print(f"{'situação':42}{'jogos':>6} | gols no jogo | de quem ganha | de quem perde | cantos: quem ganha | quem perde | sai +1 gol")
def lin(n, q): print(f"{n:42}{len(set(J[q])):6} | {raz('g', q):12} | {raz('gw', q):13} | {raz('gl', q):13} | {raz('kw', q):18} | {raz('kl', q):10} | {np.mean(Y['g'][q] > 0):.0%} (esp. {np.mean(1 - np.exp(-E['g'][q])):.0%})")
so_w, so_l, dois, nada = (V['cw'] >= 3) & (V['cl'] <= 1), (V['cl'] >= 3) & (V['cw'] <= 1), (V['cw'] >= 2) & (V['cl'] >= 2), (V['cw'] <= 1) & (V['cl'] <= 1)
for n, q in (('só quem GANHA ataca (3+ x 0-1)', so_w), ('só quem PERDE ataca (3+ x 0-1)', so_l), ('os dois atacam (2+ x 2+)', dois), ('ninguém ataca (0-1 x 0-1)', nada)):
    lin(n, q); lin('   até 65 min', q & (V['T'] <= 65)); lin('   70 a 80 min', q & (V['T'] >= 70))
lin('ganha e ataca (3+): é o mais forte', (V['cw'] >= 3) & (V['fo'] > .6)); lin('ganha e ataca (3+): parelho', (V['cw'] >= 3) & (abs(V['fo']) <= .6)); lin('ganha e ataca (3+): é o mais fraco', (V['cw'] >= 3) & (V['fo'] < -.6))
lin('ganha por 1 e ataca (3+)', (V['cw'] >= 3) & ~V['d2']); lin('ganha por 2 e ataca (3+)', (V['cw'] >= 3) & V['d2']); lin('ganha e ataca MUITO (4+)', V['cw'] >= 4)
t = lambda n, k, q: print(f"  {n}: {Y[k][q].sum() / (Y[k][q].sum() + Y[k + 'x'][q].sum()):.0%}", end=' |'); Y['gwx'], Y['kwx'] = Y['gl'], Y['kl']
print('\nparte de quem GANHA nos gols que ainda saem:', end=''); [t(n, 'gw', q) for n, q in (('só ele ataca', so_w), ('só o outro ataca', so_l), ('os dois', dois), ('ninguém', nada))]
print('\nparte de quem GANHA nos cantos que ainda saem:', end=''); [t(n, 'kw', q) for n, q in (('só ele ataca', so_w), ('só o outro ataca', so_l), ('os dois', dois), ('ninguém', nada))]; print()

# ---- a conta de cantos por time com o ataque dos últimos 10 min, ajustada nos jogos mais antigos e conferida nos mais novos
print('\nCANTOS POR TIME: conta ajustada em 60% dos jogos (mais antigos) e testada no resto')
data = np.array([A[r['i']][1]['inicio'] for r in R]); corte = sorted(data)[int(len(R) * .6)]; tr = data < corte
at = lambda meu, dele: [(meu >= 3) & (dele <= 1), (dele >= 3) & (meu <= 1)]
def sup(mu, k, r):
    p = r / (r + mu); t = p ** r; s = t
    for j in range(1, k): t *= (r + j - 1) / j * (1 - p); s += t
    return 1 - s
for nome, k, sg, meu, dele in (('quem PERDE', 'kl', -1, V['cl'], V['cw']), ('quem GANHA', 'kw', 1, V['cw'], V['cl'])):
    B = np.c_[np.ones(len(R)), X[:, 1], sg * V['fo'], [r['casa'] == (sg == 1) for r in R]].astype(float); C = np.c_[B, np.array(at(meu, dele)).T].astype(float); y = Y[k]
    w0, w1 = fit(B[tr], y[tr]), fit(C[tr], y[tr]); m0, m1 = np.exp(B @ w0), np.exp(C @ w1); r_ = np.sum(m1[tr] ** 2) / max(1e-9, np.sum(((y - m1) ** 2 - m1)[tr])); te = ~tr
    ll = lambda m: np.mean(y[te] * np.log(m[te]) - m[te]) * 1000
    print(f"{nome}: ganho com o ataque {ll(m1) - ll(m0):+.1f} mil-nats | só ele ataca x{math.exp(w1[4]):.2f}, só o outro x{math.exp(w1[5]):.2f} | tudo junto:", np.round(fit(C, y), 4), 'r', round(r_, 1))
    for n, c in (('todos', np.ones(len(R), bool)), ('só ele ataca', at(meu, dele)[0]), ('só o outro ataca', at(meu, dele)[1])):
        o = []
        for rot, m in (('sem ajuste', m0), ('com ajuste', m1)):
            z = np.array([(sup(m[j], q, r_), y[j] >= q) for j in np.where(te & c)[0] for q in range(1, 9)]); z = z[(z[:, 0] >= .35) & (z[:, 0] < .65)]
            o.append(f"{rot}: previsto {z[:, 0].mean():.0%}, saiu {z[:, 1].mean():.0%}")
        print(f"   {n:18}{len(set(J[te & c])):4} jogos | " + ' | '.join(o))

# perder por 2 bate mais canto do que perder por 1? e a conta final com isso
print('\nPERDER POR 2 (contra perder por 1), em jogos não vistos')
for nome, k, sg, meu, dele in (('quem PERDE', 'kl', -1, V['cl'], V['cw']), ('quem GANHA', 'kw', 1, V['cw'], V['cl'])):
    C = np.c_[np.ones(len(R)), X[:, 1], sg * V['fo'], [r['casa'] == (sg == 1) for r in R], np.array(at(meu, dele)).T, V['d2']].astype(float); y = Y[k]; te = ~tr
    w0, w1 = fit(C[tr][:, :6], y[tr]), fit(C[tr], y[tr]); m0, m1 = np.exp(C[:, :6] @ w0), np.exp(C @ w1); wt = fit(C, y)
    dif = np.array([(y[(J == g) & te] * np.log(m1[(J == g) & te] / m0[(J == g) & te]) - m1[(J == g) & te] + m0[(J == g) & te]).sum() for g in np.unique(J[te])])
    q = te & V['d2']; print(f"{nome}: por 2 = x{math.exp(w1[6]):.2f} no ajuste, x{math.exp(wt[6]):.2f} com tudo | ganho {dif.sum() / te.sum() * 1000:+.1f} mil-nats (±{dif.std() * math.sqrt(len(dif)) / te.sum() * 1000:.1f}) | por 2, real/previsto nos não vistos: sem {y[q].sum() / m0[q].sum():.2f}, com {y[q].sum() / m1[q].sum():.2f} ({len(set(J[q]))} jogos)")
