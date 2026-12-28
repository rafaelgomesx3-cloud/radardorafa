"""Over limite do 1º tempo (mais um gol até o intervalo, dos 15 aos 33'): ajusta a conta em metade dos jogos e confere na outra, nos dois sentidos.
Jogos de 2026/27 com a chance de Over 2.5 antes do jogo e o minuto de cada gol. Uso: python backtest/calibrar_1t.py <pasta football-data> <radar-stats/dados/futebol/jogos>"""
import csv
import io
import math
import random
import sys
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calibrar_futebol import jogos

MIN = range(15, 34)
lg = lambda p: math.log(p / (1 - p))


def linhas(G):
    """(jogo, minuto, chance de Over 2.5 antes, gols até aqui, saiu mais um até o intervalo?)"""
    return [(i, t, p, sum(m <= t for m in g), any(t < m <= 45 for m in g)) for i, (p, g) in enumerate(G) for t in MIN]


def peso_antigo(fd):
    """Peso do Over 2.5 medido nas temporadas ANTIGAS (gol no 1º tempo, pelo placar do intervalo): 1.820 jogos não bastam para fixá-lo."""
    V = []
    for f in Path(fd).glob("[0-9][0-9][0-9][0-9]_*.csv"):
        if f.stem.startswith("2627"):
            continue
        for r in csv.DictReader(io.StringIO(f.read_bytes().decode("utf-8-sig", "replace"))):
            try:
                x, y = next((1 / float(r[m]), 1 / float(r[n])) for m, n in (("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("BbAv>2.5", "BbAv<2.5"), ("B365>2.5", "B365<2.5")) if r.get(m) and r.get(n))
                if .2 < x / (x + y) < .92:
                    V.append((0, 0, x / (x + y), 0, int(r["HTHG"]) + int(r["HTAG"]) > 0))
            except (StopIteration, KeyError, ValueError, ZeroDivisionError, TypeError):
                pass
    w = ajustar(V, livres=(0, 2))
    return w[2], len(V)


def ajustar(R, c=None, livres=(0, 1, 2)):
    """chance = 1 - exp(-mu), mu = exp(a + b ln(47 - minuto) + c logit(over25)): máxima verossimilhança por Newton"""
    w = [math.log(.03), 1.0, .4 if c is None else c]
    if c is not None:
        livres = (0, 1)
    for _ in range(40):
        g, H = [0.0] * 3, [[0.0] * 3 for _ in range(3)]
        for _, t, p, _, y in R:
            x = (1, math.log(47 - t), lg(p))
            mu = math.exp(sum(a * b for a, b in zip(w, x)))
            q = 1 - math.exp(-mu)
            d = mu * ((1 - q) / q if y else -1)            # derivada do log da chance em relação ao expoente
            h = mu * mu * (1 - q) / q                      # informação esperada
            for i in range(3):
                g[i] += d * x[i]
                for j in range(3):
                    H[i][j] += h * x[i] * x[j]
        for i in {0, 1, 2} - set(livres):  # preso: não anda
            H[i], g[i] = [float(i == j) for j in range(3)], 0.0
            for j in livres:
                H[j][i] = 0.0
        A = [H[i] + [g[i]] for i in range(3)]
        for i in range(3):
            A[i] = [v / A[i][i] for v in A[i]]
            for j in range(3):
                if j != i:
                    A[j] = [v - A[j][i] * u for v, u in zip(A[j], A[i])]
        w = [a + A[i][3] for i, a in enumerate(w)]
    return w


def chance(w, t, p):
    return 1 - math.exp(-math.exp(w[0] + w[1] * math.log(47 - t) + w[2] * lg(p)))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    G = jogos(*sys.argv[1:3])
    R = linhas(G)
    ordem = list(range(len(G)))
    random.Random(1).shuffle(ordem)
    met = {j: k % 2 for k, j in enumerate(ordem)}
    c, n = peso_antigo(sys.argv[1])
    print(f"peso do Over 2.5 em {n} jogos de temporadas antigas: {c:.4f}")
    W = [ajustar([r for r in R if met[r[0]] == k], c) for k in (0, 1)]
    T = ajustar(R, c)
    print(len(G), "jogos | todos:", [round(x, 4) for x in T], "| metades:", [[round(x, 3) for x in w] for w in W])
    P = [(chance(W[1 - met[r[0]]], r[1], r[2]), r) for r in R]      # sempre a conta da OUTRA metade
    taxa = {t: fmean(r[4] for r in R if r[1] == t) for t in MIN}
    ll = lambda q, y: -math.log(q if y else 1 - q)
    print(f"erro da chance em jogos não vistos: conta {fmean(ll(p, r[4]) for p, r in P):.4f} | só a média do minuto {fmean(ll(taxa[r[1]], r[4]) for _, r in P):.4f}")

    def mostra(nome, v):
        n = len({r[0] for _, r in v})
        if n >= 40:
            s = {}
            for p, r in v:
                s.setdefault(r[0], []).append(r[4] - p)
            res = [sum(x) for x in s.values()]
            erro = 1.96 * math.sqrt(sum(x * x for x in res)) / len(v)
            print(f"  {nome:28}{n:5} jogos | disse {fmean(p for p, _ in v):.1%} saiu {fmean(r[4] for _, r in v):.1%} (margem ±{erro:.1%})")
    print("por minuto"), [mostra(f"{t}'", [x for x in P if x[1][1] == t]) for t in MIN]
    print("pela chance de Over 2.5 antes"), [mostra(f"{a:.0%} a {b:.0%}", [x for x in P if a <= x[1][2] < b]) for a, b in ((.2, .45), (.45, .5), (.5, .55), (.55, .6), (.6, .65), (.65, .95))]
    print("pela chance dita"), [mostra(f"{a:.0%} a {b:.0%}", [x for x in P if a <= x[0] < b]) for a, b in ((0, .3), (.3, .35), (.35, .4), (.4, .45), (.45, .5), (.5, .55), (.55, .6), (.6, 1))]
    print("pelos gols até ali"), [mostra(n, [x for x in P if f(x[1][3])]) for n, f in (("0 gol", lambda g: g == 0), ("1 gol", lambda g: g == 1), ("2 ou mais", lambda g: g >= 2))]
    print("odd justa / mínima com 5% (Over 2.5 antes: 45%, 55%, 65%)")
    for t in (15, 18, 21, 24, 27, 30, 33):
        print(f"  {t}' " + " | ".join(f"{chance(T, t, p):.0%} {1 / chance(T, t, p):.2f} / {1.05 / chance(T, t, p):.2f}" for p in (.45, .55, .65)))


if __name__ == "__main__":
    main()
