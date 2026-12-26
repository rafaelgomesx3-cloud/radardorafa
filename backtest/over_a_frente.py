"""Over à frente (2 ou mais gols além do placar): campeonatos e times que mais batem 2.5 a 6.5, e o que resta com até 2 gols de diferença.
Uso: python backtest/over_a_frente.py <pasta football-data temporada_divisao.csv> <pasta futebol/jogos da base privada>"""
import collections, csv, glob, io, json, math, re, sys
from datetime import datetime
from pathlib import Path
import numpy as np
NOME = {'E0':'Inglaterra 1','E1':'Inglaterra 2','E2':'Inglaterra 3','E3':'Inglaterra 4','EC':'Inglaterra 5','SC0':'Escócia 1','SC1':'Escócia 2','SC2':'Escócia 3','SC3':'Escócia 4','D1':'Alemanha 1','D2':'Alemanha 2','I1':'Itália 1','I2':'Itália 2','SP1':'Espanha 1','SP2':'Espanha 2','F1':'França 1','F2':'França 2','N1':'Holanda 1','B1':'Bélgica 1','P1':'Portugal 1','T1':'Turquia 1','G1':'Grécia 1'}
J = []
for f in glob.glob(sys.argv[1] + '/*.csv'):
    if not re.fullmatch(r'\d{4}_[A-Z]+\d?', Path(f).stem): continue
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        try:
            d = datetime.strptime(r['Date'], '%d/%m/%Y' if len(r['Date']) == 10 else '%d/%m/%y'); h = [int(r[k]) for k in ('HTHG', 'HTAG', 'FTHG', 'FTAG')]
        except (KeyError, ValueError, TypeError): continue
        po = None
        for a, b in (('P>2.5', 'P<2.5'), ('Avg>2.5', 'Avg<2.5'), ('BbAv>2.5', 'BbAv<2.5'), ('B365>2.5', 'B365<2.5')):
            try: x, y = 1 / float(r[a]), 1 / float(r[b]); po = x / (x + y) if min(x, y) > 0 and max(x, y) < 1 else None; break
            except (KeyError, ValueError, TypeError, ZeroDivisionError): pass
        J.append((d, Path(f).stem[5:], r['HomeTeam'], r['AwayTeam'], *h, po, Path(f).stem[:4]))
J.sort(key=lambda j: j[0]); N = len(J); LN = (2.5, 3.5, 4.5, 5.5, 6.5); g = np.array([j[6] + j[7] for j in J]); lig = np.array([j[1] for j in J]); temp = np.array([j[9] for j in J]); ts = sorted(set(temp))
pc = lambda v: f"{np.mean(v):4.0%}" if len(v) else '  - '
print(N, 'jogos', J[0][0].date(), 'a', J[-1][0].date()); novo = np.isin(temp, ts[-3:])
print('\n1) CAMPEONATOS, jogo inteiro, 3 últimas temporadas (entre parênteses, Over 3.5 das temporadas antigas)')
for l in sorted(set(lig), key=lambda l: -np.mean(g[(lig == l) & novo] > 3.5) if ((lig == l) & novo).any() else 0):
    q = (lig == l) & novo; print(f"  {NOME.get(l, l):14}{q.sum():5} | " + ' | '.join(f"{x} {pc(g[q] > x)}" for x in LN) + f" | ({pc(g[(lig == l) & ~novo] > 3.5)})")
# média de gols da liga e do par de times só com jogos anteriores
H = collections.defaultdict(list); Lm = collections.defaultdict(list); ml, mt = np.full(N, np.nan), np.full(N, np.nan)
for n, j in enumerate(J):
    a, b, l = H[j[2], j[1]][-30:], H[j[3], j[1]][-30:], Lm[j[1]][-600:]
    if len(l) >= 150 and min(len(a), len(b)) >= 10:
        ml[n] = np.mean(l); mt[n] = ((sum(a) + 15 * ml[n]) / (len(a) + 15) + (sum(b) + 15 * ml[n]) / (len(b) + 15)) / 2 - ml[n]
    t = j[6] + j[7]; H[j[2], j[1]].append(t); H[j[3], j[1]].append(t); Lm[j[1]].append(t)
print('\n2) TIMES: quem é de over numa temporada repete na seguinte? (gols por jogo acima da média da liga)')
M = collections.defaultdict(list)
for j in J:
    for t in (j[2], j[3]): M[t, j[1], j[9]].append(j[6] + j[7])
med = {(l, s): np.mean(g[(lig == l) & (temp == s)]) for l in set(lig) for s in ts if ((lig == l) & (temp == s)).any()}
P = [(np.mean(v) - med[l, s], np.mean(M[t, l, ts[ts.index(s) + 1]]) - med[l, ts[ts.index(s) + 1]]) for (t, l, s), v in M.items() if ts.index(s) + 1 < len(ts) and len(v) >= 25 and len(M.get((t, l, ts[ts.index(s) + 1]), [])) >= 15]
P = np.array(P); top = P[:, 0] >= np.quantile(P[:, 0], .9); print(f"  correlação {np.corrcoef(P.T)[0, 1]:+.2f} ({len(P)} pares); os 10% mais over fizeram {P[top, 0].mean():+.2f} e na temporada seguinte {P[top, 1].mean():+.2f} gol por jogo")
hc, hf = np.array([j[4] for j in J]), np.array([j[5] for j in J]); ht = hc + hf; dif = abs(hc - hf); r2 = g - ht; po = np.array([np.nan if j[8] is None else j[8] for j in J])
print('\n3) NO INTERVALO, até 2 gols de diferença: quantos gols ainda saem (todas as ligas)')
for t in range(0, 6):
    q = (ht == t) & (dif <= 2)
    if q.sum() > 80: print(f"  {t} gol(s) no 1º tempo {q.sum():6} jogos | +1 {pc(r2[q] >= 1)} | +2 {pc(r2[q] >= 2)} | +3 {pc(r2[q] >= 3)} | bate: " + ' '.join(f"{x} {pc(g[q] > x)}" for x in LN if x > t))
ok = ~np.isnan(ml) & (dif <= 2) & ~np.isnan(po)
def poi(X, y, w=None):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean())
    for _ in range(25): m = np.exp(X @ w); w += np.linalg.solve((X.T * m) @ X + np.eye(len(w)) * 1e-6, X.T @ (y - m))
    return w
um = np.ones(N); lo = np.log(np.where(np.isnan(po), .5, po) / (1 - np.where(np.isnan(po), .5, po))); X = {'liga': np.c_[um, np.log(ml)], 'liga + times': np.c_[um, np.log(ml), mt], 'odd de antes': np.c_[um, lo], 'odd + placar': np.c_[um, lo, ht, dif == 1, dif == 2], 'odd + placar + liga + times': np.c_[um, lo, ht, dif == 1, dif == 2, np.log(ml), mt]}
tr, te = ok & ~novo, ok & novo; y = r2.astype(float); b0 = y[tr].mean(); print(f"\n4) O QUE PREVÊ gols no 2º tempo: conta feita nas temporadas antigas, testada nas 3 últimas ({te.sum()} jogos)")
pq = lambda mu, k: 1 - sum(np.exp(-mu) * mu ** i / math.factorial(i) for i in range(k)); mus = {}
for n, x in X.items():
    x = x.astype(float); w = poi(x[tr], y[tr]); m = np.full(N, np.nan); m[ok] = np.exp(x[ok] @ w); mus[n] = m; e = pq(m[te], 2); o = np.argsort(e); k = len(o) // 10
    print(f"  {n:28} ganho {1000 * np.mean(y[te] * np.log(m[te] / b0) - m[te] + b0):5.1f} mil-nats | +2 gols: 10% de cima previsto {e[o[-k:]].mean():.0%} saiu {np.mean(y[te][o[-k:]] >= 2):.0%}; 10% de baixo {e[o[:k]].mean():.0%} -> {np.mean(y[te][o[:k]] >= 2):.0%}")
print('\n5) OVER À FRENTE no intervalo (até 2 de diferença), 3 últimas temporadas, por tipo de jogo antes do apito')
fx = np.digitize(po, [.45, .52, .58, .65])
for k, n in enumerate(('Over 2.5 com menos de 45%', '45 a 52%', '52 a 58%', '58 a 65%', '65% ou mais')):
    q = te & (fx == k); print(f"  {n:26}{q.sum():5} | +1 {pc(y[q] >= 1)} | +2 {pc(y[q] >= 2)} | +3 {pc(y[q] >= 3)} | com 2+ gols no 1ºT: +2 {pc(y[q & (ht >= 2)] >= 2)}, +3 {pc(y[q & (ht >= 2)] >= 3)} | com 1 de dif.: +2 {pc(y[q & (dif == 1)] >= 2)} | com 2: +2 {pc(y[q & (dif == 2)] >= 2)}")
# base do radar: temporada atual, com minuto do gol
B = [];  T = collections.defaultdict(list)
for f in glob.glob(sys.argv[2] + '/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')):
        c, z = x['c'], x['f']
        if len(c['min_gols']) == c['gols'] and len(z['min_gols']) == z['gols']: B.append((Path(f).stem, c['min_gols'], z['min_gols'])); [T[Path(f).stem, t].append(c['gols'] + z['gols']) for t in (c['time'], z['time'])]
print(f"\n6) BASE DO RADAR, temporada atual ({len(B)} jogos): campeonatos (60+ jogos)"); C = collections.defaultdict(list); [C[b[0]].append(b) for b in B]
for l, v in sorted(C.items(), key=lambda z: -np.mean([len(b[1]) + len(b[2]) > 3.5 for b in z[1]])):
    if len(v) < 60: continue
    t = np.array([len(b[1]) + len(b[2]) for b in v]); s = [(sum(m <= 60 for m in b[1]), sum(m <= 60 for m in b[2]), len(b[1]) + len(b[2])) for b in v]; s = [b - a - c for a, c, b in s if abs(a - c) <= 2]
    print(f"  {l:22}{len(v):4} | " + ' | '.join(f"{x} {pc(t > x)}" for x in LN) + f" | aos 60', até 2 de dif.: +1 {pc(np.array(s) >= 1)} +2 {pc(np.array(s) >= 2)}")
print("  aos 60 e 70', até 2 de diferença:", ' | '.join(f"{M_}' {n}: +1 {pc(np.array(s) >= 1)}, +2 {pc(np.array(s) >= 2)}, +3 {pc(np.array(s) >= 3)}" for M_ in (60, 70) for n, lo_, hi in (('0-1 gol', 0, 1), ('2-3', 2, 3), ('4+', 4, 99)) for s in [[len(b[1]) + len(b[2]) - a - c for b in B for a, c in [(sum(m <= M_ for m in b[1]), sum(m <= M_ for m in b[2]))] if abs(a - c) <= 2 and lo_ <= a + c <= hi]]))
print('\n7) TIMES com mais Over 3.5 na temporada atual (12+ jogos; "ajustada" já desconta a sorte)')
geral = np.mean([a > 3.5 for v in T.values() for a in v]); ml_ = {l: np.mean([len(b[1]) + len(b[2]) > 3.5 for b in v]) for l, v in C.items()}
for (l, t), v in sorted(((k, v) for k, v in T.items() if len(v) >= 12), key=lambda z: -(np.sum(np.array(z[1]) > 3.5) + 20 * ml_[z[0][0]]) / (len(z[1]) + 20))[:25]:
    v = np.array(v); print(f"  {t:26}{l:20}{len(v):3} | " + ' '.join(f"{x} {pc(v > x)}" for x in LN) + f" | ajustada 3.5: {(np.sum(v > 3.5) + 20 * ml_[l]) / (len(v) + 20):.0%}")
