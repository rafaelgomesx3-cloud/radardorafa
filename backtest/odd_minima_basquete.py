"""O alerta SEM a odd da casa (só a nossa odd mínima) dá lucro? (29/12/2026). A nossa conta sozinha, a pessoa entra se a casa paga `folga` acima da odd justa.
Um por jogo e mercado, no 1º minuto da faixa em que a casa paga; os filtros da NBA valem. Uso: python backtest/odd_minima_basquete.py <temporada.json | el:pasta> <leve.json>..."""
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import basquete_odd_real as b  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
el, (J, _) = sys.argv[1].startswith("el:"), b.preparar(sys.argv[1], sys.argv[2:])


def filtro(i, r, z):
    if el:
        return True
    if r[2] == "p":
        return r[0] >= (24 if z == 1 else 36)
    if r[2] == "s":
        pre, dif = b.LADO[i, r[0], r[1]]
        return r[4] * z < 0 or pre * z < 0 and dif * z < 0
    return z == 1


for casa in ("unibet", "bet365", "pinnacle"):
    for m in ("p", "s", "pt"):
        for faixa in (((32, 37),) if el else ((36, 41), (42, 43)) if m != "pt" else ((24, 44),)):
            for folga in (1.0, 1.05, 1.10, 1.15, 1.20):
                for teto in (1.30, 9):
                    g = []
                    for n, (i, reg) in enumerate(J):
                        feito = set()
                        for r in reg:
                            if r[1] != casa or (r[2] if r[2] in "ps" else "pt") != m or not faixa[0] <= r[0] <= faixa[1] or r[2] in feito:
                                continue
                            for z, p, o in ((1, r[3], r[5]), (-1, 1 - r[3], r[6])):
                                if 1.5 <= o <= 3.5 and folga <= p * o <= teto and filtro(i, r, z):
                                    feito.add(r[2])
                                    g.append((n % 2, 0 if not r[9] else o - 1 if r[9] * z > 0 else -1))
                                    break
                    x = [v for _, v in g]
                    if len(x) > 14 and (teto == 1.30 or folga == 1.10):
                        print(f"{casa:8} {({'p': 'total', 's': 'handicap', 'pt': 'time'})[m]:8} {faixa[0]}-{faixa[1]} folga {folga:.2f} teto {'-' if teto == 9 else teto}: {len(x):4} ap {sum(v > 0 for v in x) / max(1, sum(v != 0 for v in x)):.0%} {sum(x):+6.1f} un ({fmean(x):+.1%} ±{1.96 * pstdev(x) / len(x) ** .5:.0%}) metades {sum(v for h, v in g if h == 0):+.1f}/{sum(v for h, v in g if h == 1):+.1f}")
