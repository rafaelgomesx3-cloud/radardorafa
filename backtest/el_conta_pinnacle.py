"""EuroLeague: a NOSSA conta como gatilho e a PINNACLE daquele momento como confirmação (ideia do usuário, 29/12/2026: 1 crédito grátis só na hora certa).
Gatilho = primeiro minuto da janela em que a mistura nossa+Unibet dá valor na odd da Unibet. Aí se olha a Pinnacle no mesmo minuto. Uma por jogo e mercado.
Uso: python backtest/el_conta_pinnacle.py <pasta com el2025.json e el_relogio.json> <leve.json>..."""
import math
import sys
from pathlib import Path
from statistics import NormalDist, fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basquete_odd_real as b  # noqa: E402
import odd_propria as op  # noqa: E402

N, TIPO = NormalDist(), {"p": "total", "s": "hcp", "pc": "time", "pf": "time"}


def linha(rot, L, dias):
    if len(L) < 5:
        return print(f"   {rot:58}{len(L):4}")
    g = [x[0] for x in L]
    d = [x[1] for x in L if x[1] is not None]
    h = [sum(x[0] for x in L if x[2] == k) for k in (0, 1)]
    print(f"   {rot:58}{len(g):4} {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):4.0%} {sum(g):+6.1f} un {fmean(g):+6.1%} ±{1.96 * pstdev(g) / len(g) ** .5:3.0%} metades {h[0]:+5.1f}/{h[1]:+5.1f} | 30 s {sum(d):+5.1f} em {len(d)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J, _ = b.preparar("el:" + sys.argv[1], sys.argv[2:])
    print(len(J), "jogos")
    for merc, nome in (("s", "HANDICAP"), ("pt", "PONTOS DE UM TIME"), ("p", "TOTAL")):
        for a0, z0 in ((30, 37), (20, 37)):
            for v in (.03, .05):
                R, jogos, com = {"todas": []}, set(), 0
                for n, (i, reg) in enumerate(J):
                    G, feito = {}, set()
                    for t, casa, m, ch, l, a, u, a3, u3, r in reg:
                        G.setdefault((t, m), {})[casa] = (ch, l, a, u, a3, u3, r)
                    for (t, m), x in sorted(G.items()):
                        if (m if m in "ps" else "pt") != merc or m in feito or not a0 <= t <= z0 or "unibet" not in x:
                            continue
                        ch, l, a, u, a3, u3, r = x["unibet"]
                        p = op.mista(ch, a, u)
                        for q, o, o3, s in ((p, a, a3, 1), (1 - p, u, u3, -1)):
                            if not (1.5 <= o <= 3.5 and v <= q * o - 1 <= .15):
                                continue
                            feito.add(m)
                            jogos.add(i)
                            win = lambda o: 0 if r == 0 else o - 1 if r * s > 0 else -1
                            reg_ = (win(o), win(o3) if o3 else None, n % 2)
                            R["todas"].append(reg_)
                            if "pinnacle" not in x or abs(x["pinnacle"][1] - l) > 3:
                                R.setdefault("Pinnacle sem preço vivo naquele minuto", []).append(reg_)
                                break
                            com += 1
                            _, lp, ap, up, *_ = x["pinnacle"]
                            pin = (1 / ap) / (1 / ap + 1 / up)
                            pin = N.cdf(N.inv_cdf(pin) + (l - lp) / op.margem(TIPO[m], t / 10, True) * (1 if m == "s" else -1))
                            ev = (pin if s == 1 else 1 - pin) * o - 1
                            k = "Pinnacle CONFIRMA (valor 3%+)" if ev >= .03 else "Pinnacle dá valor de 0 a 3%" if ev >= 0 else "Pinnacle NEGA (sem valor)"
                            R.setdefault(k, []).append(reg_)
                            break
                print(f"\n{nome}, {a0}-{z0}', gatilho {v:.0%}+: {len(R['todas'])} consultas em {len(jogos)} jogos ({len(R['todas']) / len(J):.2f} por jogo); Pinnacle viva em {com}")
                for k in ("todas", "Pinnacle CONFIRMA (valor 3%+)", "Pinnacle dá valor de 0 a 3%", "Pinnacle NEGA (sem valor)", "Pinnacle sem preço vivo naquele minuto"):
                    linha(k, R.get(k, []), None)
    print("\nerro da chance dos 30 aos 37' (menor = melhor)")
    for merc in ("s", "pt", "p"):
        E = []
        for _, reg in J:
            G = {}
            for t, casa, m, ch, l, a, u, *_, r in reg:
                if 30 <= t <= 37 and (m if m in "ps" else "pt") == merc and r:
                    G.setdefault((t, m), {})[casa] = (ch, l, a, u, r)
            for (t, m), x in G.items():
                if "unibet" in x and "pinnacle" in x:
                    e = lambda p, r: -math.log(max(.01, p if r > 0 else 1 - p))
                    (ch, l, a, u, r), (_, _, a2, u2, r2) = x["unibet"], x["pinnacle"]
                    E.append((e(ch, r), e((1 / a) / (1 / a + 1 / u), r), e(op.mista(ch, a, u), r), e((1 / a2) / (1 / a2 + 1 / u2), r2)))
        print(f"   {merc}: nossa {fmean(x[0] for x in E):.4f} | Unibet {fmean(x[1] for x in E):.4f} | mistura {fmean(x[2] for x in E):.4f} | Pinnacle (linha dela) {fmean(x[3] for x in E):.4f} | {len(E)}")


if __name__ == "__main__":
    main()
