"""Over de cantos de um time: greens x reds que a regra teria. Não há histórico de odds, então a odd da casa é simulada (margem de 7%) por uma conta que
sabe MAIS do que a nossa (perfil de cantos dos times, liga, cantos já batidos, chutes e cantos dos últimos 10 min): é o cenário ruim. Tudo em jogos não vistos.
Uso: python backtest/cantos_time_risco.py <pasta de narrações> <pasta futebol/jogos>"""
import collections
import glob
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

A = {}
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        A[str(x['id'])] = (Path(f).stem[:-5], x)
G, C, S, LL = (collections.defaultdict(list) for _ in range(4))
for i, (lg, x) in A.items():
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


R = []
for f in glob.glob(sys.argv[1] + '/*.json'):
    i = Path(f).stem
    if i not in A:
        continue
    lg, x = A[i]
    if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None:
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
    g = (x['c']['min_gols'], x['f']['min_gols'])
    fo = med(G, (lg, nm[0]), i, 0, 5) - med(G, (lg, nm[1]), i, 0, 5)
    ml = mliga[lg]
    for T in range(20, 81, 5):
        d = sum(m <= T for m in g[0]) - sum(m <= T for m in g[1])
        if not 1 <= abs(d) <= 2 or any(r <= T for r in red):
            continue
        for lado in (0, 1):
            ganha = (d > 0) == (lado == 0)
            falta = [c for c in co if c[2] == lado and (c[0] == 2 and (c[1] > T or T == 45) or c[0] == 1 and c[1] > T)]
            ja = x['cf'[lado]]['escanteios'] - len(falta)
            ch = [sum(q == s and T - 10 < m <= T for m, q in sh) for s in (lado, 1 - lado)]
            a, b = (lg, nm[lado]), (lg, nm[1 - lado])
            R.append((i, T, len(falta), ganha, fo if lado == 0 else -fo, lado == 0, ch[0], ch[1], ja,
                      math.log(med(C, a, i, ml, 10) / ml * med(S, b, i, ml, 10) / ml), math.log(ml / geral), (ja + 1.5) / (T + 30) * 97 / ml,
                      sum(c[2] == lado and T - 10 < c[1] <= T for c in co), sum(q == lado and m <= T for m, q in sh)))
ids = {j: n for n, j in enumerate(sorted({r[0] for r in R}))}
J = np.array([ids[r[0]] for r in R])
T, y, gan, fo, casa, c1, c2, ja, per, lig, rit, cu = (np.array([r[k] for r in R], float) for k in range(1, 13))
at = np.where((c1 >= 3) & (c2 <= 1), 1, np.where((c2 >= 3) & (c1 <= 1), -1, 0))
print(len(ids), 'jogos com cantos e chutes conferidos;', len(R), 'momentos')
um = np.ones(len(R))
simples = np.c_[um, np.log(97 - T), fo, casa, at > 0, at < 0]
rica = np.c_[simples, per, lig, np.log(rit), np.log1p(c1), np.log1p(c2), np.log1p(cu)]


def fit(X, y):
    w = np.zeros(X.shape[1])
    w[0] = math.log(y.mean() + .01) - 3.7
    w[1] = 1
    for _ in range(40):
        m = np.exp(np.clip(X @ w, -8, 4))
        w += np.clip(np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * .5, X.T @ (y - m)), -1, 1)
    return w


def prever(X):
    mu, r = np.zeros(len(y)), np.zeros(len(y))
    for g in (0, 1):
        for q in range(5):
            tr, te = (gan == g) & (J % 5 != q), (gan == g) & (J % 5 == q)
            w = fit(X[tr], y[tr])
            m = np.exp(X[tr] @ w)
            mu[te] = np.exp(X[te] @ w)
            r[te] = np.clip((m ** 2).sum() / max(1e-9, ((y[tr] - m) ** 2 - m).sum()), 2, 60)
    P = np.ones((len(y), 10))
    p = r / (r + mu)
    t = p ** r
    s = t.copy()
    for k in range(1, 10):
        P[:, k] = 1 - s
        t = t * (r + k - 1) / k * (1 - p)
        s = s + t
    return mu, P


m1, P1 = prever(simples)
m2, P2 = prever(rica)
for n, g in (('quem perde', 0), ('quem ganha', 1)):
    q = gan == g
    print(f"{n}: a conta mais completa acerta mais? ganho por 1000 momentos em jogos não vistos: {1000 * np.mean((y * np.log(m2) - m2 - y * np.log(m1) + m1)[q]):+.1f}")


def apostas(P, casa_p, ev_min=.05, p_min=0., odd_min=1.57, odd_max=3.5, ev_max=.25, sel=None, baixa=False):
    """Uma por jogo em cada tempo (a primeira que passar): (jogo, ganhou, odd, chance, ev, ganha, minuto)."""
    out, visto = [], set()
    ok = ((gan == 0) & (fo > 0)) | ((gan == 1) & (at == 1))
    for k in np.lexsort((T, J)):
        ch = (J[k], T[k] >= 45)
        if not ok[k] or ch in visto or (sel is not None and not sel[k]):
            continue
        melhor = None
        for n in range(1, 10):
            odd = 1 / (casa_p[k, n] * 1.07)
            e = P[k, n] * odd - 1
            if odd_min <= odd <= odd_max and ev_min <= e <= ev_max and P[k, n] >= p_min and abs(P[k, n] - casa_p[k, n]) <= .15 and (not melhor or (not baixa and e > melhor[4])):
                melhor = (J[k], y[k] >= n, odd, P[k, n], e, gan[k], T[k])
        if melhor:
            visto.add(ch)
            out.append(melhor)
    return np.array(out, float).reshape(-1, 7)


def lin(n, b):
    if len(b) < 25:
        return print(f"  {n:42}{len(b):5} apostas (poucas)")
    g, l = b[:, 1].mean(), np.where(b[:, 1] == 1, b[:, 2] - 1, -1)
    por = np.bincount(b[:, 0].astype(int), l)
    print(f"  {n:42}{len(b):5} apostas | {int(b[:, 1].sum())} greens x {int((1 - b[:, 1]).sum())} reds ({g:.0%}) | nossa conta dizia {b[:, 3].mean():.0%}, empata com {np.mean(1 / b[:, 2]):.0%} | retorno {l.mean():+.1%} ±{math.sqrt((por ** 2).sum()) / len(b):.1%}")


print('\nA) A CONTA DE HOJE ACERTA? chance prevista -> saiu, nos casos em que a regra pode alertar (jogos não vistos)')
ok = ((gan == 0) & (fo > 0)) | ((gan == 1) & (at == 1))
for n, q in (('quem perde e é mais forte', ok & (gan == 0)), ('quem ganha e ataca sozinho', ok & (gan == 1)), ('1º tempo', ok & (T < 45)), ('2º tempo até 65', ok & (T >= 45) & (T <= 65)), ('70 a 80', ok & (T >= 70))):
    p, s = P1[q][:, 1:].ravel(), (y[q][:, None] >= np.arange(1, 10)).ravel()
    print(f"  {n:28}{len(set(J[q])):5} jogos | " + ' | '.join(f"{p[c].mean():.0%} -> {s[c].mean():.0%}" for a in (.3, .4, .5, .6) for c in [(p >= a) & (p < a + .1)]))
mistura = (P1 + P2) / 2
for nome, h in (('B) CENÁRIO RUIM: a casa sabe tudo da conta completa', P2), ('C) CENÁRIO DO MEIO: a casa sabe metade disso', mistura)):
    print('\n' + nome)
    b = apostas(P1, h)
    lin('regra de hoje (valor 5%+)', b)
    lin('  valor 5 a 8%', b[b[:, 4] < .08])
    lin('  valor 8 a 15%', b[(b[:, 4] >= .08) & (b[:, 4] < .15)])
    lin('  valor 15 a 25%', b[b[:, 4] >= .15])
    lin('  odd até 2.00', b[b[:, 2] < 2])
    lin('  odd 2.00 a 3.50', b[b[:, 2] >= 2])
    lin('  quem perde', b[b[:, 5] == 0])
    lin('  quem ganha', b[b[:, 5] == 1])
    lin('  1º tempo', b[b[:, 6] < 45])
    lin('  2º tempo', b[b[:, 6] >= 45])
    lin('só com chance de 50% ou mais', apostas(P1, h, p_min=.5))
    lin('só com chance de 55% ou mais', apostas(P1, h, p_min=.55))
if len(R):
    print('\nD) SE A NOSSA CONTA FOSSE A COMPLETA, com a casa sabendo metade')
    b = apostas(P2, mistura)
    lin('valor 5%+', b)
    lin('valor 5%+ e chance de 50% ou mais', apostas(P2, mistura, p_min=.5))
for g in (0, 1):
    print(('quem perde' if g == 0 else 'quem ganha'), 'conta completa:', dict(zip(('base', 'tempo', 'forca', 'casa', 'so_ele', 'so_outro', 'perfil', 'liga', 'ritmo', 'chutes', 'chutes_dele', 'cantos10'), fit(rica[gan == g], y[gan == g]).round(3))))
print('\nE) CONTA COMPLETA (perfil de cantos e liga): chance prevista -> saiu, jogos não vistos')
for n, q in (('quem perde e é mais forte', ok & (gan == 0)), ('quem ganha e ataca sozinho', ok & (gan == 1)), ('até 69', ok & (T < 70)), ('70 a 80', ok & (T >= 70))):
    p, s = P2[q][:, 1:].ravel(), (y[q][:, None] >= np.arange(1, 10)).ravel()
    print(f"  {n:28}{len(set(J[q])):5} jogos | " + ' | '.join(f"{p[c].mean():.0%} -> {s[c].mean():.0%}" for a in (.3, .4, .5, .6) for c in [(p >= a) & (p < a + .1)]))
menor = np.minimum(P1, P2)
ate = T < 70
print('\nF) REGRAS MAIS EXIGENTES em três casas: (1) sabe tudo, (2) sabe metade, (3) usa a nossa conta simples')
for n, P, kw in (('hoje', P1, {}), ('hoje até 69 min', P1, dict(sel=ate)), ('chance 50%+', P1, dict(p_min=.5)), ('chance 50%+ e valor 8%+', P1, dict(p_min=.5, ev_min=.08)), ('chance 50%+, valor 8%+, até 69', P1, dict(p_min=.5, ev_min=.08, sel=ate)),
                 ('chance 55%+', P1, dict(p_min=.55)), ('chance 55%+, até 69', P1, dict(p_min=.55, sel=ate)), ('completa, 50%+', P2, dict(p_min=.5)), ('completa, 50%+ e valor 8%+', P2, dict(p_min=.5, ev_min=.08)),
                 ('completa, 55%+', P2, dict(p_min=.55)), ('as duas contas, 50%+', menor, dict(p_min=.5)), ('as duas contas, 55%+', menor, dict(p_min=.55))):
    for c, h in ((1, P2), (2, mistura), (3, P1)):
        if h is not P and not (P is menor and c != 2):
            lin(f"{n} | casa {c}", apostas(P, h, **kw))
print('\nG) SEM ESCOLHER PELO PREÇO: greens da primeira linha com chance 50 a 65% em cada tempo (a precisão pura da conta)')
for n, P in (('simples', P1), ('completa', P2), ('a menor das duas', menor)):
    for lo in (.5, .55):
        for nome, seg in (('todos', ok), ('quem perde', ok & (gan == 0)), ('quem ganha', ok & (gan == 1)), ('até 69', ok & ate), ('70 a 80', ok & ~ate)):
            q = [(J[k], y[k] >= n_, P[k, n_]) for k in np.where(seg)[0] for n_ in range(1, 10) if lo <= P[k, n_] < .65]
            a = np.array(q, float)
            cl = np.bincount(a[:, 0].astype(int), a[:, 1] - a[:, 2])
            print(f"  {n:18}{lo:.0%}+ {nome:11}{len(set(a[:, 0])):4} jogos | previsto {a[:, 2].mean():.0%}, saiu {a[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(a):.0%}")
print('\nH) REGRA PRECISA: desconta 5 pontos de quem perde, chance de 55% ou mais depois do desconto, valor de 5% ou mais')
Pd = np.where((gan == 0)[:, None], P1 - .05, P1)
Pd[:, 0] = 1
for c, h in ((1, P2), (2, mistura), (3, P1)):
    b = apostas(Pd, h, p_min=.55)
    lin(f"casa {c}", b)
    if c == 1:
        lin('  quem perde', b[b[:, 5] == 0])
        lin('  quem ganha', b[b[:, 5] == 1])
        lin('  1º tempo', b[b[:, 6] < 45])
        lin('  2º tempo', b[b[:, 6] >= 45])
q = np.array([(J[k], y[k] >= n_, Pd[k, n_]) for k in np.where(ok)[0] for n_ in range(1, 10) if .55 <= Pd[k, n_] < .70], float)
cl = np.bincount(q[:, 0].astype(int), q[:, 1] - q[:, 2])
print(f"  sem escolher pelo preço: {len(set(q[:, 0]))} jogos | previsto {q[:, 2].mean():.0%}, saiu {q[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(q):.0%}")
print('\nI) MAIS QUALIDADE, MENOS QUANTIDADE: apertar além dos 55%?')
for lo in (.50, .55, .60, .65):
    for ev in (.05, .08):
        lin(f"chance {lo:.0%}+, valor {ev:.0%}+ | casa 1", apostas(Pd, P2, p_min=lo, ev_min=ev))
for lo in (.50, .55, .60, .65):
    q = np.array([(J[k], y[k] >= n_, Pd[k, n_]) for k in np.where(ok)[0] for n_ in range(1, 10) if lo <= Pd[k, n_] < lo + .05], float)
    cl = np.bincount(q[:, 0].astype(int), q[:, 1] - q[:, 2])
    print(f"  chance {lo:.0%} a {lo + .05:.0%}: {len(set(q[:, 0]))} jogos | previsto {q[:, 2].mean():.0%}, saiu {q[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(q):.0%}")

print('\nJ) CAÇAR A LINHA MAIS BAIXA: entre as que cumprem os critérios, a de menos cantos x a de maior valor (chance 55%+)')
metade_ruim = P1 * .5 + P2 * .5
rng = np.random.default_rng(7)
ruido = np.clip(P2 * np.exp(rng.normal(0, .08, (len(y), 1))), .02, .98)
for c, h in (('sabe tudo', P2), ('sabe metade', metade_ruim), ('sabe tudo, mas erra o preço em 8%', ruido)):
    for ev in (.05, .08):
        a, b = apostas(Pd, h, p_min=.55, ev_min=ev), apostas(Pd, h, p_min=.55, ev_min=ev, baixa=True)
        lin(f"{c}, valor {ev:.0%}+: maior valor", a)
        lin(f"{c}, valor {ev:.0%}+: linha mais baixa", b)

print("\nK) QUEM PERDE, POR MINUTO E COM AS STATS: já com o desconto de 5 pontos, chance de 55 a 75% (jogos não vistos)")
tot = np.array([r[13] for r in R], float)
pq = gan == 0


def prec(n, seg, P=Pd, lo=.55, hi=.75):
    q = np.array([(J[k], y[k] >= n_, P[k, n_]) for k in np.where(seg & pq)[0] for n_ in range(1, 10) if lo <= P[k, n_] < hi], float)
    if len(q) < 40:
        return print(f"  {n:46}{len(q):4} (poucos)")
    cl = np.bincount(q[:, 0].astype(int), q[:, 1] - q[:, 2])
    print(f"  {n:46}{len(set(q[:, 0])):4} jogos | previsto {q[:, 2].mean():.0%}, saiu {q[:, 1].mean():.0%} ±{math.sqrt((cl ** 2).sum()) / len(q):.0%}")


FX = (("20-35'", (T <= 35)), ("40' e intervalo", (T >= 40) & (T <= 45)), ("50-65'", (T >= 50) & (T <= 65)), ("70-80'", T >= 70))
for n, f in FX:
    prec(n, f)
    q = f & pq
    print(f"      cantos que faltam, real/conta: {y[q].sum() / m1[q].sum():.2f} | faltando 1, 2 e 3 cantos ou mais: " + ' '.join(f"{(y[q] >= k).mean():.0%} (conta {P1[q, k].mean():.0%})" for k in (1, 2, 3)))
for n, f in FX + (('todos', T > 0),):
    print('  --', n)
    for nome, w in (('ele com 0-1 chute em 10 min', c1 <= 1), ('2 chutes', c1 == 2), ('3+ chutes', c1 >= 3), ('o outro ataca sozinho', at < 0), ('0 canto dele em 10 min', cu == 0), ('1+ canto em 10 min', cu >= 1),
                    ('ritmo: até 3 cantos por 90 min', ja / np.maximum(T, 1) * 90 <= 3), ('ritmo: mais de 3', ja / np.maximum(T, 1) * 90 > 3),
                    ('menos de 1 chute a cada 10 min no jogo', tot / T * 10 < 1), ('1+ chute a cada 10 min', tot / T * 10 >= 1),
                    ('com pressão: 3+ chutes, ou 2 e 1+ canto', (c1 >= 3) | ((c1 >= 2) & (cu >= 1))), ('sem pressão', ~((c1 >= 3) | ((c1 >= 2) & (cu >= 1))))):
        prec('   ' + nome, f & w)
print('  -- conta completa (perfil de cantos dos times, liga, ritmo e pressão), chance 55 a 75%')
for n, f in FX:
    prec(n, f, P2)
print('  -- simulação de apostas (casa sabe tudo / metade): chance 55%+, valor 5%+')
Pn = np.where((gan == 1)[:, None], 0, Pd)
ok = np.ones(len(R), bool)
press = (c1 >= 3) | ((c1 >= 2) & (cu >= 1))
for n, f in FX + (('46-65 com pressão', (T >= 50) & (T <= 65) & press), ('46-80 com pressão', (T >= 50) & press), ('46-80', T >= 50)):
    for c, h in (('tudo', P2), ('metade', mistura)):
        lin(f"{n} | {c}", apostas(Pn, h, p_min=.55, sel=f))

print("\nL) ODD MÍNIMA, quem perde: greens x reds na odd mais baixa em que a regra entraria (valor de 5% na nossa conta, já com o desconto); 1 linha por jogo em cada tempo")
for a, b in ((1.57, 1.65), (1.65, 1.8), (1.8, 1.91), (1.57, 1.8), (1.57, 1.91), (1.7, 1.91), (1.75, 1.91)):
    vis, out = set(), []
    for k in np.lexsort((T, J)):
        ch = (J[k], T[k] >= 45)
        if gan[k] or ch in vis:
            continue
        n_ = next((n for n in range(1, 10) if Pd[k, n] >= .55 and a <= 1.05 / Pd[k, n] < b), None)
        if n_:
            vis.add(ch)
            out.append((J[k], y[k] >= n_, 1.05 / Pd[k, n_]))
    q = np.array(out, float)
    l = np.where(q[:, 1] == 1, q[:, 2] - 1, -1)
    print(f"  odd {a:.2f} a {b:.2f}: {len(q):4} casos em {len(set(q[:, 0]))} jogos | acerto {q[:, 1].mean():.0%} (empata com {np.mean(1 / q[:, 2]):.0%}) | greens para pagar 1 red: {1 / (q[:, 2].mean() - 1):.1f} | retorno {l.mean():+.1%} ±{l.std() / math.sqrt(len(l)):.1%}")
