"""Ajustes candidatos na regra da NBA que está no ar, cada um contra a regra completa de hoje, jogo a jogo (29/12/2026). Regra de hoje: total e handicap o jogo todo, os dois
lados; pontos de um time só Over dos 24 aos 44'; 1 aposta de pontos e 1 de resultado por jogo; valor 6%+ com a bola rolando e 3%+ parada (o histórico não diz qual é: as duas).
Uso: python backtest/nba_ajustes_atual.py <temporada.json> <leve.json>..."""
import random
import sys

import nba_regra_atual as n


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J, _ = n.b.preparar(sys.argv[1], sys.argv[2:])
    C, ids = n.candidatos(J), [i for i, _ in J]
    random.seed(1)
    tempo = lambda c: c["m"] not in ("pc", "pf") or c["z"] == 1 and 24 <= c["t"] <= 44
    novo = lambda c: (c["t"] >= (24 if c["z"] == 1 else 36)) if c["m"] == "p" else (c["l"] <= 0 or c["dif"] < 0 and c["vant"] < 0) if c["m"] == "s" else True
    hoje = lambda v: lambda c: n.base(c, v) and tempo(c)
    R = {"valor 6%+ (hoje, bola rolando)": (hoje(.06), 1), "valor 5%+": (hoje(.05), 1), "valor 4%+": (hoje(.04), 1), "valor 3%+ (hoje, parada)": (hoje(.03), 1),
         "4%+ com o filtro novo": (lambda c: hoje(.04)(c) and novo(c), 1),
         "4%+ sem pontos de um time": (lambda c: hoje(.04)(c) and c["m"] in "ps", 1),
         "4%+ um time só dos 36'": (lambda c: hoje(.04)(c) and (c["m"] in "ps" or c["t"] >= 36), 1),
         "4%+ nada antes dos 12'": (lambda c: hoje(.04)(c) and c["t"] >= 12, 1),
         "4%+ handicap só com valor nas 2 contas": (lambda c: hoje(.04)(c) and (c["m"] != "s" or c["mista"] >= .03), 1),
         "4%+ tudo só com valor nas 2 contas": (lambda c: hoje(.04)(c) and c["mista"] >= .03, 1),
         "4%+ até 2 do mesmo tipo": (hoje(.04), 2)}
    for ref in ("valor 6%+ (hoje, bola rolando)", "valor 4%+"):
        print(f"\nCONTRA: {ref}")
        P = {}
        for k, (f, v) in R.items():
            ap = n.apostar(C, f, por="tipo", vagas=v)
            P[k] = [{i: 0 for i in ids} for _ in (0, 1)]
            for i, c in ap:
                P[k][0][i] += n.lucro(c)
                P[k][1][i] += n.lucro(c, True) if c["o3"] else 0
            if ref.startswith("valor 6"):
                n.linha(k, ap, ids)
        for k in R:
            if k != ref:
                t = []
                for z in (0, 1):
                    d = [P[k][z][i] - P[ref][z][i] for i in ids]
                    s = sorted(sum(random.choices(d, k=len(d))) for _ in range(1000))
                    t.append(f"{sum(d):+6.1f} un (de {s[25]:+.0f} a {s[975]:+.0f}), metades {sum(d[::2]):+.0f}/{sum(d[1::2]):+.0f}")
                print(f"   {k:42} {t[0]} | 30 s depois {t[1]}")


if __name__ == "__main__":
    main()
