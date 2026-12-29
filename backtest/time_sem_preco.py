"""NBA, pontos de um time SEM PREÇO (Over, 24 a 44'): simula o alerta de aovivo_nba._time_sem_preco e a pessoa conferindo na casa.
A linha da casa é estimada pelo total e pelo handicap; a pessoa só entra se a odd de verdade for igual ou maior que a mínima dita para aquela linha.
Uso: python backtest/time_sem_preco.py <temporada.json> <leve.json>..."""
import collections
import sys
from statistics import fmean, median

import basquete_odd_real as b
import odd_propria as op

sys.stdout.reconfigure(encoding="utf-8")
J, _ = b.preparar(sys.argv[1], sys.argv[2:])
print(len(J), "jogos")
print("\nOver de um time com a odd na mão (mistura), por tamanho do valor: discordar muito da casa é ruim?")
for casa in ("unibet", "pinnacle", "bet365"):
    for lo, hi in ((.03, .06), (.06, .10), (.10, .15), (.15, .25), (.25, 9)):
        ap = [x for x in b.apostar([(i, [r for r in reg if r[2] != "p" and r[2] != "s"]) for i, reg in J], casa, "pt", op.mista, lo, hi, faixa=(24, 44)) if x[3] == 1]
        b.linha(f"{casa} valor {lo:.0%} a {hi:.0%}", ap)
# estimativa da linha do time pela casa que dá total e handicap (a Unibet é a mais parecida com a BetRivers)
D = collections.defaultdict(dict)
for i, reg in J:
    for t, c, m, n, lin, a, o, a30, b30, r in reg:
        D[i, t, c][m] = (n, lin, a, o, r)
erro, regras = collections.defaultdict(list), {}
for (i, t, c), x in D.items():
    if "p" in x and "s" in x:
        for k, s in (("pc", -1), ("pf", 1)):
            if k in x:
                erro[c].append(x[k][1] - (x["p"][1] + s * x["s"][1]) / 2)
for c, e in erro.items():
    print(f"linha do time estimada x real, {c}: diferença média {fmean(e):+.1f}, erro mediano {median(abs(z) for z in e):.1f} pontos ({len(e)})")
centro = lambda n, lin, t: lin + op.math.sqrt(2) * op.margem("time", t / 12) * inv(2 * n - 1)


def inv(y):
    a, z = -4, 4
    for _ in range(40):
        m = (a + z) / 2
        a, z = (m, z) if op.math.erf(m) < y else (a, m)
    return a


print("\nALERTA SEM PREÇO (linha estimada pela Unibet), 1 por jogo; a pessoa olha a casa no mesmo minuto")
for folga in (1.03, 1.06, 1.10):
    for teto in (1.75, 1.87, 1.95, 2.05):
        al, ent = 0, collections.defaultdict(list)
        for i, reg in J:
            for t in range(24, 45):
                x, op_ = D.get((i, t, "unibet"), {}), []
                if "p" not in x or "s" not in x:
                    continue
                for k, s in (("pc", -1), ("pf", 1)):
                    if k not in x or not .031 < x[k][0] < .969:
                        continue
                    casa, meu = (x["p"][1] + s * x["s"][1]) / 2, centro(x[k][0], x[k][1], t)
                    def minima(l):
                        u = op.chance_basquete("time", casa, l, t / 12)
                        return folga / op.mista(op.chance_basquete("time", meu, l, t / 12), 1 / u, 1 / (1 - u))
                    l = casa // 1 + .5
                    if minima(l) <= teto and meu > l:
                        op_.append((minima(l), k, minima))
                if op_:
                    al += 1
                    _, k, minima = min(op_, key=lambda z: z[0])
                    for c in ("unibet", "pinnacle", "bet365"):
                        y = D.get((i, t, c), {}).get(k)
                        if y and y[2] >= max(1.5, minima(y[1])):
                            ent[c].append((y[2], 0 if y[4] == 0 else y[2] - 1 if y[4] > 0 else -1, 0, 1, 0, 0, 0))
                    break
        print(f" folga {folga:.2f}, alerta se a mínima for até {teto:.2f}: {al} alertas em {len(J)} jogos")
        for c, ap in ent.items():
            b.linha(f"     entrou na {c}", ap)
