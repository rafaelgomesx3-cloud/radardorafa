"""Over 1.5 ao vivo na odd REAL (pergunta do usuário, 28/12/2026). Usa a tabela de gols_odd_real.py; 1 aposta por jogo; sem os 3 minutos depois de um gol.
Uso: python backtest/over15_odd_real.py <pasta dados>"""
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[1]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if x[2] + x[3] <= 1 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
print(len(lado), "jogos com 0 ou 1 gol e odd")


def caso(nome, casa, gols, de, ate, chutes, regra, odd=(1.5, 3.5)):
    feito, r, r30 = set(), [], []
    for i, T, a, b, o25, ch, _, od, falta, _ in X:
        k = 1 - a - b
        v = od.get(f"{casa}|g|{k}")
        if i in feito or a + b not in gols or not de <= T <= ate or ch < chutes or not v or not odd[0] <= v[0] <= odd[1]:
            continue
        p = aovivo.chance_over15(T, a + b, o25) if T >= 46 else aovivo.chance_mais(k + 1, T, o25)
        m = op.mista(p, v[0], v[1])
        if regra == "tudo" or (regra == "nossa" and .05 <= p * v[0] - 1 <= .15) or (regra == "novo" and .03 <= m * v[0] - 1 <= .15 and (T < 46 or p * v[0] >= 1.05)):
            feito.add(i)
            r.append((v[0], falta > k, lado[i], p))
            if v[2] and (regra == "tudo" or m * v[2] >= 1):
                r30.append((v[2], falta > k))
    g = [o - 1 if w else -1 for o, w, *_ in r]
    if len(g) < 5:
        return print(f"  {nome}: {len(g)} apostas")
    n = [sum(y for y, x in zip(g, r) if x[2] == z) for z in (0, 1)]
    print(f"  {nome}: {len(g)} ap | {sum(x[1] for x in r)}V {sum(not x[1] for x in r)}D ({fmean(x[1] for x in r):.0%}, dizia {fmean(x[3] for x in r):.0%}) | odd {fmean(x[0] for x in r):.2f} | {sum(g):+.1f} un | {fmean(g):+.1%} (±{1.96 * pstdev(g) / len(g) ** .5:.0%}) | metades {n[0]:+.1f} {n[1]:+.1f} | 30 s {sum(o - 1 if w else -1 for o, w in r30):+.1f} em {len(r30)}")


for casa in ("unibet", "bet365", "pinnacle"):
    print("===", casa)
    for nome, gols, de, ate in (("0-1 gol, 12-39'", (0, 1), 12, 39), ("1 gol, 48-65'", (1,), 48, 65), ("1 gol, 66-80'", (1,), 66, 80), ("0x0, 48-65' (hoje barrado)", (0,), 48, 65)):
        caso(f"{nome}, modelo novo com 4+ chutes", casa, gols, de, ate, 4, "novo")
        caso(f"{nome}, modelo novo sem olhar chutes", casa, gols, de, ate, 0, "novo")
        caso(f"{nome}, só a nossa conta 5%+", casa, gols, de, ate, 0, "nossa")
        caso(f"{nome}, entrar em tudo com 4+ chutes", casa, gols, de, ate, 4, "tudo")
