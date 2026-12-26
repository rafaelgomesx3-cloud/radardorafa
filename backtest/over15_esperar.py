"""Over 1.5: alertar dos 40' ao intervalo ou esperar os 60-65'? O ritmo cai no 2º tempo? A pressão aos 60-65' separa?
Uso: python backtest/over15_esperar.py <pasta futebol/jogos> <pasta de narrações>"""
import glob
import json
import math
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

J = []
for f in glob.glob(sys.argv[1] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        c, v = x['c'], x['f']
        if not x.get('prorrogacao') and len(c['min_gols']) == c['gols'] and len(v['min_gols']) == v['gols']:
            J.append((x['id'], sorted(c['min_gols'] + v['min_gols'])))


def narra(i):
    p = Path(sys.argv[2]) / f'{i}.json'
    if not p.exists():
        return i, None
    s, verm = [], []
    for t, per, tp, tx in json.loads(p.read_text(encoding='utf-8'))[1]:
        m, u = re.match(r'(\d+)', t), tx.lower()
        if not m or per not in (1, 2):
            continue
        if 'red card' in (tp + ' ' + u).lower():
            verm.append(int(m[1]))
        if u.startswith(('attempt', 'goal!')):
            s.append((int(m[1]) if per == 2 else min(45, int(m[1])), per, u.startswith(('goal!', 'attempt saved'))))
    return i, (s, verm) if len(s) >= 8 else None


with ThreadPoolExecutor(8) as ex:
    S = {i: s for i, s in ex.map(narra, [j[0] for j in J]) if s}
g = lambda a, t: sum(m <= t for m in a)


def W(k):
    k = np.array(k, float)
    return f"{k.mean():4.0%}±{math.sqrt(k.mean() * (1 - k.mean()) / len(k)):.0%} ({len(k)})" if len(k) else '-'


print(len(J), 'jogos com minuto do gol;', len(S), 'com narração')
print('\n1) RITMO: gols e chutes por jogo a cada 5 min (45 e 90 incluem os acréscimos)')
for a in range(0, 90, 5):
    n = [sum(a < q[0] <= a + 5 for q in s) for s, _ in S.values()]
    print(f"  {a + 1:2}-{a + 5:2}' gols {np.mean([g(m, a + 5 if a < 85 else 200) - g(m, a) for _, m in J]):.3f} | chutes {np.mean(n):.2f}")
Z = [j for j in J if g(j[1], 45) == 0]
nz = [S[i][0] for i, _ in Z if i in S]
print('  só 0 x 0 no intervalo, chutes por 10 min: ' + ' | '.join(f"{a}-{b}' {np.mean([sum(a < q[0] <= b for q in s) for s in nz]) / (b - a) * 10:.2f}" for a, b in ((15, 30), (30, 44), (46, 55), (55, 65), (65, 75), (75, 85))))
print('\n2) OVER 1.5 com o jogo 0 x 0 e com 1 gol, por minuto: bate, odd justa')
for t in (35, 40, 45, 50, 55, 60, 65, 70):
    r = []
    for k in (0, 1):
        q = [len(m) >= 2 for _, m in J if g(m, t) == k]
        r.append(f"{k} gol {W(q)} justa {1 / np.mean(q):.2f}")
    print(f"  {t}' " + ' | '.join(r))
print('\n3) QUEM ESPERA: os 0 x 0 do intervalo')
for t in (55, 60, 65):
    q = [m for _, m in Z]
    print(f"  aos {t}': 0 x 0 {np.mean([g(m, t) == 0 for m in q]):.0%}, 1 gol {np.mean([g(m, t) == 1 for m in q]):.0%}, já bateu {np.mean([g(m, t) >= 2 for m in q]):.0%} | dos que bateriam, já bateram: {np.mean([g(m, t) >= 2 for m in q if len(m) >= 2]):.0%}")
print("\n4) A PRESSÃO SEPARA? 0 x 0, sem expulsão, chutes dos últimos 10 min; regra = 2+ no gol, ou 4+ chutes")


def janela(i, t):
    s = S[i][0]
    w = [q for q in s if t - 10 < q[0] <= t]
    return len(w), sum(q[2] for q in w)


def regra(i, t):
    c, n = janela(i, t)
    return n >= 2 or c >= 4


for k in (0, 1):
    for t in (40, 45, 55, 60, 65, 70):
        q = [(regra(i, t), len(m) >= 2) for i, m in J if i in S and g(m, t) == k and not any(r <= t for r in S[i][1])]
        a, b = [y for x, y in q if x], [y for x, y in q if not x]
        print(f"  {k} gol, {t}': passa {W(a)} justa {1 / np.mean(a):.2f} | não passa {W(b)} justa {1 / np.mean(b):.2f}")
print("\n5) RITMO QUE CAI: 0 x 0 aos 60', chutes por minuto dos 46 aos 60 contra os do 1º tempo do mesmo jogo")
q = [(len([1 for x in S[i][0] if x[1] == 2 and x[0] <= 60]) / 15, len([1 for x in S[i][0] if x[1] == 1]) / 47, len(m) >= 2) for i, m in J if i in S and g(m, 60) == 0 and not any(r <= 60 for r in S[i][1])]
print('  caiu 30%+:', W([y for a, b, y in q if a < .7 * b]), '| parecido:', W([y for a, b, y in q if .7 * b <= a <= 1.3 * b]), '| subiu 30%+:', W([y for a, b, y in q if a > 1.3 * b]))
z = [(i, m) for i, m in Z if i in S and not any(r <= 45 for r in S[i][1])]
print("\n6) AS DUAS FORMAS DE JOGAR (0 x 0 no intervalo, com narração)")
print('  entrar no intervalo em todos:', W([len(m) >= 2 for _, m in z]))
print('  entrar no intervalo se passou na pressão aos 45:', W([len(m) >= 2 for i, m in z if regra(i, 45)]))
for k in (0, 1):
    e = []
    for i, m in z:
        t = next((t for t in range(60, 66) if g(m, t) == k and regra(i, t) and not any(r <= t for r in S[i][1])), None)
        if t:
            e.append(len(m) >= 2)
    print(f"  esperar e entrar entre 60 e 65' com {k} gol e pressão:", W(e), f'| vira aposta em {len(e) / len(z):.0%} dos jogos | justa {1 / np.mean(e):.2f}')
