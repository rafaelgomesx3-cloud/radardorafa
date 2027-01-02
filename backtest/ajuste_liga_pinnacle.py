"""Odd justa por campeonato aprendida com a PINNACLE AO VIVO (usuário, 02/01/2027: "temos que aplicar nessa regra a odd justa por campeonato"). O desvio da nossa conta contra a Pinnacle, liga a liga
(gols esperados: razão entre os dela e os nossos), aprendido numa metade dos jogos, melhora a chance na outra metade? Três jeitos: um fator só para todas, por liga, e só as ligas que destoam.
Só mede. Uso: python backtest/ajuste_liga_pinnacle.py <pasta dados do backtest>"""
import collections, json, math, random, sys
from pathlib import Path
from statistics import fmean, pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
from precificacao_futebol import MAIS, perda
import odd_propria as op
D = Path(sys.argv[1])
LG = {i: v["lg"].split("/")[-1] for i, v in json.loads((D / "cantos_minuto.json").read_text(encoding="utf-8")).items()}
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
semv = lambda v: (1 / v[0]) / (1 / v[0] + 1 / v[1])
CH = lambda mu, n: 1 - sum(math.exp(-mu) * mu ** j / math.factorial(j) for j in range(n))


def mu(p, n):
    a, b = .01, 6
    for _ in range(30):
        m = (a + b) / 2
        a, b = (m, b) if CH(m, n) < p else (a, m)
    return a


J = {}
for x in X:
    k = 1 if 46 <= x[1] <= 65 else 0 if 70 <= x[1] <= 80 else None
    q = k is not None and x[7].get(f"pinnacle|g|{k}")
    if q:
        p = MAIS(k + 1, x[1], x[4])
        J.setdefault(x[0], []).append((k, mu(p, k + 1), math.log(mu(semv(q), k + 1) / mu(p, k + 1)), p, x[8] >= k + 1, {c: x[7].get(f"{c}|g|{k}") for c in ("bet365", "unibet")}, semv(q), x[1]))
LI = collections.defaultdict(list)
for i, z in J.items():
    LI[LG[str(i)]].append(i)
m = {i: fmean(a[2] for a in z) for i, z in J.items()}
print(len(J), "jogos. Gols esperados da Pinnacle / nossos, por liga (1,00 = iguais) | faixa 46-65 e 70-80 | metade par e ímpar")
for lg, ii in sorted(LI.items(), key=lambda a: -fmean(m[i] for i in a[1])):
    if len(ii) < 15:
        continue
    f = lambda k: [fmean(a[2] for a in J[i] if a[0] == k) for i in ii if any(a[0] == k for a in J[i])]
    e = 1.96 * pstdev([m[i] for i in ii]) / len(ii) ** .5; g = math.exp(fmean(m[i] for i in ii))
    saiu = [fmean((a[4] - a[3]) for a in J[i]) for i in ii]
    print(f"  {lg:18} n{len(ii):3} {g:.3f} ±{g*e:.3f} | {math.exp(fmean(f(1))):.3f} {math.exp(fmean(f(0))):.3f} | {math.exp(fmean(m[i] for i in ii[::2])):.3f} {math.exp(fmean(m[i] for i in ii[1::2])):.3f} | saiu - nossa {100*fmean(saiu):+.1f} ±{196*pstdev(saiu)/len(saiu)**.5:.0f} pontos")
R, ids = random.Random(1), sorted(J)
S = collections.defaultdict(list)
for _ in range(60):
    R.shuffle(ids); h = len(ids) // 2
    for apr, prova in ((ids[:h], ids[h:]), (ids[h:], ids[:h])):
        g = fmean(m[i] for i in apr); C = collections.defaultdict(list)
        for i in apr:
            C[LG[str(i)]].append(m[i])
        liga = {l: (sum(z) + 8 * g) / (len(z) + 8) for l, z in C.items()}
        jeitos = {"fator único": lambda l: g, "por liga": lambda l: liga.get(l, g), "só México": lambda l: liga.get(l, 0) if l == "mex.1" else 0}
        for nome, f in jeitos.items():
            for k in (1, 0):
                d, r, dm = [], [], []
                for i in prova:
                    z = [a for a in J[i] if a[0] == k]
                    if not z:
                        continue
                    nv = [CH(a[1] * math.exp(f(LG[str(i)])), k + 1) for a in z]
                    d.append(fmean(perda(n, a[4]) - perda(a[3], a[4]) for n, a in zip(nv, z)))
                    dm.append(fmean(abs(n - a[6]) - abs(a[3] - a[6]) for n, a in zip(nv, z)))
                    t = [perda(op.mista(n, *a[5]["bet365"][:2]), a[4]) - perda(op.mista(a[3], *a[5]["bet365"][:2]), a[4]) for n, a in zip(nv, z) if a[5]["bet365"]]
                    if t:
                        r.append(fmean(t))
                S[nome, k].append((1e4 * fmean(d), 1e4 * fmean(r), 100 * fmean(dm)))
print("\nPROVA em jogos não vistos (erro da chance no resultado, x10.000; negativo = melhora) | nossa conta | robô com a bet365 | distância da Pinnacle em pontos")
for (nome, k), v in S.items():
    print(f"  {nome:12} {'over à frente' if k else 'over limite  '}: {fmean(a[0] for a in v):+.0f} (melhora em {sum(a[0] < 0 for a in v)}/{len(v)}) | {fmean(a[1] for a in v):+.0f} ({sum(a[1] < 0 for a in v)}/{len(v)}) | {fmean(a[2] for a in v):+.2f}")
print("\nALERTAS que mudariam na bet365, odd 1,50-3,50, valor 3%+ no over à frente e 0%+ no limite, sem olhar pressão; fator por liga aprendido nos OUTROS jogos")
tot = collections.defaultdict(lambda: (0, 0)); g = fmean(m.values())
for i in J:
    a, b = tot[LG[str(i)]]; tot[LG[str(i)]] = (a + m[i], b + 1)
for k, mn in ((1, .03), (1, 0), (0, 0)):
    for nome in ("hoje", "por liga", "só México"):
        ap = []
        for i, z in J.items():
            l = LG[str(i)]; a, b = tot[l]; f = (a - m[i] + 8 * g) / (b - 1 + 8)
            f = 0 if nome == "hoje" or nome == "só México" and l != "mex.1" else f
            for a in sorted((a for a in z if a[0] == k and a[5]["bet365"]), key=lambda a: a[7]):
                v = a[5]["bet365"]
                if 1.5 <= v[0] <= 3.5 and mn <= op.mista(CH(a[1] * math.exp(f), k + 1), v[0], v[1]) * v[0] - 1 <= .15:
                    ap.append((v[0] - 1 if a[4] else -1, l)); break
        u = [a for a, _ in ap]
        print(f"  {'à frente' if k else 'limite  '} {mn:.0%}+ {nome:10} {len(u):3} ap {sum(a > 0 for a in u)}V | {sum(u):+.1f} un {100*fmean(u) if u else 0:+.1f}% ±{196*pstdev(u)/len(u)**.5 if len(u) > 1 else 0:.0f}", dict(collections.Counter(l for _, l in ap).most_common(4)))
