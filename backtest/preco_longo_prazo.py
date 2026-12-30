"""O que segue dando lucro no LONGO PRAZO no basquete (usuário, 30/12/2026: "precifique de novo o mercado de basquete para ganharmos no longo prazo"): só conta a aposta feita 30 s
depois do alerta, e só se a casa ainda paga a odd mínima; e a regra é escolhida nos jogos ANTERIORES e provada nos seguintes (4 fases da temporada, em ordem de data).
  python backtest/preco_longo_prazo.py preparar <saida.pkl> <temporada.json | el:pasta> <leve.json>...
  python backtest/preco_longo_prazo.py medir <saida.pkl>"""
import json
import math
import pickle
import random
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

lg = lambda p: math.log(p / (1 - p))
sg = lambda z: 1 / (1 + math.exp(-z))
MERC = {"p": "TOTAL", "s": "HANDICAP", "pt": "OVER DE UM TIME"}


def preparar(saida, temporada, leves):
    """Cada preço dentro da regra no ar: (jogo, min, mercado, chave, lado, nossa, casa sem margem, odd, odd 30 s depois, resultado). n segue a data do jogo."""
    import aovivo_nba
    import basquete_odd_real as b
    cfg, el = json.load(open(Path(__file__).resolve().parents[1] / "config.json", encoding="utf-8")), temporada.startswith("el:")
    J, _ = b.preparar(temporada, leves)
    out = []
    for n, (i, reg) in enumerate(J):
        for t, casa, m, nossa, lin, a, b_, a30, b30, r in reg:
            if casa not in ("unibet", "bet365") or not (30 <= t <= 37 if el else 6 <= t <= 44):
                continue
            mt = "pt" if m[0] == "p" and len(m) > 1 else m
            u, nn = (1 / a) / (1 / a + 1 / b_), min(.97, max(.03, nossa))
            for z, p, q, o, o30 in ((1, nn, u, a, a30), (-1, 1 - nn, 1 - u, b_, b30)):
                if p < .5 or not 1.5 <= o <= 3.5 or mt == "pt" and z < 0:
                    continue
                if not el and (mt == "p" and t < (24 if z == 1 else 36) or mt == "pt" and t < 24):
                    continue
                if not el and mt == "s":
                    pre, dif = b.LADO.get((i, t, casa)) or (None, 0)
                    if aovivo_nba.fora_do_filtro(cfg, "nba", t, "spreads", "home" if z == 1 else "away", lin * z, dif, pre):
                        continue
                out.append((n, t, mt, casa + "|" + m, z, p, q, o, o30, r * z))
    pickle.dump((el, len(J), out), open(saida, "wb"))
    print(len(J), "jogos,", len(out), "preços na regra")


def apostas(X, mt, casa, v, w=.5, teto=.15, faixa=(0, 99), firme=False, folga=0.0):
    """1ª por jogo e mercado. firme = o mesmo lado já tinha valor (0% ou mais) no minuto anterior. folga = quanto a mais que a mínima a odd de 30 s depois tem de pagar."""
    feito, antes, out = set(), {}, []
    for n, t, m_, k, z, p, q, o, o30, r in X:
        if m_ != mt or not k.startswith(casa):
            continue
        c = sg(w * lg(p) + (1 - w) * lg(q))
        ev = c * o - 1
        ja = antes.get((n, k, z))
        antes[n, k, z] = t, ev
        if (n, k) in feito or not faixa[0] <= t <= faixa[1] or not v <= ev <= teto or firme and not (ja and 0 < t - ja[0] <= 2 and ja[1] >= 0):
            continue
        feito.add((n, k))
        g = lambda x: 0 if not r else x - 1 if r > 0 else -1
        out.append((n, g(o), g(o30) if o30 and c * o30 - 1 >= v + folga else None))
    return out


def resumo(ap, N, col=2):
    g = [(x[0], x[col]) for x in ap if x[col] is not None]
    if len(g) < 15:
        return f"{len(g):4} ap (pouco)"
    por = {}
    for n, x in g:
        por[n] = por.get(n, 0) + x
    vs, rnd = list(por.values()), random.Random(1)
    b = sorted(sum(rnd.choices(vs, k=len(vs))) for _ in range(400))
    f = [sum(x for n, x in g if int(4 * n / N) == k) for k in range(4)]
    return f"{len(g):4} ap {sum(x > 0 for _, x in g) / len(g):.0%} {sum(x for _, x in g):+6.1f} un ({fmean(x for _, x in g):+.1%}) faixa provável {b[20]:+.0f} a {b[379]:+.0f} | fases {' '.join(f'{x:+.1f}' for x in f)}"


def medir(arq):
    el, N, X = pickle.load(open(arq, "rb"))
    X.sort(key=lambda x: (x[0], x[1]))
    no_ar = .03 if el else {"p": .05, "s": .04, "pt": .04}
    print("EUROLEAGUE" if el else "NBA", N, "jogos; tudo entrando 30 s depois, só se ainda paga a mínima")
    fx = {"tudo": (0, 99), "30-33": (30, 33), "34-37": (34, 37)} if el else {"tudo": (0, 99), "24-35": (24, 35), "36-44": (36, 44), "6-23": (6, 23)}
    for mt in ("p", "s", "pt"):
        for casa in ("unibet", "bet365"):
            if sum(1 for x in X if x[2] == mt and x[3].startswith(casa)) < 300:
                continue
            v0 = no_ar if el else no_ar[mt]
            print(f"\n=== {MERC[mt]} | {casa}")
            print(f"  no ar ({v0:.0%})            {resumo(apostas(X, mt, casa, v0), N)}")
            print(f"  no ar, na hora          {resumo(apostas(X, mt, casa, v0), N, 1)}")
            print(f"  valor já visto 1 min    {resumo(apostas(X, mt, casa, v0, firme=True), N)}")
            for w in (.25, .35, .65):
                print(f"  peso nosso {w:.0%}          {resumo(apostas(X, mt, casa, v0, w), N)}")
            for v in (.03, .05, .06, .08):
                print(f"  mínimo {v:.0%}               {resumo(apostas(X, mt, casa, v), N)}")
            print(f"  até 25% de valor        {resumo(apostas(X, mt, casa, v0, teto=.25), N)}")
            for nome, f in list(fx.items())[1:]:
                print(f"  {nome:5}'                  {resumo(apostas(X, mt, casa, v0, faixa=f), N)}")
            # escolhe nos jogos anteriores, prova na fase seguinte
            G = {(v, w, f, firme): apostas(X, mt, casa, v, w, faixa=fx[f], firme=firme) for v in (.03, .04, .05, .06, .08) for w in (.35, .5, .65) for f in fx for firme in (False, True)}
            prova, escolhas = [], []
            for k in (1, 2, 3):
                nota = lambda c: sum(x[2] for x in G[c] if x[2] is not None and int(4 * x[0] / N) < k) if sum(x[2] is not None and int(4 * x[0] / N) < k for x in G[c]) >= 12 * k else -99
                m = max(G, key=nota)
                escolhas.append(f"{m[0]:.0%}/{m[1]:.0%}/{m[2]}{'/firme' if m[3] else ''}")
                prova += [x for x in G[m] if int(4 * x[0] / N) == k]
            print(f"  ESCOLHIDA ANTES, provada depois {resumo(prova, N)} | {', '.join(escolhas)}")
            print(f"  no ar, mesmas 3 fases           {resumo([x for x in apostas(X, mt, casa, v0) if int(4 * x[0] / N) >= 1], N)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    preparar(sys.argv[2], sys.argv[3], sys.argv[4:]) if sys.argv[1] == "preparar" else medir(sys.argv[2])
