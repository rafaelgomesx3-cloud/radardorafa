"""EuroLeague: Over e Under separados (total e pontos de um time), pela nossa conta com a odd da Unibet e com a Pinnacle do mesmo minuto. Uma aposta por jogo, mercado e lado.
Uso: python backtest/el_over_under.py <pasta com el2025.json e el_relogio.json> <leve.json>..."""
import sys
from pathlib import Path
from statistics import NormalDist

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basquete_odd_real as b  # noqa: E402
import odd_propria as op  # noqa: E402
from el_conta_pinnacle import linha  # noqa: E402

N = NormalDist()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J, _ = b.preparar("el:" + sys.argv[1], sys.argv[2:])
    print(len(J), "jogos")
    for merc, nome in (("p", "TOTAL"), ("pt", "UM TIME")):
        for a0, z0 in ((6, 20), (20, 30), (30, 37)):
            for s, lado in ((1, "OVER"), (-1, "UNDER")):
                conta, pinn = [], []
                for n, (_, reg) in enumerate(J):
                    G, fc, fp = {}, set(), set()
                    for t, casa, m, ch, l, a, u, a3, u3, r in reg:
                        if (m if m in "ps" else "pt") == merc and a0 <= t <= z0:
                            G.setdefault((t, m), {})[casa] = (ch, l, a, u, a3, u3, r)
                    for (t, m), x in sorted(G.items()):
                        if "unibet" not in x:
                            continue
                        ch, l, a, u, a3, u3, r = x["unibet"]
                        o, o3 = (a, a3) if s == 1 else (u, u3)
                        if not 1.5 <= o <= 3.5:
                            continue
                        win = lambda o: 0 if r == 0 else o - 1 if r * s > 0 else -1
                        reg_ = (win(o), win(o3) if o3 else None, n % 2)
                        q = lambda p: p if s == 1 else 1 - p
                        if m not in fc and .03 <= q(op.mista(ch, a, u)) * o - 1 <= .15:
                            fc.add(m)
                            conta.append(reg_)
                        if m not in fp and "pinnacle" in x and abs(x["pinnacle"][1] - l) <= 3:
                            _, lp, ap, up, *_ = x["pinnacle"]
                            pin = N.cdf(N.inv_cdf((1 / ap) / (1 / ap + 1 / up)) - (l - lp) / op.margem("total" if m == "p" else "time", t / 10, True))
                            if .03 <= q(pin) * o - 1 <= .15 and q(ch) > .5:       # regra de hoje: valor contra a Pinnacle e projeção a favor
                                fp.add(m)
                                pinn.append(reg_)
                linha(f"{nome} {lado} {a0}-{z0}' nossa conta", conta, None)
                linha(f"{nome} {lado} {a0}-{z0}' Pinnacle + projeção (regra atual)", pinn, None)


if __name__ == "__main__":
    main()
