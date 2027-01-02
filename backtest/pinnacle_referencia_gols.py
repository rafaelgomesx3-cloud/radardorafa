"""A Pinnacle pode ser a referência de gols ao vivo? (usuário, 02/01/2027). Odds gravadas no mesmo minuto (gols_odd_real): valor da odd da bet365 e da Unibet pela Pinnacle sem margem,
pela nossa conta e pela conta do robô (nossa + casa). 1 aposta por jogo. Também: quem erra menos a chance. Só mede. Uso: python backtest/pinnacle_referencia_gols.py <pasta dados>"""
import json, sys
from pathlib import Path
from statistics import fmean, pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
from precificacao_futebol import MAIS, perda
import odd_propria as op
X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[1]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = sorted((x for x in X if abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))), key=lambda x: x[1])
semv = lambda v: (1 / v[0]) / (1 / v[0] + 1 / v[1])
for nome, de, ate, k in (("OVER LIMITE, mais 1 gol, 70 a 80'", 70, 80, 0), ("OVER À FRENTE, mais 2 gols, 46 a 65'", 46, 65, 1)):
    Y = [x for x in X if de <= x[1] <= ate]
    print(f"\n{nome}: {len({x[0] for x in Y})} jogos")
    for casa in ("bet365", "unibet"):
        E = {}
        for x in Y:
            v, q = x[7].get(f"{casa}|g|{k}"), x[7].get(f"pinnacle|g|{k}")
            if v and q:
                n = MAIS(k + 1, x[1], x[4]); w = x[8] >= k + 1
                E.setdefault(x[0], []).append((perda(semv(q), w), perda(n, w), perda(op.mista(n, v[0], v[1]), w), perda(semv(v), w), perda((n + semv(q)) / 2, w)))
        j = [[fmean(z) for z in zip(*e)] for e in E.values()]
        print(f"  erro da chance (menor = melhor), {casa} e Pinnacle juntas, {len(j)} jogos: Pinnacle {fmean(z[0] for z in j):.4f} | nossa {fmean(z[1] for z in j):.4f} | robô (nossa+casa) {fmean(z[2] for z in j):.4f} | {casa} {fmean(z[3] for z in j):.4f} | nossa+Pinnacle {fmean(z[4] for z in j):.4f}"
              + f" | Pinnacle - robô {1e4*fmean(z[0]-z[2] for z in j):+.0f} ±{1.96e4*pstdev([z[0]-z[2] for z in j])/len(j)**.5:.0f} x10.000")
        for ch in (4, 0):
            for r, f in (("Pinnacle diz 0%+", lambda a, b: a >= 0), ("Pinnacle diz 3%+", lambda a, b: a >= .03), ("robô diz 0%+", lambda a, b: b >= 0), ("os dois 0%+", lambda a, b: a >= 0 and b >= 0), ("Pinnacle nega (< 0) e robô 0%+", lambda a, b: a < 0 <= b)):
                fe = {}
                for x in Y:
                    v, q = x[7].get(f"{casa}|g|{k}"), x[7].get(f"pinnacle|g|{k}")
                    if x[0] in fe or x[5] < ch or not v or not q or not 1.5 <= v[0] <= 3.5:
                        continue
                    a, b = semv(q) * v[0] - 1, op.mista(MAIS(k + 1, x[1], x[4]), v[0], v[1]) * v[0] - 1
                    if max(a, b) <= .15 and f(a, b):
                        fe[x[0]] = (v[0], x[8] >= k + 1, v[2])
                g = [o - 1 if w else -1 for o, w, _ in fe.values()]; h = [o - 1 if w else -1 for _, w, o in fe.values() if o]
                print(f"    {casa:7} {ch}+ chutes | {r:32} {len(g):4} ap" + (f" {sum(w for _, w, _ in fe.values())}V | {sum(g):+.1f} un {100*fmean(g):+.1f}% ±{196*pstdev(g)/len(g)**.5:.0f} | entrando 30 s depois {100*fmean(h) if h else 0:+.1f}% (n{len(h)})" if len(g) > 2 else ""))
