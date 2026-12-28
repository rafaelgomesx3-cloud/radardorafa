"""Favorito perdendo ao vivo: chance de ele ainda vencer ou empatar, pela nossa conta. Os gols esperados de cada time saem das odds de antes do jogo (1x2 e
Over 2.5); os que faltam caem com o minuto como em aovivo.chance_mais; quem perde ganha um fator medido. Ajusta em metade dos jogos e confere na outra.
Uso: python backtest/calibrar_favorito.py <pasta football-data> <radar-stats/dados/futebol/jogos>"""
import collections
import csv
import io
import json
import math
import random
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calibrar_futebol import LG, sim

F = [math.factorial(k) for k in range(13)]
P = lambda m: [math.exp(-m) * m ** k / F[k] for k in range(9)]


def ved(a, b, dif=0):
    """(vence, empata, perde) o time de gols esperados a, contra b, partindo de uma diferença"""
    x, y, r = P(a), P(b), [0, 0, 0]
    for i, p in enumerate(x):
        for j, q in enumerate(y):
            r[0 if i + dif > j else 1 if i + dif == j else 2] += p * q
    s = sum(r)
    return [v / s for v in r]


def gols_pre(h, a, o25):
    """Gols esperados de mandante e visitante que reproduzem o Over 2.5 e a diferença entre vitória e derrota"""
    lo, hi = .5, 7
    for _ in range(30):
        t = (lo + hi) / 2
        lo, hi = (t, hi) if 1 - math.exp(-t) * (1 + t + t * t / 2) < o25 else (lo, t)
    lo, hi = -t + .05, t - .05
    for _ in range(25):
        d = (lo + hi) / 2
        r = ved((t + d) / 2, (t - d) / 2)
        lo, hi = (d, hi) if r[0] - r[2] < h - a else (lo, d)
    return (t + d) / 2, (t - d) / 2


def jogos(fd, js):
    G = []
    for lg, cod in LG.items():
        a, b = Path(fd) / f"2627_{cod}.csv", next(iter(Path(js).glob(f"{lg}_*.json")), None)
        if not a.exists() or not b:
            continue
        O = collections.defaultdict(list)
        for r in csv.DictReader(io.StringIO(a.read_bytes().decode("utf-8-sig", "replace"))):
            try:
                d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
                x, y = next((1 / float(r[m]), 1 / float(r[n])) for m, n in (("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("B365>2.5", "B365<2.5")) if r.get(m) and r.get(n))
                o = next(tuple(1 / float(r[p + k]) for k in "HDA") for p in ("PS", "Avg", "B365") if all(r.get(p + k) for k in "HDA"))
                O[int(r["FTHG"]), int(r["FTAG"])].append((d, r["HomeTeam"], r["AwayTeam"], x / (x + y), o[0] / sum(o), o[2] / sum(o)))
            except (StopIteration, KeyError, ValueError, ZeroDivisionError):
                pass
        for x in json.loads(b.read_text(encoding="utf-8")):
            c, z = x["c"], x["f"]
            if len(c["min_gols"]) != c["gols"] or len(z["min_gols"]) != z["gols"]:
                continue
            d = datetime.fromisoformat(x["inicio"].replace("Z", "+00:00")).replace(tzinfo=None)
            k = max(((sim(c["time"], o[1]) + sim(z["time"], o[2]), o[3:]) for o in O[c["gols"], z["gols"]] if abs((o[0] - d).total_seconds()) < 36 * 3600), default=(0, 0))
            if k[0] > 1 and .2 < k[1][0] < .95:
                o25, h, a_ = k[1]
                G.append((*gols_pre(h, a_, o25), h, a_, c["min_gols"], z["min_gols"]))
    return G


def situacoes(G):
    """(jogo, minuto, gols esperados do favorito e do outro, diferença, chance de vencer antes, final do favorito 0 V 1 E 2 D)"""
    R = []
    for i, (mh, ma, h, a, gh, ga) in enumerate(G):
        f = h >= a
        x, y, gx, gy, p = (mh, ma, gh, ga, h) if f else (ma, mh, ga, gh, a)
        fim = 0 if len(gx) > len(gy) else 1 if len(gx) == len(gy) else 2
        for t in range(20, 81, 5):
            R.append((i, t, x, y, sum(m <= t for m in gx) - sum(m <= t for m in gy), p, fim))
    return R


def conta(r, k):
    falta = ((97 - r[1]) / 97) ** 1.0352
    x, y = r[2] * falta, r[3] * falta
    if r[4] < 0:
        x, y = x * k[0], y * k[1]
    return ved(x, y, r[4])


def melhor(R):
    """Fatores de quem perde e de quem ganha (só nos jogos com o favorito atrás), pela menor falha da chance"""
    v = [r for r in R if r[4] in (-1, -2)]
    return min(((a / 20, b / 20) for a in range(16, 29) for b in range(14, 27)), key=lambda k: -fmean(math.log(conta(r, k)[r[6]]) for r in v))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    G = jogos(*sys.argv[1:3])
    R = [r for r in situacoes(G) if r[4] in (-1, -2)]
    ordem = list(range(len(G)))
    random.Random(1).shuffle(ordem)
    met = {j: n % 2 for n, j in enumerate(ordem)}
    K = [melhor([r for r in R if met[r[0]] == n]) for n in (0, 1)]
    print(len(G), "jogos;", len({r[0] for r in R}), "com o favorito perdendo por 1 ou 2 | fatores (quem perde, quem ganha) por metade:", K, "| todos:", melhor(R))
    V = [(r, conta(r, K[1 - met[r[0]]]), conta(r, (1, 1))) for r in R]
    print(f"erro da chance em jogos não vistos: com fatores {-fmean(math.log(c[r[6]]) for r, c, _ in V):.4f} | sem {-fmean(math.log(c[r[6]]) for r, _, c in V):.4f}")

    def linha(n, v):
        g = len({r[0] for r, *_ in v})
        if g >= 40:
            e = [1.96 * math.sqrt(q * (1 - q) / g) for i in (0, 1) for q in [fmean(r[6] == i for r, *_ in v)]]
            print(f"  {n:34}{g:4} jogos | vence: disse {fmean(c[0] for _, c, _ in v):.0%} saiu {fmean(r[6] == 0 for r, *_ in v):.0%} (±{e[0]:.0%}) | empata: disse {fmean(c[1] for _, c, _ in v):.0%} saiu {fmean(r[6] == 1 for r, *_ in v):.0%} (±{e[1]:.0%})")
    for d in (-1, -2):
        linha(f"perdendo por {-d}", [x for x in V if x[0][4] == d])
        for t in (30, 45, 60, 70):
            linha(f"   por {-d}, aos {t}'", [x for x in V if x[0][4] == d and x[0][1] == t])
    for a, b in ((.33, .45), (.45, .55), (.55, .65), (.65, .95)):
        linha(f"chance antes {a:.0%} a {b:.0%}, por 1", [x for x in V if x[0][4] == -1 and a <= x[0][5] < b])
    for i, n in ((0, "vencer"), (1, "empatar")):
        print("  " + n + ", por chance dita: " + " | ".join(f"{fmean(c[i] for _, c, _ in v):.0%}->{fmean(r[6] == i for r, *_ in v):.0%} ({len({r[0] for r, *_ in v})} jogos)"
              for a in range(0, 6) for v in [[x for x in V if a / 10 <= x[1][i] < (a + 1) / 10]] if len({r[0] for r, *_ in v}) >= 40))


if __name__ == "__main__":
    main()
