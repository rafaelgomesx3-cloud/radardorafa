"""Over limite (mais 1 gol, 70 a 80') nas odds reais, por faixa de valor da nossa conta junto com a da casa (usuário, 02/01/2027: "faça o mesmo com o over limite dentro da regra
dos 70 a 80 minutos"). Com 4+ chutes nos últimos 10 min; 1 aposta por jogo em cada faixa; até 2 gols de diferença. Só mede. Uso: python backtest/over_limite_faixas.py <pasta dados>"""
import json, sys
from pathlib import Path
from statistics import fmean, pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
from precificacao_futebol import MAIS
import odd_propria as op
X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[1]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if 70 <= x[1] <= 80 and abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
print(len({x[0] for x in X}), "jogos")
for casa in ("unibet", "bet365", "pinnacle"):
    for ch in (4, 0):
        for lo, hi in ((.03, .15), (0, .03), (-.03, 0), (-.06, -.03), (-.15, -.06)):
            for omin, omax in ((1.5, 3.5), (1.3, 1.5)):
                fe, r = set(), []
                for x in X:
                    v = x[7].get(f"{casa}|g|0")
                    if x[0] in fe or not v or not omin <= v[0] < omax + (omax == 3.5) or x[5] < ch: continue
                    p = MAIS(1, x[1], x[4]); m = op.mista(p, v[0], v[1])
                    if lo <= m * v[0] - 1 < hi: fe.add(x[0]); r.append((v[0], x[8] >= 1, m))
                if omin == 1.3 and len(r) < 8 or len(r) < 3: 
                    if omin == 1.5: print(f"  {casa:9} {ch}+ chutes valor {lo:+.0%} a {hi:+.0%}: {len(r)} apostas")
                    continue
                g = [o - 1 if w else -1 for o, w, _ in r]
                print(f"  {casa:9} {ch}+ chutes valor {lo:+.0%} a {hi:+.0%} odd {omin}-{omax}: {len(r):4} ap | saiu {fmean(w for _, w, _ in r):.0%} dizia {fmean(m for *_, m in r):.0%} | odd {fmean(o for o, *_ in r):.2f} | {sum(g):+.1f} un {100*fmean(g):+.1f}% ±{196*pstdev(g)/len(g)**.5:.0f}")
