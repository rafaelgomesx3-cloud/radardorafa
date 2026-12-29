"""Calibra quanto o acréscimo previsto pelos lances muda a chance do canto limite (EFEITO) e compara a regra de hoje com a calibrada nas odds reais.
Tudo cruzado: pesos e efeito de uma metade dos jogos, usados na outra. Guarda a tabela de odds (rápido da 2ª vez em diante).
Uso: python backtest/calibrar_antes_da_placa.py <pasta dados> <radar-stats/dados/futebol/jogos>"""
import collections
import json
import math
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import canto_limite as cl  # noqa: E402
import cantos_odd_real as co  # noqa: E402
from acrescimo_sem_narracao import feats, hash_estavel, lances, resolver  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D, jogos = Path(sys.argv[1]), sys.argv[2]
FAIXA = {"1T": range(38, 45), "FT": range(83, 90)}
V = json.load(open(D / "cantos_minuto.json", encoding="utf-8"))
B = {str(x["id"]): x for f in Path(jogos).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
P = {i: lances(x) for n in (0, 1) for i, x in json.load(open(D / f"paradas_{n}.json", encoding="utf-8")).items() if i in V and i in B}
lg = lambda i: V[i]["lg"].split("/")[1]
ligas, lado = sorted({lg(i) for i in P}), {i: n % 2 for n, i in enumerate(sorted(P, key=hash_estavel))}
placar = lambda i, T: tuple(sum(m <= T for m in B[i][q]["min_gols"]) for q in "cf")
dif = lambda i, T: abs(placar(i, T)[0] - placar(i, T)[1])
lin = lambda i, q, T: feats(P[i][0], q, T, dif(i, T), lg(i), ligas) + [T == t for t in FAIXA[q][1:]]
W = {(q, z): resolver(*zip(*[(lin(i, q, T), P[i][1][q]) for i in P if lado[i] != z and q in P[i][1] for T in FAIXA[q]])) for q in FAIXA for z in (0, 1)}
C = {i: [e[1] for e in V[i]["ev"] if e[0] == "C"] for i in P}
FIM = {"1T": 45, "FT": 90}
L = []   # tempo, T, jogo, lado, acréscimo previsto, saiu
for q in FAIXA:
    for i in P:
        for T in FAIXA[q]:
            if any(l[0] == "verm" and l[1] <= T for l in P[i][0]) or dif(i, T) >= 3:
                continue
            L.append((q, T, i, lado[i], sum(a * b for a, b in zip(W[q, lado[i]], lin(i, q, T))), any(T < m <= FIM[q] for m in C[i])))
PREV = {(q, T, i): a for q, T, i, _, a, _ in L}


def chance(q, T, a, b, m):
    return 1 - math.exp(-max(-math.log(1 - cl.BASE[q][T]) + b * (a - m), .02))


def ajusta(q, z):
    X = [x for x in L if x[0] == q and x[3] != z]
    m = fmean(x[4] for x in X)
    nota = lambda b, c: sum(math.log(p if x[5] else 1 - p) for x in X for p in [chance(q, x[1], x[4], b, c)])
    return max(((nota(b / 100, m + c / 4), b / 100, m + c / 4) for b in range(0, 41, 2) for c in range(-4, 5)), key=lambda r: r[0])[1:]


E = {(q, z): ajusta(q, z) for q in FAIXA for z in (0, 1, 2)}
print("efeito por minuto de acréscimo e ponto neutro (metade A, metade B, todos); hoje:", cl.EFEITO, cl.ACR_MEDIA)
for q in FAIXA:
    print(" ", q, [tuple(round(x, 2) for x in E[q, z]) for z in (0, 1, 2)])
    for a, b in {"1T": ((-9, 2), (2, 3), (3, 4), (4, 99)), "FT": ((-9, 4), (4, 5), (5, 6), (6, 99))}[q]:
        r = [x for x in L if x[0] == q and a <= x[4] < b]
        print(f"   acréscimo {a} a {b}: {len({x[2] for x in r})} jogos | hoje a conta diz {fmean(chance(q, x[1], x[4], cl.EFEITO[q], cl.ACR_MEDIA[q]) for x in r):.0%}, calibrada {fmean(chance(q, x[1], x[4], *E[q, x[3]]) for x in r):.0%}, saiu {fmean(x[5] for x in r):.0%}")
tab = D / "antes_da_placa_odds.json"
if tab.exists():
    O = json.loads(tab.read_text(encoding="utf-8"))
else:
    G, _ = co.carregar([str(D / "historico" / f"parte{n}.json.gz") for n in (1, 2)], str(D / "cantos_minuto.json"), jogos)
    O = [[q, T, g["id"], casa, *s] for g in G if g["id"] in P for q in FAIXA for casa in ("bet365", "unibet", "pinnacle") for T in FAIXA[q] for s in [co.situacao(g, casa, q, T)] if s]
    tab.write_text(json.dumps(O), encoding="utf-8")
por = collections.defaultdict(dict)
for q, T, i, casa, odd, odd30, pc, saiu in O:
    if (q, T, i) in PREV:
        por[q, casa, i][T] = (odd, odd30, saiu)
REGRAS = [("hoje: acr 3/5+, valor 5 a 25%, odd 1,57+", False, {"1T": 3, "FT": 5}, .05, 1.57), ("calibrada, mesmas travas", True, {"1T": 3, "FT": 5}, .05, 1.57), ("calibrada, odd 1,50+", True, {"1T": 3, "FT": 5}, .05, 1.5),
          ("calibrada, valor 8%+", True, {"1T": 3, "FT": 5}, .08, 1.57), ("calibrada, acr 2,5/4,5+", True, {"1T": 2.5, "FT": 4.5}, .05, 1.57), ("calibrada, sem exigir acréscimo", True, {"1T": -9, "FT": -9}, .05, 1.57)]
for q in FAIXA:
    for casa in ("bet365", "unibet"):
        print(f"\n=== {q} {casa}, 1 aposta por jogo")
        for nome, nova, corte, ev, minimo in REGRAS:
            R = [[], []]
            for (q2, c2, i), ts in por.items():
                if (q2, c2) != (q, casa):
                    continue
                for T in sorted(ts):
                    a, (odd, o30, saiu) = PREV[q, T, i], ts[T]
                    p = chance(q, T, a, *(E[q, lado[i]] if nova else (cl.EFEITO[q], cl.ACR_MEDIA[q])))
                    if a >= corte[q] and minimo <= odd <= 3.5 and ev <= p * odd - 1 <= .25 + .15 * nova:
                        R[lado[i]].append((odd, saiu, o30, T))
                        break
            t = R[0] + R[1]
            n = [sum(o - 1 if w else -1 for o, w, *_ in r) for r in R]
            f = [(o, w) for _, w, o, _ in t if o]
            print(f"  {nome}: {co.conta([x[:2] for x in t])} | metades {n[0]:+.1f} e {n[1]:+.1f} | com a odd de 30 s depois {sum(o - 1 if w else -1 for o, w in f):+.1f} em {len(f)} | minutos {dict(sorted(collections.Counter(x[3] for x in t).items()))}")
