"""Favorito perdendo: vale apostar na vitória ou no empate dele? (pedido do usuário, 28/12/2026) Odds reais com o jogo rolando (bet365, Unibet, Pinnacle).
Conta própria: gols que faltam (Poisson) pelas odds da Pinnacle antes do jogo e pelo tempo restante, com os ajustes medidos na outra metade dos jogos.
1º: python backtest/favorito_perdendo_1x2.py tabela <pasta dados> <jogos> <1|2>  (um por parte, em paralelo)   2º: ... medir <pasta dados>"""
import collections
import json
import math
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import cantos_odd_real as co  # noqa: E402
from acrescimo_sem_narracao import hash_estavel, lances  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[2])
CASAS = ("bet365", "unibet", "pinnacle")
pois = lambda k, m: math.exp(-m) * m ** k / math.factorial(k)


def justa(o):
    s = sum(1 / x for x in o)
    return [1 / x / s for x in o]


def placar_final(lf, la, dif):
    """(vence, empata) do favorito que está `dif` gols atrás, faltando lf e la gols esperados"""
    v = e = 0
    for i in range(9):
        for j in range(9):
            p = pois(i, lf) * pois(j, la)
            v += p * (i - j > dif)
            e += p * (i - j == dif)
    return v, e


def medias(pf, pe):
    """gols esperados (favorito, adversário) que dão a vitória e o empate do pré-jogo"""
    return min(((a / 20, b / 20) for a in range(10, 80) for b in range(4, 50)), key=lambda m: sum((x - y) ** 2 for x, y in zip(placar_final(*m, 0), (pf, pe))))


def tabela(jogos, n):
    P = {i: lances(x)[0] for k in (0, 1) for i, x in json.load(open(D / f"paradas_{k}.json", encoding="utf-8")).items()}
    G, _ = co.carregar([str(D / "historico" / f"parte{n}.json.gz")], str(D / "cantos_minuto.json"), jogos)
    out = []
    for g in G:
        o = g["odds"].get("pinnacle", {})
        x = [co.preco(o.get(f"x|0.0|{k}") or [[0, 0]], 0) for k in ("home", "draw", "away")]
        if not all(x) or min(x[0], x[2]) > 2:
            continue
        p = justa(x)
        casa = x[0] <= x[2]
        pf, pe, odd = (p[0], p[1], x[0]) if casa else (p[2], p[1], x[2])
        mf, ma = medias(pf, pe)
        gols, final = sorted(g["gc"] + g["gf"]), (len(g["gc"]), len(g["gf"]))
        fd = (final[0] - final[1]) * (1 if casa else -1)
        for T in range(12, 76):
            a = co.placar(g, T)
            d = (a[1] - a[0]) * (1 if casa else -1)
            if d not in (1, 2) or any(T - 3 < m <= T + 1 for m in gols) or 44 <= T <= 47:
                continue       # gol há menos de 3 min ou no minuto seguinte: o relógio do histórico erra até ~1 min, e a odd poderia já saber do gol
            t = co.real(g, "1T" if T <= 45 else "FT", T)
            verm = [l for l in P.get(g["id"], []) if l[0] == "verm" and l[1] <= T]
            if t is None or verm:
                continue
            q, r = ("c", "f") if casa else ("f", "c")
            ch = [sum(T - 10 < m <= T and l == z for m, l in g["pr"]) for z in (q, r)]
            od = {}
            for c in CASAS:
                h = g["odds"].get(c, {})
                v = [co.preco(h.get(f"x|0.0|{k}") or [[0, 0]], t) for k in (("home", "draw", "away") if casa else ("away", "draw", "home"))]
                if all(y > 1 for y in v) and v[0] > v[2] * (1 if d == 2 or T > 60 else .4) and 1.0 < sum(1 / y for y in v) < 1.2:
                    od[c] = v
            out.append([g["id"], T, d, odd, mf, ma, ch, od, fd, g["exato"] or T <= 45])
    (D / f"favorito_perdendo_{n}.json").write_text(json.dumps(out), encoding="utf-8")
    print(n, len(G), "jogos,", len({x[0] for x in out}), "com favorito até 2,00 perdendo,", len(out), "minutos")


def medir():
    X = [x for n in (1, 2) for x in json.loads((D / f"favorito_perdendo_{n}.json").read_text(encoding="utf-8"))]
    lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
    resta = lambda T: ((96 - T) / 96) ** .9

    def conta(x, kf, ka):
        return placar_final(x[4] * resta(x[1]) * kf, x[5] * resta(x[1]) * ka, x[2])
    fixos = [x for x in X if x[1] % 5 == 0]

    def ajusta(z):
        Y = [x for x in fixos if lado[x[0]] != z]
        def nota(k):
            s = 0
            for x in Y:
                v, e = conta(x, *k)
                s += math.log(max(v if x[8] > 0 else e if x[8] == 0 else 1 - v - e, 1e-6))
            return s
        return max(((a / 10, b / 10) for a in range(7, 15) for b in range(7, 15)), key=nota)
    K = [ajusta(0), ajusta(1)]
    print("ajuste dos gols que faltam (favorito, adversário), por metade:", K)
    C = {(x[0], x[1]): conta(x, *K[lado[x[0]]]) for x in X}
    print(len(lado), "jogos com favorito perdendo")
    print("\nCHANCE x O QUE ACONTECEU (de 5 em 5 min)")
    for nome, f in (("super favorito (até 1,50) perdendo por 1", lambda x: x[3] <= 1.5 and x[2] == 1), ("favorito (1,51 a 2,00) por 1", lambda x: x[3] > 1.5 and x[2] == 1), ("por 2 gols", lambda x: x[2] == 2)):
        for a, b in ((12, 44), (48, 60), (61, 75)):
            y = [x for x in fixos if f(x) and a <= x[1] <= b and "pinnacle" in x[7]]
            if y:
                pin = [justa(x[7]["pinnacle"]) for x in y]
                print(f"  {nome}, {a}-{b}': {len({x[0] for x in y}):3} jogos | vence: Pinnacle {fmean(p[0] for p in pin):.0%}, nossa {fmean(C[x[0], x[1]][0] for x in y):.0%}, venceu {fmean(x[8] > 0 for x in y):.0%} | empata: {fmean(p[1] for p in pin):.0%}, {fmean(C[x[0], x[1]][1] for x in y):.0%}, empatou {fmean(x[8] == 0 for x in y):.0%}")
    pressao = lambda x: x[6][0] >= 3 and x[6][0] > x[6][1]
    print("\nAPOSTAS, 1 por jogo (a de maior valor no primeiro minuto que passa), odd 1,50 a 8,00")
    for casa in ("bet365", "unibet"):
        for nome, ref, ev in (("todas, sem olhar valor: vence", None, 0), ("todas, sem olhar valor: empata", None, 1), ("Pinnacle 3 a 15%", "pin", .03), ("nossa conta 5 a 15%", "nos", .05), ("nossa + casa, meio a meio, 3 a 15%", "mista", .03)):
            for pr in (False, True):
                R = [[], []]
                feito = set()
                for x in X:
                    if x[0] in feito or casa not in x[7] or (pr and not pressao(x)):
                        continue
                    o, c = x[7][casa], C[x[0], x[1]]
                    if ref is None:
                        op = [(0, ev)]
                    else:
                        if ref == "pin" and "pinnacle" not in x[7]:
                            continue
                        j = justa(o)
                        p = justa(x[7]["pinnacle"]) if ref == "pin" else c if ref == "nos" else [(c[k] + j[k]) / 2 for k in (0, 1)]
                        op = [(p[k] * o[k] - 1, k) for k in (0, 1) if ev <= p[k] * o[k] - 1 <= .15 and 1.5 <= o[k] <= 8]
                    if op:
                        k = max(op)[1]
                        feito.add(x[0])
                        R[lado[x[0]]].append((o[k], x[8] > 0 if k == 0 else x[8] == 0))
                n = [sum(o - 1 if w else -1 for o, w in r) for r in R]
                print(f"  {casa} | {nome}{' + pressão do favorito' if pr else ''}: {co.conta(R[0] + R[1])} | metades {n[0]:+.1f} e {n[1]:+.1f}")


if __name__ == "__main__":
    tabela(sys.argv[3], sys.argv[4]) if sys.argv[1] == "tabela" else medir()
