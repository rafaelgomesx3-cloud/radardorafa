"""NBA ao vivo sem o plano GOAT: em que minutos gastar os créditos grátis da The Odds API? (29/12/2026). 1 crédito = 1 mercado (total ou handicap).
Nossa conta (mistura 4% a 15%, projeção a favor, filtro nba_filtro), odd real da Unibet, 1 aposta por jogo e mercado; para de ler quando aposta.
Créditos contados por jogo, SEM dividir entre jogos simultâneos (na prática custa menos). Uso: python backtest/nba_creditos.py <tabela.json>..."""
import json
import sys
from collections import defaultdict
from itertools import combinations
from statistics import fmean, pstdev

sys.stdout.reconfigure(encoding="utf-8")
R = [r for x in sys.argv[1:] for r in json.load(open(x))]
s = lambda r: ((r[13] - r[14]) * r[7], (r[16] or 0) * r[7])
OK = {"p": lambda r: r[4] >= (24 if r[7] == 1 else 36), "s": lambda r: r[8] * r[7] < 0 or (s(r)[0] < 0 and s(r)[1] < 0)}
ids = sorted({(r[1], r[0]) for r in R if r[5] == "unibet"})
V, PL = defaultdict(list), {}
for r in R:
    PL[r[0], r[4]] = (r[13], r[14], r[15])
    if r[5] == "unibet" and r[6] in "ps" and 24 <= r[4] <= 44 and .04 <= r[11] * r[9] - 1 and r[12] >= .5 and OK[r[6]](r):
        V[r[0], r[6], r[4]].append(r)


def ritmo(i, t, m):
    x = PL.get((i, t))
    return bool(x) and (m == "s" and abs(x[0] - x[1]) <= 15 or m == "p" and bool(x[2]) and abs((x[0] + x[1]) / (x[2] * t / 48) - 1) >= .03)


def rodar(m, mins, porta=None):
    cred, ap = 0, {}
    for n, (_, i) in enumerate(ids):
        for t in mins:
            if porta and not porta(i, t, m):
                continue
            cred += 1
            if v := V.get((i, m, t)):
                r = max(v, key=lambda r: r[11] * r[9])
                ap[n] = [0 if r[17] == 0 else o - 1 if r[17] > 0 else -1 for o in (r[9], r[10]) if o]
                break
    return cred, ap


def linha(rot, cred, ap):
    g, d = [v[0] for v in ap.values()], [v[1] for v in ap.values() if len(v) == 2]
    if len(g) < 15:
        return print(f"   {rot:34} {len(g)} ap")
    h = [sum(v[0] for n, v in ap.items() if n % 2 == k) for k in (0, 1)]
    print(f"   {rot:34} {cred / len(ids):5.2f} créd/jogo | {len(g):3} ap {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):.0%} {sum(g):+6.1f} un ({fmean(g):+.1%} ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) metades {h[0]:+.1f}/{h[1]:+.1f} | por 100 créditos {sum(g) / cred * 100:+.1f} | 30 s {sum(d):+.1f} em {len(d)}")


print(len(ids), "jogos")
for m, nome in (("p", "TOTAL"), ("s", "HANDICAP")):
    print("\n" + nome)
    for rot, mins in (("todo minuto 24-44", range(24, 45)), ("todo minuto 36-44", range(36, 45)), ("24-44 de 4 em 4", range(24, 45, 4)), ("36, 39, 42", (36, 39, 42)), ("30, 36, 42", (30, 36, 42))) + tuple((f"só aos {t}", (t,)) for t in (24, 27, 30, 33, 36, 38, 40, 42, 44)):
        linha(rot, *rodar(m, mins))
        if len(mins) > 1:
            linha("   só com a porta (ritmo/placar)", *rodar(m, mins, ritmo))
    # escolhido numa metade, conferido na outra: o melhor par de minutos por crédito
    for k in (0, 1):
        def lucro(mins, z):
            c, ap = rodar(m, mins)
            return sum(v[0] for n, v in ap.items() if n % 2 == z)
        op = [c for q in (1, 2) for c in combinations(range(24, 45, 2), q)]
        b = max(op, key=lambda c: lucro(c, k) / len(c))
        print(f"   melhor por crédito na metade {k + 1}: {b} = {lucro(b, k):+.1f} un; na outra metade {lucro(b, 1 - k):+.1f} un")
