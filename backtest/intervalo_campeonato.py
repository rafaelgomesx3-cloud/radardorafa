"""O intervalo de cada campeonato que cobrimos e o 2º tempo que veio depois (usuário, 02/01/2027: "puxe as stats dos campeonatos que cobrimos no intervalo - pra fundamentar melhor as entradas
do segundo tempo"). A) gols do 2º tempo por liga, nesta temporada e nas 3 anteriores, e contra a nossa conta; B) por placar do intervalo; C) chutes e escanteios do 1º tempo: preveem gols do 2º?
Só mede. Uso: python backtest/intervalo_campeonato.py <football-data> <radar-stats/dados/futebol/jogos> <pasta dados do backtest>"""
import collections, json, math, random, sys
from pathlib import Path
from statistics import fmean, pstdev
sys.path[:0] = [str(Path(__file__).resolve().parent)]
from precificacao_futebol import MAIS, mu_ft, csvs, perda
CSVL = {"E0": "eng.1", "E1": "eng.2", "SC0": "sco.1", "D1": "ger.1", "D2": "ger.2", "I1": "ita.1", "SP1": "esp.1", "F1": "fra.1", "N1": "ned.1", "B1": "bel.1", "P1": "por.1", "T1": "tur.1"}
ic = lambda v: 1.96 * pstdev(v) / len(v) ** .5
B = {}
for f in Path(sys.argv[2]).glob("*.json"):
    for x in json.loads(f.read_text(encoding="utf-8")):
        g = x["c"]["min_gols"], x["f"]["min_gols"]
        if len(g[0]) + len(g[1]) == x["c"]["gols"] + x["f"]["gols"]:
            B[str(x["id"])] = (f.stem.rsplit("_", 1)[0], [sum(m <= 45 for m in t) for t in g], sum(m > 45 for t in g for m in t))
V = collections.defaultdict(list)           # 3 temporadas fechadas: (placar do intervalo, gols do 2º, esperado pela nossa conta no intervalo)
for temp, liga, _, o, _, (h, a, fh, fa) in csvs(sys.argv[1]):
    if temp in ("2324", "2425", "2526") and liga in CSVL:
        V[CSVL[liga]].append(((h, a), fh + fa - h - a, mu_ft(46, o)))
T = collections.defaultdict(list)
for lg, h, s in B.values():
    T[lg].append((h, s))
D = Path(sys.argv[3]); M = json.loads((D / "cantos_minuto.json").read_text(encoding="utf-8"))
S = {i: (sum(e[0] == "S" and e[1] <= 45 for e in v["ev"]), sum(e[0] == "C" and e[1] <= 45 for e in v["ev"]), sum(e[0] == "S" and e[1] > 45 for e in v["ev"])) for i, v in M.items() if sum(e[0] == "S" for e in v["ev"]) >= 12 and i in B}
E = collections.defaultdict(list)
for i, s in S.items():
    E[B[i][0]].append(s)
print("A) POR CAMPEONATO | 2026/27: jogos, gols no 1º e no 2º tempo, % com 1+ e 2+ gols no 2º | 3 temporadas antes: gols no 2º, 1+, 2+, saiu/esperado pela nossa conta | 1º tempo: chutes, escanteios (jogos)")
LIG = sorted((l for l in T if len(T[l]) >= 40), key=lambda l: -fmean([s for _, s in T[l]] + [s for _, s, _ in V[l]]))
for l in LIG:
    t, v, e = T[l], V[l], E[l]
    s = [x[1] for x in t]
    a = f"  {l:26} {len(t):3} {fmean(sum(x[0]) for x in t):.2f} {fmean(s):.2f} ±{ic(s):.2f} {fmean(x >= 1 for x in s):.0%} {fmean(x >= 2 for x in s):.0%}"
    if v:
        q = [x[1] for x in v]
        a += f" | {len(v):4} {fmean(q):.2f} ±{ic(q):.2f} {fmean(x >= 1 for x in q):.0%} {fmean(x >= 2 for x in q):.0%} saiu/esp {sum(q)/sum(x[2] for x in v):.2f} ±{ic(q)/fmean(q):.2f}"
    print(a + (f" | {fmean(x[0] for x in e):.1f} {fmean(x[1] for x in e):.1f} ({len(e)})" if len(e) >= 30 else ""))
print("\nB) PLACAR DO INTERVALO, todas as ligas: % 1+ e 2+ gols no 2º | 3 temporadas (saiu/esperado) | 2026/27")
nome = lambda h: "0 x 0" if h == (0, 0) else "1 x 1" if h == (1, 1) else "2 x 2 ou mais" if h[0] == h[1] else f"{abs(h[0]-h[1])} de diferença, {sum(h)} gols" if abs(h[0] - h[1]) < 3 and sum(h) < 5 else "3+ de diferença ou 5+ gols"
P = collections.defaultdict(lambda: ([], []))
for z in V.values():
    for h, s, e in z:
        P[nome(h)][0].append((s, e))
for h, s in (x for z in T.values() for x in z):
    P[nome(tuple(h))][1].append(s)
for n, (v, t) in sorted(P.items(), key=lambda a: -len(a[1][0])):
    q = [x[0] for x in v]
    print(f"  {n:30} {len(v):5} {fmean(x >= 1 for x in q):.0%} {fmean(x >= 2 for x in q):.0%} saiu/esp {sum(q)/sum(x[1] for x in v):.2f} ±{ic(q)/fmean(q):.2f} | {len(t):4} {fmean(x >= 1 for x in t):.0%} {fmean(x >= 2 for x in t):.0%}" if t else n)
print("\n   LIGA x placar 0 x 0 e 1 gol no intervalo (3 temporadas + esta): % 2+ gols no 2º")
for l in LIG:
    c = [[s >= 2 for h, s in [x[:2] for x in V[l]] + T[l] if sum(h) == k] for k in (0, 1, 2)]
    if min(map(len, c)) >= 40:
        print(f"  {l:16} " + " | ".join(f"{k} gol(s): {fmean(z):.0%} ±{100*ic(z):.0f} ({len(z)})" for k, z in enumerate(c)))
print("\nC) CHUTES E ESCANTEIOS DO 1º TEMPO x gols do 2º (esperado = nossa conta aos 46', pela odd de antes do jogo)")
O = {str(x[0]): x[4] for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))}
J = [(i, S[i], B[i][2], mu_ft(46, O[i]), O[i], sum(B[i][1])) for i in S if i in O and abs(B[i][1][0] - B[i][1][1]) <= 2]
print(f"  {len(J)} jogos")
for k, n, cortes in ((0, "chutes", (0, 8, 11, 14, 99)), (1, "escanteios", (0, 3, 5, 7, 99))):
    for a, b in zip(cortes, cortes[1:]):
        z = [j for j in J if a <= j[1][k] < b]; r = sum(j[2] for j in z) / sum(j[3] for j in z)
        print(f"  {n} {a} a {b-1}: {len(z):3} jogos | 1+ {fmean(j[2] >= 1 for j in z):.0%} 2+ {fmean(j[2] >= 2 for j in z):.0%} | nossa conta 2+ {fmean(MAIS(2, 46, j[4]) for j in z):.0%} | saiu/esp {r:.2f} ±{ic([j[2] for j in z])/fmean(j[3] for j in z):.2f}")
R = random.Random(1)
X = [[1, (j[1][0] - 11) / 4, (j[1][1] - 4.5) / 2.4, j[5] - 1.2] for j in J]


def resolve(A, b):
    A = [r[:] + [c] for r, c in zip(A, b)]
    for i in range(len(A)):
        for k in range(len(A)):
            if k != i:
                f = A[k][i] / A[i][i]
                A[k] = [x - f * y for x, y in zip(A[k], A[i])]
    return [A[i][-1] / A[i][i] for i in range(len(A))]


def fit(idx, cols):
    """Poisson com o esperado da nossa conta como base; devolve (pesos, matriz da informação)."""
    w = [0.0] * len(cols)
    for _ in range(8):
        H = [[1e-9 + 10 * (a == b) for b in range(len(w))] for a in range(len(w))]; g = [-10 * v for v in w]
        for i in idx:
            x = [X[i][c] for c in cols]; mu = J[i][3] * math.exp(sum(a * b for a, b in zip(w, x))); d = J[i][2] - mu
            for a in range(len(w)):
                g[a] += x[a] * d
                for b in range(len(w)):
                    H[a][b] += mu * x[a] * x[b]
        w = [a + b for a, b in zip(w, resolve(H, g))]
    return w, H


w, H = fit(range(len(J)), range(4))
se = [1.96 * resolve(H, [float(i == k) for i in range(4)])[k] ** .5 for k in range(4)]
print("  efeito nos gols do 2º:", ", ".join(f"{n} {100*(math.exp(a)-1):+.0f}% ±{100*b:.0f}" for n, a, b in zip(("nível", "4 chutes a mais", "2,4 escanteios a mais", "1 gol a mais no 1º"), w, se)))
po = lambda mu, k: 1 - math.exp(-mu) * (1 if k == 1 else 1 + mu)
for nome_, cols in (("só nível", [0]), ("chutes", [0, 1]), ("escanteios", [0, 2]), ("tudo", [0, 1, 2, 3])):
    g = {1: [], 2: []}
    for _ in range(30):
        o = list(range(len(J))); R.shuffle(o); a, b = o[::2], o[1::2]
        for p, q in ((a, b), (b, a)):
            ww, _h = fit(p, cols); mu = {i: J[i][3] * math.exp(sum(c * X[i][k] for c, k in zip(ww, cols))) for i in q}
            for k in (1, 2):
                g[k].append(1e4 * fmean(perda(po(mu[i], k), J[i][2] >= k) - perda(po(J[i][3], k), J[i][2] >= k) for i in q))
    print(f"  PROVA {nome_:10} erro em jogos não vistos x10.000 (negativo = melhora): 1+ gol {fmean(g[1]):+.0f} ({sum(x < 0 for x in g[1])}/60) | 2+ gols {fmean(g[2]):+.0f} ({sum(x < 0 for x in g[2])}/60)")
