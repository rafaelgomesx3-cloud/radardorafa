"""Times da NBA e as faixas do basquete ao vivo (pedido do usuário, 29/12/2026): quem faz mais pontos dos 36' ao fim e do 2º tempo, se a fama se repete na outra metade da
temporada e se a odd da Unibet já a conhece. Uso: python backtest/basquete_times.py <nba_2025-26.json> <tabela.json>..."""
import json
import sys
from collections import defaultdict
from statistics import fmean, pvariance

sys.stdout.reconfigure(encoding="utf-8")
J = sorted((j for j in json.load(open(sys.argv[1])).values() if j["q"] == 4 and len(j["m"]) >= 49), key=lambda j: j["d"])


def corr(p):
    x, y = [a for a, _ in p], [b for _, b in p]
    mx, my = fmean(x), fmean(y)
    return sum((a - mx) * (b - my) for a, b in p) / (sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y)) ** .5


def quadro(nome, T, n=4):
    p = [(fmean(v[::2]), fmean(v[1::2])) for v in T.values() if len(v) >= 10]
    s2, k = fmean(pvariance(v) for v in T.values()), fmean(len(v) for v in T.values())
    print(f"\n{nome}: {len(p)} times, ~{k:.0f} jogos cada | se repete? correlação entre metades {corr(p):+.2f} (acaso ±{1.96 / len(p) ** .5:.2f}) | margem por time ±{1.96 * (s2 / k) ** .5:.1f}")
    o = sorted(T, key=lambda t: -fmean(T[t]))
    f = lambda ts: ", ".join(f"{t} {fmean(T[t]):+.1f}" for t in ts)
    print("   mais: " + f(o[:n]) + "\n   menos: " + f(o[-n:]))


for nome, a, z in (("PONTOS DOS DOIS TIMES dos 36' ao fim", 36, 48), ("PONTOS DOS DOIS TIMES no 2º tempo", 24, 48)):
    T, g = defaultdict(list), fmean(sum(j["m"][z]) - sum(j["m"][a]) for j in J)
    for j in J:
        for t in (j["c"], j["f"]):
            T[t].append(sum(j["m"][z]) - sum(j["m"][a]) - g)
    quadro(f"{nome} (média {g:.1f})", T, 6)
T = defaultdict(list)
for j in J:
    m = j["m"]
    d = (m[48][0] - m[36][0]) - (m[48][1] - m[36][1])
    T[j["c"]].append(d)
    T[j["f"]].append(-d)
quadro("SALDO do último quarto", T, 6)
R = [r for x in sys.argv[2:] for r in json.load(open(x)) if r[5] == "unibet"]
for nome, m, a, z in (("total contra a linha da Unibet, 36-44'", "p", 36, 44), ("total contra a linha da Unibet, 24-35'", "p", 24, 35), ("handicap contra a linha da Unibet, 24-44'", "s", 24, 44)):
    U = {}
    for r in R:
        if r[6] == m and a <= r[4] <= z:
            U.setdefault(r[0], (r[2], r[3], r[17] * r[7]))       # sobra do Over (ou do mandante) na 1ª linha da faixa
    T = defaultdict(list)
    for c, f, s in U.values():
        T[c].append(s)
        T[f].append(s if m == "p" else -s)
    quadro(f"SOBRA no {nome} ({len(U)} jogos)", T)
