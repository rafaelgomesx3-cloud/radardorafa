"""Alguém perde por 1 ou 2: gol (mais um no jogo) ou canto de quem perde? Em que contexto cada conta acerta, e se os dois perdem juntos.
Uso: python backtest/canto_ou_gol.py <pasta de narrações> <pasta futebol/jogos>. Sem odds: mede chance e acerto da conta, não lucro."""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import escanteio_time as E  # noqa: E402
A = {}
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')): A[x['id']] = (Path(f).stem[:-5], x)
T_ = collections.defaultdict(list); L = collections.defaultdict(list)
for lg, x in A.values():
    a, b = x['c']['gols'], x['f']['gols']
    T_[lg, x['c']['time']].append((x['id'], a, b)); T_[lg, x['f']['time']].append((x['id'], b, a)); L[lg].append(a + b)
R = []; jogos = 0
for f in glob.glob(sys.argv[1] + '/*.json'):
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
        elif u.startswith(('attempt', 'goal!')): sh.append((p, m, 0 if f'({nm[0]})' in tx else 1 if f'({nm[1]})' in tx else -1))
    if not co or abs(sum(c[2] == 0 for c in co) - x['c']['escanteios']) + abs(sum(c[2] == 1 for c in co) - x['f']['escanteios']) > 1: continue
    g = (x['c']['min_gols'], x['f']['min_gols'])
    if len(g[0]) != x['c']['gols'] or len(g[1]) != x['f']['gols']: continue
    jogos += 1; ml = (sum(L[lg]) - x['c']['gols'] - x['f']['gols'] + 40 * 2.9) / (len(L[lg]) + 39)
    r = lambda k, j: (sum(v[j] for v in T_[lg, nm[k]] if v[0] != i) + 4 * ml / 2) / (len(T_[lg, nm[k]]) + 3) / (ml / 2)
    conf = (r(0, 1) * r(1, 2) + r(1, 1) * r(0, 2)) / 2
    sal = [sum(v[1] - v[2] for v in T_[lg, nm[k]] if v[0] != i) / (len(T_[lg, nm[k]]) + 4) for k in (0, 1)]
    for T in range(30, 81, 5):
        d = sum(m <= T for m in g[0]) - sum(m <= T for m in g[1])
        if not 1 <= abs(d) <= 2 or any(q <= T for q in red): continue
        at = 0 if d < 0 else 1; fut = lambda p, m: p == 2 and (m > T or T == 45) or p == 1 and m > T
        fo = sal[at] - sal[1 - at]
        w = [s for s in sh if T - 10 < s[1] <= T and s[2] == at]
        R.append(dict(i=i, T=T, d=abs(d), fo=fo, casa=at == 0, ch=len(w), conf=conf,
            g=sum(m > T for l in g for m in l), c=sum(c[2] == at and fut(c[0], c[1]) for c in co),
            mg=0.036 * (95 - T) * conf ** .35 * (ml / 2.9) ** .6,
            mc=math.exp(-2.6478 + 0.9437 * math.log(97 - T) + 0.2769 * fo + 0.2177 * (at == 0))))
print(jogos, 'jogos;', len({r['i'] for r in R}), 'com alguém perdendo por 1 ou 2;', len(R), 'momentos')
rng = np.random.default_rng(1)
def ic(rs, fn, B=300):
    J = collections.defaultdict(list); [J[r['i']].append(r) for r in rs]; ks = list(J)
    S = np.array([np.sum([fn(r) for r in J[k]], axis=0) for k in ks], float)
    v = lambda s: s[0] / s[1]
    return v(S.sum(0)), np.std([v(S[rng.integers(0, len(ks), len(ks))].sum(0)) for _ in range(B)])
for r in R:
    r['pg'] = 1 - math.exp(-r['mg']); r['vg'] = r['g'] >= 1
    k = min(range(1, 9), key=lambda k: abs(E.chance(k, r['T'], r['fo'], r['casa']) - r['pg']))  # canto com chance parecida com a do gol
    r['k'] = k; r['pc'] = E.chance(k, r['T'], r['fo'], r['casa']); r['vc'] = r['c'] >= k
F, N, W = (lambda r: r['fo'] > .6), (lambda r: abs(r['fo']) <= .6), (lambda r: r['fo'] < -.6)
G = [('todos', lambda r: True), ('mais forte perdendo', F), ('parelho', N), ('mais fraco perdendo', W),
     ('perde por 1', lambda r: r['d'] == 1), ('perde por 2', lambda r: r['d'] == 2), ('30-45 min', lambda r: r['T'] <= 45), ('50-65 min', lambda r: 50 <= r['T'] <= 65), ('70-80 min', lambda r: r['T'] >= 70),
     ('pressão: 0-1 chute', lambda r: r['ch'] <= 1), ('pressão: 2-3', lambda r: 2 <= r['ch'] <= 3), ('pressão: 4+', lambda r: r['ch'] >= 4),
     ('confronto fechado <0.9', lambda r: r['conf'] < .9), ('confronto aberto >1.1', lambda r: r['conf'] > 1.1),
     ('forte + 4+ chutes', lambda r: F(r) and r['ch'] >= 4), ('forte + 0-1 chute', lambda r: F(r) and r['ch'] <= 1), ('fraco + 0-1 chute', lambda r: W(r) and r['ch'] <= 1),
     ('forte, por 2', lambda r: F(r) and r['d'] == 2), ('forte, 70-80', lambda r: F(r) and r['T'] >= 70)]
print(f"\n{'contexto':24}{'jogos':>6} | real/previsto GOLS   CANTOS     | bate: gol (prev)  canto (prev) | os dois perdem: real x se fossem independentes")
for nome, c in G:
    q = [r for r in R if c(r)]; n = len({r['i'] for r in q})
    a, ea = ic(q, lambda r: (r['g'], r['mg'])); b, eb = ic(q, lambda r: (r['c'], r['mc'])); m = lambda k: np.mean([r[k] for r in q])
    two = np.mean([not r['vg'] and not r['vc'] for r in q]); ind = (1 - m('vg')) * (1 - m('vc'))
    print(f"{nome:24}{n:>6} | {a:.2f}±{ea:.2f}  {b:.2f}±{eb:.2f} | {m('vg'):.0%} ({m('pg'):.0%})  {m('vc'):.0%} ({m('pc'):.0%}) | {two:.0%} x {ind:.0%}")
x, y = np.array([(r['g'] - r['mg']) / r['mg'] ** .5 for r in R]), np.array([(r['c'] - r['mc']) / r['mc'] ** .5 for r in R])
print('\ncorrelação gols que faltam x cantos de quem perde:', round(np.corrcoef(x, y)[0, 1], 3))
print('qual conta acerta mais (Brier, menor é melhor; entre parênteses, dizer sempre a média):')
for nome, c in G[:4] + G[6:9]:
    q = [r for r in R if c(r)]; o = []
    for p, v in (('pg', 'vg'), ('pc', 'vc')):
        P, V = np.array([r[p] for r in q]), np.array([r[v] for r in q], float); o.append(f"{np.mean((P - V) ** 2):.3f} ({V.mean() * (1 - V.mean()):.3f})")
    print(f"  {nome:22} gol {o[0]}  canto {o[1]}")
