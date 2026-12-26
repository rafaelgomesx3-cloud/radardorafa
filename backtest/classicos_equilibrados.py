"""Jogo equilibrado e jogo entre grandes (ex.: big six): quem perde por 1 ou 2 no intervalo reage como um favorito?
football-data.co.uk. Uso: python backtest/classicos_equilibrados.py <pasta com temporada_divisao.csv>
esperado = pelas odds de antes do jogo (1x2 e total 2,5) e pelo placar do intervalo, em todos os jogos."""
import collections, csv, glob, io, math, sys
from pathlib import Path
import numpy as np
G6 = {"Man United", "Man City", "Liverpool", "Arsenal", "Chelsea", "Tottenham"}
GR = G6 | set("Real Madrid|Barcelona|Ath Madrid|Bayern Munich|Dortmund|Juventus|Milan|Inter|Roma|Napoli|Paris SG|Marseille|Lyon|Ajax|PSV Eindhoven|Feyenoord|Benfica|Porto|Sp Lisbon|Galatasaray|Fenerbahce|Besiktas|Celtic|Rangers|Anderlecht|Club Brugge|Olympiakos|Panathinaikos|AEK|PAOK".split('|'))
def num(r, ks):
    for k in ks:
        try:
            v = [float(r[x]) for x in k]
            if min(v) > 1: return v
        except (KeyError, ValueError, TypeError): pass
P = []; nj = 0
for f in glob.glob(sys.argv[1] + '/*.csv'):
    tab = collections.defaultdict(lambda: [0, 0, 0])  # pontos, saldo, jogos até a véspera (as linhas vêm em ordem de data)
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig', 'replace'))):
        o = num(r, (('PSH','PSD','PSA'),('AvgH','AvgD','AvgA'),('BbAvH','BbAvD','BbAvA'),('B365H','B365D','B365A'))); t = num(r, (('P>2.5','P<2.5'),('Avg>2.5','Avg<2.5'),('BbAv>2.5','BbAv<2.5'),('B365>2.5','B365<2.5')))
        try: hc, hf, fc, ff = (int(r[k]) for k in ('HTHG','HTAG','FTHG','FTAG'))
        except (KeyError, ValueError, TypeError): continue
        nc, nf = r['HomeTeam'], r['AwayTeam']; ordem = sorted(tab, key=lambda n: (-tab[n][0], -tab[n][1])); jg = min(tab[nc][2], tab[nf][2])
        porte = lambda n: 'G' if n in GR else '?' if jg < 5 or n not in ordem else 'M' if ordem.index(n) < len(ordem) * 2 / 3 else 'P'  # médio = fora do terço de baixo
        pt = (porte(nc), porte(nf))
        for n, a, b in ((nc, fc, ff), (nf, ff, fc)): tab[n][0] += 3 * (a > b) + (a == b); tab[n][1] += a - b; tab[n][2] += 1
        if not o or not t: continue
        nj += 1; d = hc - hf
        if not 1 <= abs(d) <= 2: continue
        casa = d < 0; me, ad = (o[0], o[2]) if casa else (o[2], o[0]); a, b = (r['HomeTeam'], r['AwayTeam']) if casa else (r['AwayTeam'], r['HomeTeam'])
        s = 1/o[0] + 1/o[1] + 1/o[2]; po = (1/t[0]) / (1/t[0] + 1/t[1]); mf, ma = (fc-hc, ff-hf) if casa else (ff-hf, fc-hc)
        P.append((a, b, me, ad, casa, abs(d) == 2, math.log((1/me/s) / (1/ad/s)), math.log(po/(1-po)), mf, ma, mf - ma >= abs(d), mf - ma > abs(d), ''.join(pt if casa else pt[::-1])))
X = np.array([[1, p[6], p[6]**2, p[7], p[5], p[5]*p[6], p[4]] for p in P], float); fold = np.arange(len(P)) % 5
def fit(X, y, log):
    w = np.zeros(X.shape[1]); w[0] = math.log(y.mean()) if not log else 0
    for _ in range(30):
        m = 1/(1+np.exp(-X@w)) if log else np.exp(X@w); v = m*(1-m) if log else m
        w += np.linalg.solve((X.T*v)@X + np.eye(len(w))*1e-3, X.T@(y-m))
    return w
def esp(y, log):  # cada jogo é previsto sem ele próprio
    e = np.zeros(len(y))
    for k in range(5): q = X[fold == k]@fit(X[fold != k], y[fold != k], log); e[fold == k] = 1/(1+np.exp(-q)) if log else np.exp(q)
    return e
mf, ma = (np.array([p[i] for p in P], float) for i in (8, 9)); emp, vira, um, marca = (np.array(v, float) for v in ([p[10] for p in P], [p[11] for p in P], mf + ma >= 1, mf >= 1))
Eg, Em, Ee, Ev, E1 = esp(mf+ma, False), esp(marca, True), esp(emp, True), esp(vira, True), esp(um, True)
z = lambda y, e, q: f"{y[q].mean():.0%} x {e[q].mean():.0%} (±{math.sqrt((e[q]*(1-e[q])).sum())/q.sum():.0%})"
me, ad = (np.array([p[i] for p in P]) for i in (2, 3)); g6 = np.array([p[0] in G6 and p[1] in G6 for p in P]); gr = np.array([p[0] in GR and p[1] in GR for p in P]); eq = (me > 1.8) & (ad > 1.8)
print(nj, 'jogos;', len(P), 'com alguém perdendo por 1 ou 2 no intervalo. Real x esperado (± do acaso)')
def lin(n, q):
    if q.sum(): print(f"{n:44}{q.sum():6} | gols no 2ºT {(mf+ma)[q].mean():.2f} x {Eg[q].mean():.2f} ({(mf+ma)[q].sum()/Eg[q].sum()-1:+.0%}±{1/math.sqrt(Eg[q].sum()):.0%}) | +1 gol {z(um,E1,q)} | quem perde marca {z(marca,Em,q)} | empata/vira {z(emp,Ee,q)} | vira {z(vira,Ev,q)}")
lin('super favorito perdendo (até 1.40)', me <= 1.4); lin('favorito perdendo (1.41 a 1.80)', (me > 1.4) & (me <= 1.8)); lin('jogo equilibrado (ninguém até 1.80)', eq)
lin('  menor odd do jogo perdendo', eq & (me < ad)); lin('  maior odd do jogo perdendo', eq & (me > ad)); lin('  parelho mesmo (os dois 2.20 a 3.60)', (me >= 2.2) & (me <= 3.6) & (ad >= 2.2) & (ad <= 3.6))
lin('grande x grande', gr); lin('  equilibrado', gr & eq); lin('  sendo a menor odd', gr & eq & (me < ad)); lin('  sendo a maior odd', gr & eq & (me > ad)); lin('big six entre si', g6); lin('  equilibrado', g6 & eq); lin('  perdendo por 1', g6 & eq & (np.array([p[5] for p in P]) == 0)); lin('  perdendo por 2', g6 & eq & (np.array([p[5] for p in P]) == 1))
pt = np.array([p[12] for p in P]); r_ = eq & (me <= 3.6); print('\nregra: equilibrado, odd de quem perde até 3.60 (G grande, M médio, P pequeno = terço de baixo da tabela)')
lin('todos os portes', r_); lin('entre grandes e médios', r_ & np.isin(pt, ['GG', 'GM', 'MG', 'MM'])); lin('  grande perdendo de médio', r_ & (pt == 'GM')); lin('  médio perdendo de grande', r_ & (pt == 'MG')); lin('  médio x médio', r_ & (pt == 'MM')); lin('com algum pequeno', r_ & np.char.find(pt, 'P').__ge__(0))
