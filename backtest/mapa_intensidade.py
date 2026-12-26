"""Mapa de intensidade: chutes, chutes no gol, cantos e gols por faixa de 5 minutos, e chance de gol nos 10 min seguintes pela pressão do momento.
Uso: python backtest/mapa_intensidade.py <pasta de narrações> [saida.json]"""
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
    L, fim, tiros = [], 0, 0
    for t, per, tp, tx in ev:
        m, u = re.match(r"(\d+)'?(?:\+(\d+))?", t or ''), (tx or '').lower()
        if not m or per not in (1, 2):
            continue
        b, x = int(m[1]), int(m[2] or 0)
        fim = max(fim, b if per == 2 else 0)
        lim = 45 * per
        col = (9 if per == 1 else 19) if x or b > lim else min((b - 1) // 5, 8) if per == 1 else 10 + min(max(b - 46, 0) // 5, 8)
        mi = min(b, lim) if per == 1 else max(46, b + x)
        gol, contra = u.startswith('goal!'), u.startswith('own goal')
        if u.startswith('attempt') or gol:
            tiros += 1
            L.append((col, mi, 0))
        if u.startswith('attempt saved') or gol:
            L.append((col, mi, 1))
        if tp == 'Corner Awarded' or u.startswith('corner,'):
            L.append((col, mi, 2))
        if gol or contra:
            L.append((col, mi, 3))
    return (Path(f).stem, L) if fim >= 90 and tiros >= 8 else None


arqs = glob.glob(sys.argv[1] + '/*.json')
with ThreadPoolExecutor(8) as ex:
    J = [x for x in ex.map(ler, arqs) if x]
n = len(J)
M = np.zeros((n, 4, 20))
for i, (_, L) in enumerate(J):
    for c, _, k in L:
        M[i, k, c] += 1
print(len(arqs), 'arquivos;', n, 'jogos completos; por jogo:', dict(zip(('chutes', 'no gol', 'cantos', 'gols'), M.sum(2).mean(0).round(2))))
for k, nome in enumerate(('chutes', 'no gol', 'cantos', 'gols')):
    print(f'{nome:8}', ' '.join(f'{v:.2f}' for v in M[:, k].mean(0)))
FA, PR = ((15, 25), (30, 40), (45, 55), (60, 70), (75, 80)), ((0, 1), (2, 3), (4, 5), (6, 99))
W = np.random.default_rng(1).multinomial(n, np.ones(n) / n, 500)
G = {}
for nome, k in (('chutes', 0), ('no gol', 1), ('cantos', 2)):
    pr = PR if k == 0 else ((0, 0), (1, 1), (2, 2), (3, 99))
    ac, tot = np.zeros((n, len(pr), len(FA))), np.zeros((n, len(pr), len(FA)))
    for i, (_, L) in enumerate(J):
        for f, (a, b) in enumerate(FA):
            for T in range(a, b + 1, 5):
                q = sum(kk == k and T - 10 < m <= T for _, m, kk in L)
                p = next(z for z, (u, v) in enumerate(pr) if u <= q <= v)
                tot[i, p, f] += 1
                ac[i, p, f] += any(kk == 3 and T < m <= T + 10 for _, m, kk in L)
    v = ac.sum(0) / tot.sum(0)
    with np.errstate(all='ignore'):
        e = np.nanstd(np.einsum('bi,ipf->bpf', W, ac) / np.einsum('bi,ipf->bpf', W, tot), 0)
    jog = (tot > 0).sum(0)
    print(f'\nGOL NOS 10 MIN SEGUINTES, por {nome} nos últimos 10 min; colunas {FA}; base {(ac.sum((0, 1)) / tot.sum((0, 1))).round(3)}')
    for p, x in enumerate(pr):
        print(f'  {x}:', ' | '.join(f'{v[p, f]:.0%} ±{e[p, f]:.0%} ({jog[p, f]})' for f in range(len(FA))), '| todos', f'{ac[:, p].sum() / tot[:, p].sum():.1%}')
    G[nome] = {'v': v.round(4).tolist(), 'e': e.round(4).tolist(), 'n': jog.tolist(), 'base': (ac.sum((0, 1)) / tot.sum((0, 1))).round(4).tolist()}
if len(sys.argv) > 2:
    Path(sys.argv[2]).write_text(json.dumps({'jogos': n, 'mapa': M.mean(0).round(4).tolist(), 'total': M.sum(2).mean(0).round(3).tolist(), 'pressao': G}), encoding='utf-8')
