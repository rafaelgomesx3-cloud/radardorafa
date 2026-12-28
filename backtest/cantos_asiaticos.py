"""Over ASIÁTICO de escanteios (soma dos dois times) e canto limite com o favorito perdendo: quantos ainda saem até o fim do jogo, com chance, devolução e odd justa.
A base sai de todos os jogos; o efeito do favorito perdendo é medido à parte e entra pela metade (poucos jogos). Ajusta numa metade e confere na outra.
Uso: python backtest/cantos_asiaticos.py <cantos_minuto.json> <pasta football-data> <radar-stats/dados/futebol/jogos>"""
import math
import random
import sys
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cantos_favorito_perdendo import jogos

MIN = tuple(range(45, 88, 3))


def nb(mu, k, n=25):
    """Chance de sair exatamente 0, 1, 2... escanteios: média mu, variância mu + mu²/k"""
    p, out = (k / (k + mu)) ** k, []
    for i in range(n):
        out.append(p)
        p *= (i + k) / (i + 1) * mu / (k + mu)
    return out


def media(w, t):
    return math.exp(w[0] + w[1] * math.log(96 - t))


def ajustar(R):
    """ln(média) = a + b ln(96 - minuto), por Newton (Poisson); k pela sobra de variância"""
    a, b = 0.0, 1.0
    for _ in range(40):
        g, h = [0, 0], [0, 0, 0]
        for r in R:
            x = math.log(96 - r[1])
            m = math.exp(a + b * x)
            g[0] += r[4] - m
            g[1] += (r[4] - m) * x
            h[0] += m
            h[1] += m * x
            h[2] += m * x * x
        d = h[0] * h[2] - h[1] ** 2
        a, b = a + (h[2] * g[0] - h[1] * g[1]) / d, b + (h[0] * g[1] - h[1] * g[0]) / d
    m = [media((a, b), r[1]) for r in R]
    sobra = sum((r[4] - x) ** 2 - x for r, x in zip(R, m))
    return a, b, min(200.0, sum(x * x for x in m) / sobra) if sobra > 0 else 200.0


def justa(p, falta):
    """Odd justa do over asiático que pede `falta` escanteios além dos já batidos (0.5, 0.75, 1, 1.25...). Linha .25/.75 = metade em cada vizinha"""
    partes = (falta,) if falta * 2 == int(falta * 2) else (falta - .25, falta + .25)
    ganha = fmean(sum(q for i, q in enumerate(p) if i > x) for x in partes)
    volta = fmean(p[int(x)] if x == int(x) else 0 for x in partes)
    return (1 - volta) / ganha, ganha, volta


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    G, _ = jogos(*sys.argv[1:4])
    R = []
    for i, (ev, o, gc, gf) in enumerate(G):
        fav = 1 if o[0] <= o[2] else -1
        for t in MIN:
            d = (sum(m <= t for m in gc) - sum(m <= t for m in gf)) * fav
            if abs(d) <= 2:
                R.append((i, t, min(o[0], o[2]), d, sum(e[0] == "C" and e[1] > t for e in ev)))
    ordem = list(range(len(G)))
    random.Random(1).shuffle(ordem)
    met = {j: n % 2 for n, j in enumerate(ordem)}
    atras = lambda r: r[2] <= 2 and r[3] < 0
    W = [ajustar([r for r in R if met[r[0]] == n]) for n in (0, 1)]
    T = ajustar(R)
    fator = lambda v, w: sum(r[4] for r in v) / sum(media(w, r[1]) for r in v)
    E = [fator([r for r in R if met[r[0]] == n and atras(r)], W[n]) for n in (0, 1)]
    A = [r for r in R if atras(r)]
    bruto = fator(A, T)
    print(len(G), "jogos;", len({r[0] for r in A}), "com o favorito (até 2.00) perdendo por 1 ou 2 | conta:", [round(x, 3) for x in T], "| efeito por metade:", [f"{e - 1:+.0%}" for e in E], f"| todos {bruto - 1:+.0%}")

    def confere(nome, v, usa):
        print(nome, f"({len({r[0] for r in v})} jogos)")
        for n in (1, 2, 3, 4):
            c = {}
            x = []
            for r in v:
                w = W[1 - met[r[0]]]
                f = 1 + (E[1 - met[r[0]]] - 1) / 2 if usa else 1
                q = 1 - sum(nb(media(w, r[1]) * f, w[2])[:n])
                x.append((q, r[4] >= n))
                c.setdefault(r[0], []).append((r[4] >= n) - q)
            e = 1.96 * math.sqrt(sum(sum(z) ** 2 for z in c.values())) / len(v)
            print(f"   mais {n}: disse {fmean(a for a, _ in x):.0%}, saiu {fmean(b for _, b in x):.0%} (margem ±{e:.0%}) | por minuto " + " ".join(
                f"{t}' {fmean(a for (a, _), r in zip(x, v) if r[1] == t):.0%}->{fmean(b for (_, b), r in zip(x, v) if r[1] == t):.0%}" for t in (45, 60, 72, 84)))
    confere("TODOS OS JOGOS", R, False)
    confere("FAVORITO PERDENDO, sem o efeito", A, False)
    confere("FAVORITO PERDENDO, com metade do efeito", A, True)
    f = 1 + (bruto - 1) / 2
    print(f"\nODD JUSTA com o favorito perdendo (média x {f:.2f}); em cima, quantos escanteios a linha pede além dos que já saíram")
    F = (.5, .75, 1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4.5)
    print("  min  média " + " ".join(f"{'+' + format(x, 'g'):>6}" for x in F))
    for t in (45, 51, 57, 63, 69, 75, 81, 84, 87):
        p = nb(media(T, t) * f, T[2])
        print(f"  {t}'  {media(T, t) * f:4.2f}  " + " ".join(f"{o:6.2f}" if o < 9 else "     -" for x in F for o in [justa(p, x)[0]]))


if __name__ == "__main__":
    main()
