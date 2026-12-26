"""Over limite (70 a 80 min, mais um gol) pela intensidade dos últimos 10 min; busca do corte numa metade dos jogos, conferida na outra.
Uso: python backtest/limite_intensidade.py <pasta de narrações>"""
import contextlib
import io
import runpy
from pathlib import Path

import numpy as np

with contextlib.redirect_stdout(io.StringIO()):
    J = runpy.run_path(str(Path(__file__).with_name('over15_intensidade.py')))['J']
R = []
for i, (ch, no, go, verm) in enumerate(J):
    for T in (70, 75, 80):
        if verm > T:
            R.append((i, T, sum(T - 10 < m <= T for m in ch), sum(T - 10 < m <= T for m in no), any(m > T for m in go), sum(m <= T for m in go)))
I, T, C, N, V, G = np.array(R, float).T
I = I.astype(int)
B = np.array([{t: V[T == t].mean() for t in (70, 75, 80)}[t] for t in T])
W = np.random.default_rng(1).multinomial(len(J), np.ones(len(J)) / len(J), 500)
met = np.random.default_rng(7).permutation(len(J)) % 2


def d(q):
    a, b, k = np.bincount(I[q], V[q], len(J)), np.bincount(I[q], B[q], len(J)), np.bincount(I[q], minlength=len(J))
    with np.errstate(all='ignore'):
        return 100 * (V[q] - B[q]).mean(), 196 * np.nanstd(((W @ a) - (W @ b)) / (W @ k)), len(set(I[q]))


print({int(t): f'{V[T == t].mean():.0%}' for t in (70, 75, 80)}, 'saiu mais um gol, em todos os jogos')
for n, q in (('fraco (até 3 chutes e até 1 no gol)', (C < 4) & (N < 2)), ('4+ chutes', C >= 4), ('5+ chutes', C >= 5), ('6+ chutes', C >= 6), ('7+ chutes', C >= 7), ('8+ chutes', C >= 8),
             ('2+ no gol', N >= 2), ('3+ no gol', N >= 3), ('4+ no gol', N >= 4), ('6+ chutes OU 3+ no gol', (C >= 6) | (N >= 3)), ('6+ chutes E 2+ no gol', (C >= 6) & (N >= 2)), ('6+ chutes E 3+ no gol', (C >= 6) & (N >= 3))):
    a, b, t = d(q & (met[I] == 0)), d(q & (met[I] == 1)), d(q)
    print(f'  {n:38}{t[2]:5} jogos | mais um gol {V[q].mean():.0%} (média {B[q].mean():.0%}) | {t[0]:+.1f} ±{t[1]:.0f} pontos | metades {a[0]:+.0f} e {b[0]:+.0f} | ' + ' '.join(f"{t_}': {V[q & (T == t_)].mean():.0%}" for t_ in (70, 75, 80)))
