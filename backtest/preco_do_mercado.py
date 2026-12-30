"""Reprecificação do basquete pelo MERCADO (usuário, 30/12/2026: "precifique novamente os mercados de basquete", "não ficar trocando dinheiro com o mercado",
"oportunidade + valor"). A odd justa vem das OUTRAS casas (Pinnacle e a que sobra entre bet365 e Unibet), da nossa conta, ou das duas.
  python backtest/preco_do_mercado.py preparar <saida.pkl> <temporada.json | el:pasta> <leve.json>...
  python backtest/preco_do_mercado.py medir <saida.pkl> [el]
Uma aposta por jogo e mercado, no primeiro minuto com valor. "depois" = quanto o mesmo bilhete valia pelas outras casas 2 a 3 minutos mais tarde."""
import collections
import math
import pickle
import sys
from pathlib import Path
from statistics import NormalDist, fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import odd_propria as op  # noqa: E402

N = NormalDist()
TIPO = {"p": "total", "s": "hcp", "pc": "time", "pf": "time"}
NOME = {"p": "TOTAL", "s": "HANDICAP", "pt": "PONTOS DE UM TIME"}
lg = lambda p: math.log(p / (1 - p))
sg = lambda z: 1 / (1 + math.exp(-z))
ic = lambda v: 1.96 * pstdev(v) / len(v) ** .5 if len(v) > 1 else 0


def linhas(J, el):
    """[(jogo n, min, mercado, casa, {conta: chance do 1º lado}, odd a, odd b, a30, b30, resultado, chance depois ou None)]"""
    qm, out = 10 if el else 12, []
    for n, (_, reg) in enumerate(J):
        C, L = {}, {}
        for t, casa, m, nossa, lin, a, b, a30, b30, r in reg:
            s = op.margem(TIPO[m], t / qm, el)
            C[t, m, casa] = (-lin if m == "s" else lin) + s * N.inv_cdf((1 / a) / (1 / a + 1 / b)) - (op.MAIS_EL[TIPO[m]] if el else 0)
            L[t, m, casa] = nossa, lin, a, b, a30, b30, r
        for (t, m, casa), (nossa, lin, a, b, a30, b30, r) in L.items():
            fora = [C[t, m, c] for c in ("pinnacle", "bet365", "unibet") if c != casa and (t, m, c) in C]
            if not fora:
                continue
            ch = lambda c, t=t, m=m, lin=lin: op.chance_basquete(TIPO[m], c, lin, t / qm, el)
            dep = [fmean(v) for d in (2, 3) for v in [[C[t + d, m, c] for c in ("pinnacle", "bet365", "unibet") if c != casa and (t + d, m, c) in C]] if v]
            nn, mk, u = min(.97, max(.03, nossa)), ch(fmean(fora)), (1 / a) / (1 / a + 1 / b)
            pior = min((ch(c) for c in fora)), max((ch(c) for c in fora))
            out.append((n, t, "pt" if m[0] == "p" and len(m) > 1 else m, m, casa, {"hoje (nossa+casa)": sg((lg(nn) + lg(u)) / 2), "mercado": mk, "nossa+mercado": sg((lg(nn) + lg(mk)) / 2), "3/4 mercado": sg(.25 * lg(nn) + .75 * lg(mk)),
                                                                                     "casa": u, "nossa": nn}, a, b, a30, b30, r, [ch(c) for c in dep], len(fora), pior))
    return out


def aposta(X, conta, v, de, ate, casa, merc, lado=0, teto=.15, exige=None):
    """exige: além do valor pela conta, as OUTRAS casas têm de ver pelo menos isto."""
    feito, out = set(), []
    for n, t, mt, m, c, ps, a, b, a30, b30, r, dep, k, pior in X:
        if c != casa or mt != merc or not de <= t <= ate or (n, m) in feito:
            continue
        for z, p, o, o30, mk in ((1, ps[conta], a, a30, ps["mercado"]), (-1, 1 - ps[conta], b, b30, 1 - ps["mercado"])):
            if lado and z != lado or not 1.5 <= o <= 3.5 or not v <= p * o - 1 <= teto or exige is not None and mk * o - 1 < exige:
                continue
            feito.add((n, m))
            g = 0 if not r else o - 1 if r * z > 0 else -1
            d = fmean((x if z == 1 else 1 - x) * o - 1 for x in dep) if dep else None
            out.append((n, g, d, bool(o30 and p * o30 - 1 >= 0), t, o, 1 / p))
            break
    return out


def txt(ap):
    if len(ap) < 20:
        return f"{len(ap):4} ap (pouco)"
    g, d = [x[1] for x in ap], [x[2] for x in ap if x[2] is not None]
    m = [sum(x[1] for x in ap if x[0] % 2 == k) for k in (0, 1)]
    return (f"{len(ap):4} ap {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):.0%} {sum(g):+6.1f} un ROI {fmean(g):+5.1%}±{ic(g):.0%} | metades {m[0]:+.0f}/{m[1]:+.0f} | depois {fmean(d):+5.1%}±{ic(d):.1%} | segue em 30 s "
            f"{fmean(x[3] for x in ap):.0%}")


def medir(arq, el):
    J = pickle.load(open(arq, "rb"))
    X = sorted(linhas(J, el), key=lambda x: (x[0], x[1]))
    pickle.dump(X, open(arq + ".lin", "wb"))
    print("EUROLEAGUE" if el else "NBA", len(J), "jogos,", len(X), "preços com outra casa no mesmo minuto")
    fx = [(5, 19), (20, 29), (30, 37)] if el else [(6, 23), (24, 35), (36, 44)]
    print("\n1) ERRO DA CHANCE na linha da Unibet (menor = melhor), média por jogo")
    for m in ("p", "s", "pt"):
        for f in fx:
            E = collections.defaultdict(lambda: collections.defaultdict(list))
            for n, t, mt, _, c, ps, *_r in X:
                r = _r[4]
                if c == "unibet" and mt == m and f[0] <= t <= f[1] and r:
                    for k, p in ps.items():
                        E[k][n].append(-math.log(p if r > 0 else 1 - p))
            if len(E["casa"]) < 40:
                continue
            M = {k: [fmean(x) for x in v.values()] for k, v in E.items()}
            dif = [x - y for x, y in zip(M["mercado"], M["hoje (nossa+casa)"])]
            print(f"   {NOME[m]:18} {f[0]:2}-{f[1]}' ({len(M['casa'])} jogos) " + " | ".join(f"{k} {fmean(v):.4f}" for k, v in M.items()) + f" || mercado - hoje {fmean(dif):+.4f}±{ic(dif):.4f}")
    print("\n2) LUCRO por conta e valor mínimo")
    for m, lado in (("p", 0), ("s", 0), ("pt", 1)):
        for casa in ("unibet", "bet365"):
            for f in fx:
                if sum(1 for x in X if x[4] == casa and x[2] == m and f[0] <= x[1] <= f[1]) < 200:
                    continue
                print(f"\n=== {NOME[m]}{' (só Over)' if lado else ''} | {casa} | {f[0]}-{f[1]}'")
                for conta in ("hoje (nossa+casa)", "mercado", "nossa+mercado"):
                    for v in (.01, .03, .05, .08):
                        print(f"   {conta:18} {v:3.0%}+ {txt(aposta(X, conta, v, *f, casa, m, lado))}")
                print(f"   hoje {'3' if el else '4'}%+ E mercado 0%+  {txt(aposta(X, 'hoje (nossa+casa)', .03 if el else .04, *f, casa, m, lado, exige=0))}")
                print(f"   hoje {'3' if el else '4'}%+ E mercado 3%+  {txt(aposta(X, 'hoje (nossa+casa)', .03 if el else .04, *f, casa, m, lado, exige=.03))}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "preparar":
        import basquete_odd_real as real
        J, fora = real.preparar(sys.argv[3], sys.argv[4:])
        pickle.dump(J, open(sys.argv[2], "wb"))
        print(len(J), dict(fora))
    else:
        medir(sys.argv[2], "el" in sys.argv[3:])
