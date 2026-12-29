"""EuroLeague SEM PREÇO (modelo de 30/12/2026): o radar manda a odd mínima pela nossa conta sozinha e a pessoa confere na casa, no mesmo minuto ou 1 minuto depois.
Uso: python backtest/el_sem_preco.py el:<pasta> <leve.json>..."""
import sys
from statistics import fmean, pstdev

import basquete_odd_real as b
import odd_propria as op

sys.stdout.reconfigure(encoding="utf-8")
J, _ = b.preparar(sys.argv[1], sys.argv[2:])
MEIO = {i for n, (i, _) in enumerate(J) if n < len(J) / 2}
print(len(J), "jogos")


def simula(casa, merc, folga, teto, faixa, lado, atraso, usa_mista=False):
    """Um alerta por jogo, no 1º minuto da faixa; a pessoa entra se a odd da casa der folga pela nossa conta (e não passar do teto: valor enorme é erro nosso)"""
    out = []
    for i, reg in J:
        for t0 in range(faixa[0], faixa[1] + 1):
            ops = []
            for t, c, m, n, l, o, u, _, _, r in reg:
                if c != casa or t != t0 + atraso or (m if m in "ps" else "pt") != merc:
                    continue
                for z, p, odd in ((1, n, o), (-1, 1 - n, u)):
                    q = op.mista(p, odd, u if z == 1 else o) if usa_mista else p
                    if (not lado or z == lado) and 1.5 <= odd <= 3.5 and folga <= q * odd - 1 <= teto:
                        ops.append((q * odd, 0 if r == 0 else odd - 1 if r * z > 0 else -1))
            if ops:
                out.append((i, max(ops)[1]))
                break
    return out


def txt(a):
    g = [x[1] for x in a]
    return f"{len(g):3} ap {sum(x > 0 for x in g)}V {sum(x < 0 for x in g)}D {sum(g):+6.1f} ROI {fmean(g):+.0%}±{1.96 * pstdev(g) / len(g) ** .5:.0%} metades {sum(x for i, x in a if i in MEIO):+.1f}/{sum(x for i, x in a if i not in MEIO):+.1f}" if len(g) > 4 else f"{len(g)} ap"


for nome, merc, lado in (("HANDICAP", "s", 0), ("OVER DE UM TIME", "pt", 1), ("UNDER DE UM TIME", "pt", -1), ("TOTAL", "p", 0)):
    for casa in ("unibet", "bet365", "pinnacle"):
        print(f"\n{nome} | {casa}")
        for faixa in ((30, 37), (30, 30), (32, 32), (34, 34)):
            for folga, teto in ((.10, 9), (.10, .30), (.15, 9)):
                print(f"   {faixa[0]}-{faixa[1]}' só a nossa {folga:.0%}+{'' if teto > 1 else f' até {teto:.0%}'}: {txt(simula(casa, merc, folga, teto, faixa, lado, 0))} | 1 min depois {txt(simula(casa, merc, folga, teto, faixa, lado, 1))}")
