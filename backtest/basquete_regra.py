"""Filtro de qualidade do basquete ao vivo com odd REAL: total, handicap e pontos de um time (pedido do usuário, 29/12/2026: "faça o mesmo com os mercados do basquete,
só mexa na calibragem se for algo muito excepcional"). A chance é a do monitor (odd_propria.mista); aqui só se escolhe QUANDO alertar. Regra escolhida numa metade
dos jogos (alternados por data) e conferida na outra. Uma aposta por jogo e mercado, valor até 15%.
Uso: python backtest/basquete_regra.py tabela <temporada.json | el:pasta> <saida.json> <leve.json>...
     python backtest/basquete_regra.py regras <casa> <p|s|pt> <tabela.json>..."""
import functools
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
if sys.argv[1] == "tabela":
    import basquete_odd_real as b
    import odd_propria as op
    J, fora = b.preparar(sys.argv[2], sys.argv[4:])
    L = {i: j for x in sys.argv[4:] for i, j in json.load(open(x)).items()}
    el, out = sys.argv[2].startswith("el:"), []
    for i, reg in J:
        j = L[i]
        pre = next((j["pre"][c + "|p"][0] for c in ("pinnacle", "unibet", "bet365") if c + "|p" in j["pre"]), None)
        vant = next((v[0] for (g, _, _), v in b.LADO.items() if g == i and v), 0) if not reg else (b.LADO.get((i, reg[0][0], reg[0][1])) or (None,))[0]
        for t, casa, m, n, l, a, u, a3, u3, r in reg:
            pc, pv, _ = j["t"][str(t)]
            p = op.mista(n, a, u)
            for z, q, qn, o, o3 in ((1, p, n, a, a3), (-1, 1 - p, 1 - n, u, u3)):
                if 1.5 <= o <= 3.5 and -.05 <= q * o - 1 <= .15:
                    out.append([i, j["ini"][:10], j["c"], j["f"], t, casa, m, z, l, o, o3 or 0, round(q, 4), round(qn, 4), pc, pv, pre, vant, round(r * z, 1)])
    json.dump(out, open(sys.argv[3], "w"))
    sys.exit(print(len(J), "jogos", len(out), "linhas"))

casa, merc = sys.argv[2:4]
R = [r for x in sys.argv[4:] for r in json.load(open(x)) if r[5] == casa and (r[6] if r[6] in "ps" else "pt") == merc]
R.sort(key=lambda r: (r[1], r[0], r[4], r[6], -r[7]))
ids = list(dict.fromkeys(r[0] for r in R))
lado, el = {i: n % 2 for n, i in enumerate(ids)}, max(r[4] for r in R) < 40
FX = [(5, 37), (5, 19), (20, 29), (30, 37), (20, 37)] if el else [(6, 44), (6, 23), (24, 35), (36, 44), (24, 44)]


def sinal(r):
    """diferença de agora e vantagem de antes do jogo, do lado apostado (handicap) ou do time (pontos de um time)"""
    s = r[7] if r[6] == "s" else 1 if r[6] == "pc" else -1
    return (r[13] - r[14]) * s, (r[16] or 0) * s


def ritmo(r):
    return (r[13] + r[14]) / (r[15] * r[4] / (40 if el else 48)) if r[15] else 1


LADOS = {"os dois": lambda r: True, "Over": lambda r: r[7] == 1, "Under": lambda r: r[7] == -1} if merc != "s" else {
    "os dois": lambda r: True, "dá pontos": lambda r: r[8] * r[7] < 0, "recebe": lambda r: r[8] * r[7] > 0}
CTX = {"todos": lambda r: True, "jogo até 8 pts": lambda r: abs(r[13] - r[14]) <= 8, "10+ pts": lambda r: abs(r[13] - r[14]) >= 10}
CTX.update({"ritmo acima do esperado": lambda r: ritmo(r) >= 1.03, "ritmo abaixo": lambda r: ritmo(r) <= .97} if merc != "s" else
           {"favorito do pré perdendo": lambda r: sinal(r)[0] < 0 < sinal(r)[1] - 2, "favorito do pré ganhando": lambda r: sinal(r)[0] > 0 and sinal(r)[1] > 2, "zebra ganhando": lambda r: sinal(r)[0] > 0 and sinal(r)[1] < -2,
            "zebra perdendo": lambda r: sinal(r)[0] < 0 and sinal(r)[1] < -2})
REGRAS = [(f, l, n, v, o, c) for f in range(5) for l in LADOS for n in (0, .55, .6) for v in (0, .03, .04, .06) for o in ((1.5, 3.5), (1.5, 1.85), (1.7, 2.2)) for c in CTX]


@functools.lru_cache(None)
def parte(f, l, c):
    return [r for r in R if FX[f][0] <= r[4] <= FX[f][1] and LADOS[l](r) and CTX[c](r)]


@functools.lru_cache(None)
def todas(k):
    f, l, n, v, o, c = k
    feito, g = set(), []
    for r in parte(f, l, c):
        if r[11] * r[9] - 1 >= v and r[12] >= n and o[0] <= r[9] <= o[1] and (r[0], r[6]) not in feito:
            feito.add((r[0], r[6]))
            g.append(r)
    return g


ganho = lambda r, i=9: 0 if r[17] == 0 else r[i] - 1 if r[17] > 0 else -1
roda = lambda k, m=None: [r for r in todas(k) if m is None or lado[r[0]] == m]


def conta(g, i=9):
    l = [ganho(r, i) for r in g if r[i]]
    if len(l) < 5:
        return f"{len(l)} ap {sum(l):+.1f} un"
    return f"{len(l):3} ap {sum(x > 0 for x in l) / max(1, sum(x != 0 for x in l)):.0%} odd {fmean(r[i] for r in g if r[i]):.2f} {sum(l):+.1f} un ({fmean(l):+.1%} ±{1.96 * pstdev(l) / len(l) ** .5:.0%})"


def mostra(k):
    return f"{FX[k[0]][0]}-{FX[k[0]][1]}', {k[1]}, nossa {k[2]:.0%}+, valor {k[3]:.0%}+, odd {k[4][0]}-{k[4][1]}, {k[5]}"


roi = lambda g: fmean(ganho(r) for r in g)
print(f"\n===== {'EUROLEAGUE' if el else 'NBA'} {({'p': 'TOTAL', 's': 'HANDICAP', 'pt': 'PONTOS DE UM TIME'})[merc]} {casa}: {len(ids)} jogos, {len(REGRAS)} regras")
minimo = max(15, len(ids) // 15)
for m in (0, 1):
    V, vistos, n = sorted((k for k in REGRAS if len(roda(k, m)) >= minimo), key=lambda k: -roi(roda(k, m))), set(), 0
    for k in V:
        ch = tuple(r[0] for r in roda(k, m))
        if ch in vistos:
            continue
        vistos.add(ch)
        n += 1
        if n > 2:
            break
        print(f"metade {m + 1}: {mostra(k)}\n     escolhida {conta(roda(k, m))} | CONFERIDA {conta(roda(k, 1 - m))}")
    if V:
        print(f"   média das 30 melhores {fmean(roi(roda(k, m)) for k in V[:30]):+.1%} -> na outra {fmean(roi(roda(k, 1 - m)) for k in V[:30] if roda(k, 1 - m)):+.1%}")
print("--- por lado, faixa e contexto (valor 4%+)")
for k in [(f, l, 0, .04, (1.5, 3.5), "todos") for l in LADOS for f in range(5)] + [(f, l, 0, .04, (1.5, 3.5), c) for f in (0, 4) for l in list(LADOS)[1:] for c in list(CTX)[1:]]:
    g = roda(k)
    if len(g) >= 15:
        print(f"   {mostra(k).replace('nossa 0%+, ', '').replace(', odd 1.5-3.5', '')}: {conta(g)} | metades {sum(map(ganho, roda(k, 0))):+.1f}/{sum(map(ganho, roda(k, 1))):+.1f} | 30 s depois {conta(g, 10)}")
