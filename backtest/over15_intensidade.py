"""Over 1.5 dos 46 aos 65' com intensidade muito forte (6+ chutes ou 3+ no gol em 10 min, somando os dois): acerta mais?
Uso: python backtest/over15_intensidade.py <pasta de narrações>"""
import glob
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np


def ler(f):
    try:
        ev = json.loads(Path(f).read_text(encoding='utf-8'))[1]
    except (ValueError, IndexError, OSError):
        return None
    ch, no, go, fim, verm = [], [], [], 0, 999
    for t, per, tp, tx in ev:
        m, u = re.match(r"(\d+)'?(?:\+(\d+))?", t or ''), (tx or '').lower()
        if not m or per not in (1, 2):
            continue
        k = min(int(m[1]), 45) if per == 1 else max(46, int(m[1]) + int(m[2] or 0))
        fim = max(fim, k)
        gol = u.startswith('goal!')
        if 'red card' in (tp + ' ' + u).lower():
            verm = min(verm, k)
        if gol or u.startswith('attempt'):
            ch.append(k)
        if gol or u.startswith('attempt saved'):
            no.append(k)
        if gol or u.startswith('own goal'):
            go.append(k)
    return (ch, no, go, verm) if fim >= 90 and len(ch) >= 8 else None


with ThreadPoolExecutor(8) as ex:
    J = [x for x in ex.map(ler, glob.glob(sys.argv[1] + '/*.json')) if x]
R = []
for i, (ch, no, go, verm) in enumerate(J):
    for T in range(50, 66, 5):
        g = sum(m <= T for m in go)
        if g <= 1 and verm > T:
            R.append((i, T, g, sum(T - 10 < m <= T for m in ch), sum(T - 10 < m <= T for m in no), len(go) >= 2, len(go) - g))
J_, T, G, C, N, V, Y = np.array(R, float).T
J_ = J_.astype(int)
W = np.random.default_rng(1).multinomial(len(J), np.ones(len(J)) / len(J), 500)
print(len(J), 'jogos')
forte = (C >= 6) | (N >= 3)
for g in (1, 0):
    print(f'\n{g} gol(s) no jogo')
    for n, q in (('todos', C >= 0), ('muito forte (6+ chutes ou 3+ no gol)', forte), ('forte (4-5 chutes ou 2 no gol)', ~forte & ((C >= 4) | (N >= 2))), ('fraco', (C < 4) & (N < 2)),
                 ("muito forte, 50 e 55'", forte & (T <= 55)), ("muito forte, 60 e 65'", forte & (T >= 60)), ("o resto, 60 e 65'", ~forte & (T >= 60))):
        q = q & (G == g)
        # comparado com todos no mesmo minuto e placar
        base = np.array([V[(G == g) & (T == t)].mean() for t in T[q]])
        a, b, k = np.bincount(J_[q], V[q], len(J)), np.bincount(J_[q], base, len(J)), np.bincount(J_[q], minlength=len(J))
        with np.errstate(all='ignore'):
            e = 1.96 * np.nanstd(((W @ a) - (W @ b)) / (W @ k))
        print(f'  {n:40}{len(set(J_[q])):5} jogos | Over 1.5 bateu {V[q].mean():.0%} (média do mesmo minuto {base.mean():.0%}) | diferença {100 * (V[q].mean() - base.mean()):+.0f} ±{100 * e:.0f} pontos')

# ---------------- busca do corte: escolhe na metade A e confere na metade B
print('\nBUSCA DO CORTE (46 a 65 min, 0 ou 1 gol): escolhido em metade dos jogos, conferido na outra')
R = []
for i, (ch, no, go, verm) in enumerate(J):
    for T in range(50, 66, 5):
        g = sum(m <= T for m in go)
        if g <= 1 and verm > T:
            c = {}
            for w in (5, 10, 15, 20):
                c['chutes', w], c['no gol', w] = sum(T - w < m <= T for m in ch), sum(T - w < m <= T for m in no)
            c['chutes', 'jogo'], c['no gol', 'jogo'] = sum(m <= T for m in ch) * 45 / T, sum(m <= T for m in no) * 45 / T
            R.append((i, T, g, len(go) >= 2, c))
I, T, G, V = (np.array([r[k] for r in R], float) for k in range(4))
I = I.astype(int)
taxa = {(g, t): V[(G == g) & (T == t)].mean() for g in (0, 1) for t in range(50, 66, 5)}
B = np.array([taxa[g, t] for g, t in zip(G, T)])
met = np.random.default_rng(7).permutation(len(J)) % 2
F = {}
for m, w in R[0][4]:
    x = np.array([r[4][m, w] for r in R])
    for k in sorted({int(np.quantile(x, z)) for z in (.5, .7, .8, .9, .95)} - {0}):
        F[f'{k}+ {m} em ' + (f'{w} min' if w != 'jogo' else 'ritmo por 45 min do jogo todo')] = x >= k
nomes = list(F)
for a in nomes:
    for b in nomes:
        if a < b and 'chutes' in a and 'no gol' in b and 'jogo todo' in a + b:
            F[a + ' E ' + b] = F[a] & F[b]


def ganho(q):
    a, b, k = np.bincount(I[q], V[q], len(J)), np.bincount(I[q], B[q], len(J)), np.bincount(I[q], minlength=len(J))
    with np.errstate(all='ignore'):
        e = np.nanstd(((W @ a) - (W @ b)) / (W @ k))
    return (V[q] - B[q]).mean(), e, len(set(I[q]))


out = []
for n, q in F.items():
    A, C2 = q & (met[I] == 0), q & (met[I] == 1)
    if len(set(I[A])) >= 40 and len(set(I[C2])) >= 40:
        a, b, t = ganho(A), ganho(C2), ganho(q)
        out.append((a[0] / a[1], n, a, b, t, V[q & (G == 1)].mean(), V[q & (G == 0)].mean()))
out.sort(reverse=True)
print(len(out), 'cortes testados; correlação entre as metades', f'{np.corrcoef([o[2][0] for o in out], [o[3][0] for o in out])[0, 1]:+.2f}')
for z, n, a, b, t, v1, v0 in out[:14]:
    print(f'  {n:62} metade A {100 * a[0]:+.0f} | metade B {100 * b[0]:+.0f} ±{196 * b[1]:.0f} | todos {100 * t[0]:+.1f} ±{196 * t[1]:.0f} pontos em {t[2]} jogos | com 1 gol {v1:.0%}, 0 x 0 {v0:.0%}')
