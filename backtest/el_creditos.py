"""EuroLeague, handicap dos 30 aos 37 min pela nossa conta: quando gastar 1 crédito da The Odds API para ler as odds das casas? Compara jeitos de ler
(minutos fixos, todo minuto, ou espera conforme o valor da leitura anterior) em créditos por jogo e lucro, com a odd do minuto e a de 30 s depois.
Uso: python backtest/el_creditos.py <pasta com el2025.json e el_relogio.json> <leve.json>..."""
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parent))
import basquete_odd_real as b  # noqa: E402
import odd_propria as op  # noqa: E402


def melhor(x):
    ch, l, a, u, a3, u3, r = x
    p = op.mista(ch, a, u)
    return max(((p * a - 1, a, a3, 1), (((1 - p) * u) - 1, u, u3, -1)), key=lambda z: z[0]) + (r,)


def rodar(J, casa, espera, minimo=.03, teto=9):
    """espera(valor da leitura) -> minutos até a próxima. Primeira leitura aos 30'."""
    ap, creditos = [], 0
    for n, (_, reg) in enumerate(J):
        X = {t: (ch, l, a, u, a3, u3, r) for t, c, m, ch, l, a, u, a3, u3, r in reg if c == casa and m == "s" and 30 <= t <= 37}
        t, lidas = 30, 0
        while t <= 37 and lidas < teto:
            lidas += 1
            if t not in X:             # mercado fechado ou sem linha nesse minuto: o crédito foi gasto à toa
                t += 1
                continue
            v, o, o3, s, r = melhor(X[t])
            if minimo <= v <= .15 and 1.5 <= o <= 3.5:
                g = lambda o: 0 if r == 0 else o - 1 if r * s > 0 else -1
                ap.append((g(o), g(o3) if o3 else None, n % 2))
                break
            t += espera(v)
        creditos += lidas
    return ap, creditos


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J, _ = b.preparar("el:" + sys.argv[1], sys.argv[2:])
    print(len(J), "jogos")
    jeitos = {"todo minuto": (lambda v: 1, 9), "só aos 30'": (lambda v: 99, 1), "30 e 33'": (lambda v: 3, 2), "30, 33 e 36'": (lambda v: 3, 3), "de 2 em 2 min": (lambda v: 2, 9),
              "1 min se valor >= 0, senão 3": (lambda v: 1 if v >= 0 else 3, 9), "1 min se valor >= 0, senão 2": (lambda v: 1 if v >= 0 else 2, 9),
              "1 min se valor >= -2%, senão 3": (lambda v: 1 if v >= -.02 else 3, 9), "idem, até 4 leituras": (lambda v: 1 if v >= -.02 else 3, 4)}
    for casa in ("unibet", "pinnacle"):
        print(f"\n{casa}")
        for nome, (f, teto) in jeitos.items():
            ap, c = rodar(J, casa, f, teto=teto)
            g, d = [x[0] for x in ap], [x[1] for x in ap if x[1] is not None]
            h = [sum(x[0] for x in ap if x[2] == k) for k in (0, 1)]
            print(f"  {nome:32} {c / len(J):4.1f} créditos/jogo | {len(g):3} ap {sum(x > 0 for x in g) / max(1, sum(x != 0 for x in g)):.0%} {sum(g):+6.1f} un ({fmean(g):+.1%} ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) metades {h[0]:+.1f}/{h[1]:+.1f} | 30 s {sum(d):+5.1f} em {len(d)}")


if __name__ == "__main__":
    main()
