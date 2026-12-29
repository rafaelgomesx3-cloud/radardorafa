"""A regra da NBA que está no ar (odd da Unibet contra a odd justa da PINNACLE ao vivo, projeção a favor) nos jogos antigos com odd real, minuto a minuto (29/12/2026).
Uma aposta por jogo em cada tipo (pontos: total ou pontos de um time; resultado: handicap), a primeira que aparece. Linha diferente nas duas casas: a chance da Pinnacle
é levada até a linha da Unibet pela margem de erro de odd_propria. Limite: só a linha principal de cada casa, 1 leitura por minuto de jogo, sem saber se a bola estava parada.
Uso: python backtest/nba_regra_atual.py <temporada.json> <leve.json>..."""
import math
import sys
from pathlib import Path
from statistics import NormalDist, fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basquete_odd_real as b  # noqa: E402
import odd_propria as op  # noqa: E402

N = NormalDist()
TIPO = {"p": "total", "s": "hcp", "pc": "time", "pf": "time"}


def candidatos(J, salto=2.5):
    """{jogo: [dict]} todo lado, em todo minuto, com as duas casas de preço vivo"""
    out = {}
    for i, reg in J:
        g, L = {}, []
        for t, casa, m, n, l, a, u, a3, u3, r in reg:
            g.setdefault((t, m), {})[casa] = (n, l, a, u, a3, u3, r)
        for (t, m), x in sorted(g.items()):
            if "unibet" not in x or "pinnacle" not in x:
                continue
            n, l, a, u, a3, u3, r = x["unibet"]
            _, lp, ap, up, *_ = x["pinnacle"]
            if abs(l - lp) > salto:
                continue
            q = min(.98, max(.02, (1 / ap) / (1 / ap + 1 / up)))
            passo = (l - lp) / op.margem(TIPO[m], t / 12) * (1 if m == "s" else -1)     # handicap maior ajuda o mandante; total maior atrapalha o Over
            q, k = N.cdf(N.inv_cdf(q) + passo), (1 / a) / (1 / a + 1 / u)
            vant, dif = b.LADO.get((i, t, "unibet")) or (0, 0)
            for z, p, pk, nn, o, o3 in ((1, q, k, n, a, a3), (-1, 1 - q, 1 - k, 1 - n, u, u3)):
                L.append(dict(t=t, m=m, z=z, p=p, k=pk, n=nn, o=o, o3=o3, ev=p * o - 1, mista=op.mista(nn, o, u if z == 1 else a) * o - 1, l=l * z, dif=dif * z, vant=vant * z, igual=l == lp, r=r * z))
        out[i] = L
    return out


def lucro(c, depois=False):
    o = c["o3"] if depois else c["o"]
    return 0 if c["r"] == 0 else o - 1 if c["r"] > 0 else -1


def base(c, v=.04, teto=.15, proj=True):
    return v <= c["ev"] <= teto and 1.5 <= c["o"] <= 2.3 and abs(c["p"] - c["k"]) <= .10 and (not proj or c["n"] >= .5) and 6 <= c["t"] <= 46


def apostar(C, f, por="m", vagas=1):
    ap = []
    for i, L in C.items():
        n = {}
        for c in sorted(L, key=lambda c: (c["t"], -c["ev"])):
            k = c["m"] if por == "m" else "s" if c["m"] == "s" else "pontos"
            if n.get(k, 0) < vagas and f(c):
                n[k] = n.get(k, 0) + 1
                ap.append((i, c))
    return ap


def linha(rot, ap, ids):
    if len(ap) < 8:
        return print(f"{rot:44}{len(ap):4}")
    g, par = [lucro(c) for _, c in ap], {i: n % 2 for n, i in enumerate(ids)}
    h = [sum(lucro(c) for i, c in ap if par[i] == k) for k in (0, 1)]
    d = [lucro(c, True) for _, c in ap if c["o3"]]
    j = {}
    for (i, _), x in zip(ap, g):
        j[i] = j.get(i, 0) + x
    erro = 1.96 * math.sqrt(len(ids)) * pstdev([j.get(i, 0) for i in ids]) / len(g)    # por jogo: duas apostas do mesmo jogo não são independentes
    print(f"{rot:44}{len(g):4} {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):4.0%} odd {fmean(c['o'] for _, c in ap):.2f} {sum(g):+7.1f} un {fmean(g):+6.1%} ±{erro:3.0%} metades {h[0]:+6.1f}/{h[1]:+6.1f} | 30 s {sum(d):+6.1f} em {len(d)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J, fora = b.preparar(sys.argv[1], sys.argv[2:])
    C = candidatos(J)
    ids = [i for i, _ in J]
    print(len(J), "jogos;", sum(map(len, C.values())) // 2, "comparações;", f"linha igual em {fmean(c['igual'] for L in C.values() for c in L):.0%}")
    print("\nA PINNACLE AO VIVO ACERTA MAIS? erro da chance (menor = melhor), nas mesmas comparações")
    for m, nome in (("p", "total"), ("s", "handicap"), ("pt", "pontos de um time")):
        X = [c for L in C.values() for c in L if (c["m"] if c["m"] in "ps" else "pt") == m and c["z"] == 1 and c["r"] and 6 <= c["t"] <= 46]
        if X:
            e = lambda q: fmean(-math.log(max(.01, q(c) if c["r"] > 0 else 1 - q(c))) for c in X)
            print(f"   {nome:18} {len(X):6} | Pinnacle {e(lambda c: c['p']):.4f} | Unibet {e(lambda c: c['k']):.4f} | nossa {e(lambda c: c['n']):.4f} | média das 3 {e(lambda c: (c['p'] + c['k'] + c['n']) / 3):.4f}")
    F = [(6, 46), (6, 11), (12, 23), (24, 35), (36, 46)]
    for m, nome in (("p", "TOTAL"), ("s", "HANDICAP"), ("pt", "PONTOS DE UM TIME")):
        e = lambda c, m=m: (c["m"] if c["m"] in "ps" else "pt") == m
        print(f"\n=== {nome}")
        for v in (.03, .04, .06, .09):
            linha(f"regra atual, valor {v:.0%}+", apostar(C, lambda c: e(c) and base(c, v)), ids)
        linha("4%+ só com a linha igual nas duas", apostar(C, lambda c: e(c) and base(c) and c["igual"]), ids)
        linha("4%+ SEM exigir a projeção", apostar(C, lambda c: e(c) and base(c, proj=False)), ids)
        linha("4%+ com a projeção CONTRA", apostar(C, lambda c: e(c) and base(c, proj=False) and c["n"] < .5), ids)
        linha("4%+ e valor também na nossa conta (3%+)", apostar(C, lambda c: e(c) and base(c) and c["mista"] >= .03), ids)
        linha("4%+, até 2 apostas por jogo", apostar(C, lambda c: e(c) and base(c), vagas=2), ids)
        for a, z in F[1:]:
            linha(f"4%+ dos {a} aos {z}'", apostar(C, lambda c: e(c) and base(c) and a <= c["t"] <= z), ids)
        lados = [("Over", lambda c: c["z"] == 1), ("Under", lambda c: c["z"] == -1)] if m != "s" else [
            ("dá pontos", lambda c: c["l"] < 0), ("recebe pontos", lambda c: c["l"] > 0), ("recebe, ganhando", lambda c: c["l"] > 0 and c["dif"] > 0), ("recebe, perdendo", lambda c: c["l"] > 0 > c["dif"])]
        for ln, q in lados:
            for a, z in ((6, 46), (6, 23), (24, 35), (36, 46)):
                linha(f"4%+ {ln} dos {a} aos {z}'", apostar(C, lambda c: e(c) and base(c) and q(c) and a <= c["t"] <= z), ids)
        for a, z in ((1.5, 1.8), (1.8, 2), (2, 2.3)):
            linha(f"4%+ odd {a} a {z}", apostar(C, lambda c: e(c) and base(c) and a <= c["o"] < z), ids)


if __name__ == "__main__":
    main()
