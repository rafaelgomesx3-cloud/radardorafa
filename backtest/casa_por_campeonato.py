"""As casas precificam gols ao vivo de forma diferente por campeonato? (usuário, 02/01/2027: "temos que aplicar nessa regra a odd justa por campeonato - as casas precificam de forma diferente
times e campeonatos"). Odds gravadas no mesmo minuto. Por liga: margem da casa, quanto a casa dá de chance a mais ou a menos que a Pinnacle e que a nossa conta, e saiu x dito. Prova: correção por
liga aprendida numa metade dos jogos melhora a outra? Só mede. Uso: python backtest/casa_por_campeonato.py <pasta dados do backtest>"""
import collections, json, random, sys
from pathlib import Path
from statistics import fmean, pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
from precificacao_futebol import MAIS, perda
import odd_propria as op
D = Path(sys.argv[1])
LG = {i: v["lg"].split("/")[-1] + " " + v["lg"].split("/")[-2][:3] if "/" in v["lg"] else v["lg"] for i, v in json.loads((D / "cantos_minuto.json").read_text(encoding="utf-8")).items()}
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = [x for x in X if abs(x[2] - x[3]) <= 2 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))]
semv = lambda v: (1 / v[0]) / (1 / v[0] + 1 / v[1])
ic = lambda v: 1.96 * pstdev(v) / len(v) ** .5 if len(v) > 1 else 9
for nome, de, ate, k in (("OVER À FRENTE, mais 2 gols, 46 a 65'", 46, 65, 1), ("OVER LIMITE, mais 1 gol, 70 a 80'", 70, 80, 0)):
    for casa in ("bet365", "unibet"):
        J = collections.defaultdict(list)
        for x in X:
            v, q = x[7].get(f"{casa}|g|{k}"), x[7].get(f"pinnacle|g|{k}")
            if de <= x[1] <= ate and v:
                p = MAIS(k + 1, x[1], x[4])
                J[x[0]].append((1 / v[0] + 1 / v[1] - 1, semv(v), semv(q) if q else None, p, op.mista(p, v[0], v[1]), x[8] >= k + 1))
        G = {}                          # um jogo = uma medida (média dos minutos)
        for i, z in J.items():
            c = [(a[1] - a[2]) for a in z if a[2] is not None]
            G[i] = (LG[str(i)], fmean(a[0] for a in z), fmean(c) if c else None, fmean(a[1] - a[3] for a in z), fmean(a[5] - a[4] for a in z), fmean(a[5] - a[1] for a in z))
        print(f"\n{nome} | {casa}: {len(G)} jogos. Em pontos de chance do Over; + na casa = ela acha o Over mais provável (paga menos)")
        L = collections.defaultdict(list)
        for g in G.values():
            L[g[0]].append(g)
        for lg, z in sorted(L.items(), key=lambda a: -len(a[1])):
            if len(z) < 25:
                continue
            c = [g[2] for g in z if g[2] is not None]
            print(f"  {lg:26} n{len(z):3} margem {100*fmean(g[1] for g in z):.1f}% | casa-Pinnacle {100*fmean(c):+.1f} ±{100*ic(c):.1f} | casa-nossa {100*fmean(g[3] for g in z):+.1f} ±{100*ic([g[3] for g in z]):.1f} | saiu-robô {100*fmean(g[4] for g in z):+.1f} ±{100*ic([g[4] for g in z]):.0f}")
        # prova: corrige a chance do robô pelo erro da liga (puxado para zero com 50 jogos) aprendido na outra metade, 40 sorteios
        R = random.Random(1); ids = sorted(G); ganho, folga = [], []
        for _ in range(40):
            R.shuffle(ids); h = len(ids) // 2
            for apr, prova in ((ids[:h], ids[h:]), (ids[h:], ids[:h])):
                E, C = collections.defaultdict(list), collections.defaultdict(list)
                for i in apr:
                    E[G[i][0]].append(G[i][4]); C[G[i][0]].append(G[i][3])
                geral = fmean(G[i][3] for i in apr)
                d = []
                for i in prova:
                    aj = sum(E[G[i][0]]) / (len(E[G[i][0]]) + 50)
                    d.append(fmean(perda(min(.97, max(.03, a[4] + aj)), a[5]) - perda(a[4], a[5]) for a in J[i]))
                ganho.append(fmean(d))
                cl = {lg: (sum(z) + 20 * geral) / (len(z) + 20) for lg, z in C.items()}      # a diferença de preço da casa por liga se repete na outra metade?
                folga.append(fmean((G[i][3] - cl.get(G[i][0], geral)) ** 2 for i in prova) / fmean((G[i][3] - geral) ** 2 for i in prova) - 1)
        print(f"  PROVA: corrigir a chance por liga muda o erro em {1e4*fmean(ganho):+.0f} x10.000 (negativo = melhora), melhora em {sum(g < 0 for g in ganho)}/{len(ganho)} divisões | saber a liga explica {-100*fmean(folga):+.1f}% da diferença casa x nossa")
