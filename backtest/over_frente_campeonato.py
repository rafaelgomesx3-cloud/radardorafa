"""Over à frente (MAIS 2 gols a partir do placar do momento, 2º tempo, 46 a 65') por campeonato. É isto que o usuário chama de "over 1.5" (02/01/2027); mais 1 gol é over limite.
1) saiu x conta por liga no intervalo, 3 épocas; 2) odd justa por minuto; 3) odds reais (gols_odd_real): retorno por faixa de valor. Só mede.
Uso: python backtest/over_frente_campeonato.py <pasta dados do backtest> <radar-stats/dados/futebol/jogos>"""
import collections, json, math, sys
from pathlib import Path
from statistics import fmean, pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
from precificacao_futebol import MAIS, csvs, perda
import odd_propria as op
D, JS = Path(sys.argv[1]), Path(sys.argv[2])
NOME = dict(E0="Premier League", E1="Championship", SP1="La Liga", I1="Serie A (Itália)", D1="Bundesliga", D2="2. Bundesliga", F1="Ligue 1", N1="Eredivisie", P1="Portugal", B1="Bélgica", T1="Turquia", SC0="Escócia")
ERAS = {"17-20": ("1718", "1819", "1920"), "20-23": ("2021", "2122", "2223"), "23-27": ("2324", "2425", "2526", "2627")}
EP = {t: e for e, ts in ERAS.items() for t in ts}
J = [(EP[t], lg, o, g[2] + g[3] - g[0] - g[1], abs(g[0] - g[1]), g[0] + g[1]) for t, lg, _, o, _, g in csvs(D / "football-data") if t in EP and lg in NOME]
J = [(*j, MAIS(2, 45, j[2])) for j in J if j[4] <= 2]
ic = lambda v: 196 * pstdev(v) / len(v) ** .5
print(len(J), "jogos com até 2 gols de diferença no intervalo. 2+ gols no 2º tempo: saiu x conta, 23/24 em diante | erro em pontos por época")
L = []
for lg in NOME:
    v = [j for j in J if j[1] == lg and j[0] == "23-27"]
    L.append((fmean(j[3] >= 2 for j in v), lg, fmean(j[6] for j in v), len(v)))
for a, lg, c, n in sorted(L, reverse=True):
    e = [[(j[3] >= 2) - j[6] for j in J if j[1] == lg and j[0] == k] for k in ERAS]
    print(f"  {NOME[lg]:18} saiu {a:.1%} odd {1/a:.2f} | conta {c:.1%} odd {1/c:.2f} n{n} | " + " | ".join(f"{100*fmean(x):+.1f} ±{ic(x):.1f}" for x in e))
print("Fator por liga aprendido nas outras épocas: erro x10.000 contra a conta (negativo = melhora); TODAS as ligas juntas, erro em pontos")
for e in ERAS:
    a = {}
    for lg in NOME:
        v = [(j[3] >= 2) - j[6] for j in J if j[1] == lg and j[0] != e]; a[lg] = sum(v) / (len(v) + 1000)
    T = [j for j in J if j[0] == e]; d = [perda(j[6] + a[j[1]], j[3] >= 2) - perda(j[6], j[3] >= 2) for j in T]; r = [(j[3] >= 2) - j[6] for j in T]
    print(f"  {e}: {1e4*fmean(d):+.1f} ±{100*ic(d):.1f} | nível {100*fmean(r):+.1f} ±{ic(r):.1f} n{len(T)}")
G = collections.defaultdict(list)
for j in J: G[min(3, j[5])].append((j[3] >= 2, j[6]))
print("Por gols no 1º tempo:", " | ".join(f"{k}: saiu {fmean(x for x, _ in v):.1%} conta {fmean(y for _, y in v):.1%}" for k, v in sorted(G.items())))
print("\nODD JUSTA de mais 2 gols por minuto, no jogo médio da liga (Over 2.5 médio de antes do jogo)")
O = {NOME[lg]: fmean(j[2] for j in J if j[1] == lg and j[0] == "23-27") for lg in NOME}
for k, n in {"ksa.1": "Liga Saudita*", "bra.1": "Brasileirão A*", "bra.2": "Brasileirão B*", "arg.1": "Argentina*", "usa.1": "MLS*", "mex.1": "México*", "uefa.champions": "Champions*", "uefa.europa": "Europa League*", "uefa.europa.conf": "Conference*"}.items():
    v = [j["c"]["gols"] + j["f"]["gols"] >= 3 for a in JS.glob(k + "_*.json") for j in json.loads(a.read_text(encoding="utf-8")) if not j["prorrogacao"]]
    O[n] = (sum(v) + 31) / (len(v) + 60)
for n, o in sorted(O.items(), key=lambda x: -x[1]):
    print(f"  {n:18} {o:.1%} | " + " | ".join(f"{m}' {1/MAIS(2, m, o):.2f}" for m in (46, 50, 55, 60, 65)))
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if 46 <= x[1] <= 65 and abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
print(f"\nODDS REAIS, mais 2 gols, 46 a 65', {len({x[0] for x in X})} jogos; 1 aposta por jogo; odd 1,50 a 3,50; n últimos campos de exemplo {X[0][4:7]} {X[0][8:]}")
for casa in ("unibet", "bet365", "pinnacle"):
    for nome, f in (("tudo", lambda p, m, od, o: True), ("liga/jogo over (Over 2.5 55%+)", lambda p, m, od, o: o >= .55), ("menos de 55%", lambda p, m, od, o: o < .55), ("nossa conta 3 a 15%", lambda p, m, od, o: .03 <= p * od - 1 <= .15), ("nossa+casa 0%+", lambda p, m, od, o: 0 <= m * od - 1 <= .15), ("nossa+casa 3%+ (regra)", lambda p, m, od, o: .03 <= m * od - 1 <= .15)):
        fe, r, mg = set(), [], []
        for x in X:
            v = x[7].get(f"{casa}|g|1")
            if x[0] in fe or not v or not 1.5 <= v[0] <= 3.5: continue
            p = MAIS(2, x[1], x[4]); m = op.mista(p, v[0], v[1])
            if f(p, m, v[0], x[4]): fe.add(x[0]); r.append((v[0], x[8] >= 2, p)); mg.append(1 / v[0] + 1 / v[1] - 1)
        if len(r) < 5: print(f"  {casa:9} {nome:32} {len(r)} apostas"); continue
        g = [o - 1 if w else -1 for o, w, _ in r]
        print(f"  {casa:9} {nome:32} {len(r):4} ap | saiu {fmean(x[1] for x in r):.0%} dizia {fmean(x[2] for x in r):.0%} | odd {fmean(x[0] for x in r):.2f} margem {fmean(mg):.1%} | {sum(g):+.1f} un {100*fmean(g):+.1f}% ±{ic(g):.1f}")
