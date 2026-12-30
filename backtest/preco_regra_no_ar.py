"""As regras NO AR do basquete com vários valores mínimos, separando o que a outra casa confirma. Odd da Unibet (e da bet365 na EuroLeague); "30 s" = entrando com a odd
de 30 s depois, só se ela ainda paga a mínima. Uso: python backtest/preco_regra_no_ar.py <temporada.json | el:pasta> <leve.json>..."""
import json
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo_nba  # noqa: E402
import basquete_odd_real as b  # noqa: E402
import preco_do_mercado as pm  # noqa: E402

CFG = json.load(open(Path(__file__).resolve().parents[1] / "config.json", encoding="utf-8"))
CONTA = "hoje (nossa+casa)"


def regra(X, J, el, merc, casa, v, conf=None, teto=.15, faixa=None):
    feito, out = set(), []
    for n, t, mt, m, c, ps, a, b_, a30, b30, r, dep, k, pior in X:
        if c != casa or mt != merc or (n, m) in feito or faixa and not faixa[0] <= t <= faixa[1]:
            continue
        ops = []
        for z, p, o, o30, mk in ((1, ps[CONTA], a, a30, ps["mercado"]), (-1, 1 - ps[CONTA], b_, b30, 1 - ps["mercado"])):
            nossa = ps["nossa"] if z == 1 else 1 - ps["nossa"]
            if not 1.5 <= o <= 3.5 or not v <= p * o - 1 <= teto or nossa < .5:
                continue
            if el:
                if not 30 <= t <= 37 or merc == "pt" and z < 0:
                    continue
            elif merc == "p" and t < (24 if z == 1 else 36) or merc == "pt" and (z < 0 or t < 24) or t < 6 or t > 44:
                continue
            elif merc == "s":
                pre, dif = b.LADO.get((J[n][0], t, c)) or (None, 0)
                if aovivo_nba.fora_do_filtro(CFG, "nba", t, "spreads", "home" if z == 1 else "away", LIN[n, t, m, c] * z, dif, pre):
                    continue
            ops.append((p * o - 1, z, p, o, o30, mk))
        if not ops:
            continue
        ev, z, p, o, o30, mk = max(ops)
        feito.add((n, m))
        ok = mk * o - 1 >= .0
        if conf is not None and ok != conf:
            continue
        g = lambda x: 0 if not r else x - 1 if r * z > 0 else -1
        d = fmean((x if z == 1 else 1 - x) * o - 1 for x in dep) if dep else None
        out.append((n, g(o), d, bool(o30 and p * o30 - 1 >= v), t, o, 1 / p, g(o30) if o30 and p * o30 - 1 >= v else None))
    return out


def fim(ap):
    s = [x[7] for x in ap if x[7] is not None]
    return pm.txt(ap) + (f" | entrando 30 s depois: {len(s)} ap {sum(s):+.1f} un" if len(ap) >= 20 else "")


sys.stdout.reconfigure(encoding="utf-8")
el = sys.argv[1].startswith("el:")
J, _ = b.preparar(sys.argv[1], sys.argv[2:])
X = sorted(pm.linhas(J, el), key=lambda x: (x[0], x[1]))
LIN = {(n, t, m, c): lin for n, (_, reg) in enumerate(J) for t, c, m, _n, lin, *_r in reg}
print("EUROLEAGUE" if el else "NBA", len(J), "jogos")
for merc in ("p", "s", "pt"):
    for casa in ("unibet", "bet365") if el else ("unibet",):
        print(f"\n=== {pm.NOME[merc]} | {casa} | regra no ar")
        for v in (.02, .03, .04, .05, .06, .08):
            print(f"  {v:.0%}+ {fim(regra(X, J, el, merc, casa, v))}")
        v = .03 if el else .04
        print(f"  {v:.0%}+, outra casa CONFIRMA  {fim(regra(X, J, el, merc, casa, v, True))}")
        print(f"  {v:.0%}+, outra casa NÃO vê    {fim(regra(X, J, el, merc, casa, v, False))}")
        for f in (((30, 33), (34, 37)) if el else ((6, 23), (24, 35), (36, 44))):
            print(f"  {v:.0%}+ dos {f[0]} aos {f[1]}' {fim(regra(X, J, el, merc, casa, v, faixa=f))}")
