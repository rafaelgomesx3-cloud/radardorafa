"""Over 1.5 por campeonato (usuário, 02/01/2027: "dependendo do campeonato a odd será menor - isso vc tem que mensurar"; "quanto mais over o campeonato, a odd será mais ajustada").
1) frequência e odd justa do Over 1.5 antes do jogo e no intervalo (1 gol / 0x0); 2) a conta de hoje (Over 2.5 da Pinnacle de antes do jogo) já acerta cada liga? fator por liga aprendido
numas temporadas melhora as que não viu? 3) margem e retorno do Over 2.5 por liga (a base não tem odd de Over 1.5). Só mede.
Uso: python backtest/over15_campeonato.py <football-data> <radar-stats/dados/futebol/jogos>"""
import collections, json, math, sys
from pathlib import Path
from statistics import fmean, pstdev
sys.path.insert(0, str(Path(__file__).resolve().parent))
from precificacao_futebol import MAIS, csvs, mu_ft, po, perda, razao
D = collections.defaultdict(list)
NOME = dict(E0="Premier League", E1="Championship", SP1="La Liga", I1="Serie A (Itália)", D1="Bundesliga", D2="2. Bundesliga", F1="Ligue 1", N1="Eredivisie", P1="Portugal", B1="Bélgica", T1="Turquia", SC0="Escócia")


def mu_pre(o):                      # gols do jogo que dão essa chance de Over 2.5
    a, b = .3, 9
    for _ in range(40):
        m = (a + b) / 2
        a, b = (m, b) if po(m, 3) < o else (a, m)
    return a


_m = {}
J = []
for t, lg, r, o, x, g in csvs(sys.argv[1]):
    if lg in NOME:
        k = round(o, 3)
        if k not in _m:
            _m[k] = po(mu_pre(k), 2)
        J.append((t, lg, r, o, g[0] + g[1], g[2] + g[3], _m[k]))
ic = lambda p, n: 1.96 * (p * (1 - p) / n) ** .5
print(len(J), "jogos. ANTES DO JOGO e NO INTERVALO, temporadas 23/24 em diante (saiu; odd justa = 1/chance) | conta = o que a nossa conta disse")
rec = [j for j in J if j[0] >= "2324"]
L = []
for lg in NOME:
    v = [j for j in rec if j[1] == lg]; u = [j for j in v if j[4] == 1]; z = [j for j in v if j[4] == 0]
    a, b, c = fmean(j[5] >= 2 for j in v), fmean(j[5] >= 2 for j in u), fmean(j[5] >= 2 for j in z)
    L.append((a, lg, len(v), b, len(u), c, len(z), fmean(j[6] for j in v), fmean(MAIS(1, 45, j[3]) for j in u), fmean(MAIS(2, 45, j[3]) for j in z)))
for a, lg, n, b, nb, c, nc, pa, pb, pc in sorted(L, reverse=True):
    print(f"{NOME[lg]:18} pré {a:.1%} ±{ic(a,n):.1%} odd {1/a:.2f} (conta {pa:.1%} {1/pa:.2f}) n{n} | 1 gol no int. {b:.1%} ±{ic(b,nb):.1%} odd {1/b:.2f} (conta {pb:.1%} {1/pb:.2f}) n{nb} | 0x0 {c:.1%} odd {1/c:.2f} (conta {pc:.1%} {1/pc:.2f}) n{nc}")
print("\nDENTRO da mesma liga, a odd justa muda pelo JOGO: 1 gol no intervalo, por chance de Over 2.5 de antes (todas as temporadas)")
for a, b in ((.3, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .67), (.67, .95)):
    v = [j for j in J if j[4] == 1 and a <= j[3] < b]; f = fmean(j[5] >= 2 for j in v)
    alto = [j[5] >= 2 for j in v if j[1] in ("D1", "N1", "D2")]; baixo = [j[5] >= 2 for j in v if j[1] in ("SP1", "I1", "F1", "P1", "E1", "SC0")]
    print(f"  {a:.0%}-{b:.0%}: saiu {f:.1%} (odd {1/f:.2f}) conta {fmean(MAIS(1,45,j[3]) for j in v):.1%} n{len(v)} | ligas mais over {fmean(alto):.1%} n{len(alto)} | ligas menos over {fmean(baixo):.1%} n{len(baixo)}")
ERAS = {"17-20": ("1718", "1819", "1920"), "20-23": ("2021", "2122", "2223"), "23-27": ("2324", "2425", "2526", "2627")}
print("\nGols do 2º tempo saiu/conta por liga e época (1,00 = conta certa)")
for lg in NOME:
    print(f"  {NOME[lg]:18}", " | ".join("{:.3f} ±{:.3f}".format(*razao([(j[5] - j[4], mu_ft(45, j[3])) for j in J if j[1] == lg and j[0] in ts])) for ts in ERAS.values()))
print("\nFator por liga aprendido nas OUTRAS épocas x conta de hoje: erro de 'sai mais 1' com 1 gol no intervalo, x10.000 (negativo = melhora)")
for e, ts in ERAS.items():
    F = collections.defaultdict(lambda: [150., 150.]); T = [0., 0.]
    for j in J:
        if j[0] not in ts and any(j[0] in x for x in ERAS.values()):
            s, m = j[5] - j[4], mu_ft(45, j[3]); F[j[1]][0] += s; F[j[1]][1] += m; T[0] += s; T[1] += m
    d = []
    for j in J:
        if j[0] in ts and j[4] == 1:
            m, f = mu_ft(45, j[3]) * 1.034, F[j[1]][0] / F[j[1]][1] / (T[0] / T[1])
            d.append(perda(1 - math.exp(-m * f), j[5] >= 2) - perda(1 - math.exp(-m), j[5] >= 2))
    print(f"  {e}: {1e4*fmean(d):+.1f} ±{1.96e4*pstdev(d)/len(d)**.5:.1f} n{len(d)}")
# ligas em 3 grupos pela frequência de Over 1.5 nas OUTRAS épocas (nunca na própria): o sinal do grupo se repete?
print("\nSaiu menos conta, em pontos de chance de Over 1.5, por grupo de ligas (grupo escolhido nas outras épocas)")
GR = {}
for e, ts in ERAS.items():
    f = sorted(NOME, key=lambda lg: -fmean(j[5] >= 2 for j in J if j[1] == lg and j[0] not in ts))
    GR.update({(e, lg): "mais over" if i < 4 else "meio" if i < 8 else "menos over" for i, lg in enumerate(f)})
EST = (("antes do jogo", lambda j: True, lambda j: j[6]), ("intervalo, 1 gol", lambda j: j[4] == 1, lambda j: MAIS(1, 45, j[3])), ("intervalo, 0x0", lambda j: j[4] == 0, lambda j: MAIS(2, 45, j[3])))
for nome, f, c in EST:
    print(" ", nome)
    for g in ("mais over", "meio", "menos over"):
        o = []
        for e in [*ERAS, None]:
            v = [(j[5] >= 2) - c(j) for j in J if f(j) and any(j[0] in ERAS[k] and GR[k, j[1]] == g for k in ERAS if e in (None, k))]
            o.append(f"{e or 'TODAS'} {100*fmean(v):+.1f} ±{196*pstdev(v)/len(v)**.5:.1f} (n{len(v)})")
        print(f"    {g:11}", " | ".join(o))
print("  Ajuste do grupo aprendido nas outras épocas, 1 gol no intervalo: erro x10.000 contra a conta de hoje (negativo = melhora)")
for e, ts in ERAS.items():
    a = {}
    for g in ("mais over", "meio", "menos over"):
        v = [((j[5] >= 2), MAIS(1, 45, j[3])) for j in J if j[4] == 1 and j[0] not in ts and GR[e, j[1]] == g]; a[g] = (sum(x[0] for x in v) - sum(x[1] for x in v)) / (len(v) + 300)
    d = [perda(min(.97, MAIS(1, 45, j[3]) + a[GR[e, j[1]]]), j[5] >= 2) - perda(MAIS(1, 45, j[3]), j[5] >= 2) for j in J if j[0] in ts and j[4] == 1]
    print(f"    {e}: {1e4*fmean(d):+.1f} ±{1.96e4*pstdev(d)/len(d)**.5:.1f} n{len(d)} ajustes", {k: f"{100*x:+.1f}" for k, x in a.items()})
print("\nOver 2.5 ANTES DO JOGO (23/24 em diante): margem da média das casas; retorno de apostar sempre no Over (média | melhor odd); x a Pinnacle sem margem: folga da bet365 e da melhor odd")
Q = []
for lg in NOME:
    A = []
    for j in rec:
        if j[1] != lg: continue
        r = j[2]
        try: av, au, mx, b3, p, pu = (float(r[k]) for k in ("Avg>2.5", "Avg<2.5", "Max>2.5", "B365>2.5", "P>2.5", "P<2.5"))
        except (KeyError, ValueError, TypeError): continue
        if min(av, au, mx, b3, p, pu) <= 1: continue
        q = (1 / p) / (1 / p + 1 / pu); w = j[5] >= 3
        A.append((1 / av + 1 / au - 1, av * w - 1, mx * w - 1, b3 * q - 1, mx * q - 1, b3 * q >= 1.02, w, mx * q >= 1.02))
    m = [fmean(x[k] for x in A) for k in range(8)]; Q.append((m, lg, len(A), 1.96 * pstdev([x[1] for x in A]) / len(A) ** .5))
for m, lg, n, e in sorted(Q, key=lambda x: -x[0][6]):
    print(f"  {NOME[lg]:18} over {m[6]:.1%} | margem {m[0]:.1%} | retorno {m[1]:+.1%} ±{e:.1%} | {m[2]:+.1%} | bet365 {m[3]:+.1%} melhor {m[4]:+.1%} | jogos com 2%+ no Over: bet365 {m[5]:.1%} melhor {m[7]:.1%} n{n}")
def cor(a, b):
    x, y = fmean(a), fmean(b); return sum((i - x) * (k - y) for i, k in zip(a, b)) / (sum((i - x) ** 2 for i in a) * sum((k - y) ** 2 for k in b)) ** .5
print("  correlação over da liga x margem", round(cor([q[0][6] for q in Q], [q[0][0] for q in Q]), 2), "| x folga da melhor odd", round(cor([q[0][6] for q in Q], [q[0][4] for q in Q]), 2), "| x frequência de 2%+ bet365", round(cor([q[0][6] for q in Q], [q[0][5] for q in Q]), 2))
print("\nOUTROS CAMPEONATOS, temporada 2026 com minuto dos gols (sem odd de antes): Over 1.5 no jogo | com 1 gol aos 46', 55' e 65'")
P = collections.defaultdict(list)
for a in Path(sys.argv[2]).glob("*.json"):
    for j in json.loads(a.read_text(encoding="utf-8")):
        g = sorted(j["c"]["min_gols"] + j["f"]["min_gols"])
        if j["dados"] and not j["prorrogacao"] and len(g) == j["c"]["gols"] + j["f"]["gols"]: P[a.stem.rsplit("_", 1)[0]].append(g)
for k, v in sorted(P.items(), key=lambda x: -fmean(len(g) >= 2 for g in x[1])):
    if len(v) < 60: continue
    a = fmean(len(g) >= 2 for g in v); s = []
    for t in (46, 55, 65):
        w = [len(g) >= 2 for g in v if sum(m <= t for m in g) == 1]; s.append(f"{t}' {fmean(w):.0%} ±{ic(fmean(w),len(w)):.0%} n{len(w)}")
    print(f"  {k:24} {a:.1%} ±{ic(a,len(v)):.1%} odd {1/a:.2f} n{len(v)} | " + " | ".join(s))
