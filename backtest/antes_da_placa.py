"""A casa já põe no preço o acréscimo longo ANTES da placa? (pedido do usuário, 28/12/2026: "se antecipar às placas")
Acréscimo previsto só pelos lances (gols, cartões, trocas, VAR), pesos da outra metade dos jogos. Preços reais da bet365 e da Unibet, minuto a minuto.
Uso: python backtest/antes_da_placa.py <pasta dados> <radar-stats/dados/futebol/jogos>"""
import json
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import canto_limite as cl  # noqa: E402
import cantos_odd_real as co  # noqa: E402
from acrescimo_sem_narracao import feats, hash_estavel, lances, resolver  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D, jogos = Path(sys.argv[1]), sys.argv[2]
V = json.load(open(D / "cantos_minuto.json", encoding="utf-8"))
P = {i: lances(x) for n in (0, 1) for i, x in json.load(open(D / f"paradas_{n}.json", encoding="utf-8")).items() if i in V}
G, _ = co.carregar([str(D / "historico" / f"parte{n}.json.gz") for n in (1, 2)], str(D / "cantos_minuto.json"), jogos)
B = {str(x["id"]): x for f in Path(jogos).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
lg = lambda i: V[i]["lg"].split("/")[1]
P = {i: x for i, x in P.items() if i in B}
ligas, lado = sorted({lg(i) for i in P}), {i: n % 2 for n, i in enumerate(sorted(P, key=hash_estavel))}
dif = lambda i, T: abs(sum(m <= T for m in B[i]["c"]["min_gols"]) - sum(m <= T for m in B[i]["f"]["min_gols"]))
FAIXA = {"1T": range(37, 46), "FT": range(82, 91)}
lin = lambda i, q, T: feats(P[i][0], q, T, dif(i, T), lg(i), ligas) + [T == t for t in FAIXA[q][1:]]
W = {(q, z): resolver(*zip(*[(lin(i, q, T), P[i][1][q]) for i in P if lado[i] != z and q in P[i][1] for T in FAIXA[q]])) for q in FAIXA for z in (0, 1)}
prev = lambda i, q, T: sum(a * b for a, b in zip(W[q, lado[i]], lin(i, q, T)))
G = [g for g in G if g["id"] in P and not any(l[0] == "verm" for l in P[g["id"]][0])]
print(len(G), "jogos com odds")
for q, cortes in (("1T", (2, 3, 4)), ("FT", (4, 5, 6))):
    for casa in ("bet365", "unibet"):
        print(f"\n=== {q} {casa}: chance da casa (sem margem) x o que saiu, por acréscimo previsto")
        for T in FAIXA[q]:
            R = [(prev(g["id"], q, T), *s) for g in G for s in [co.situacao(g, casa, q, T)] if s and s[2]]
            txt = []
            for a, b in ((-9, cortes[0]), (cortes[0], cortes[1]), (cortes[1], cortes[2]), (cortes[2], 99)):
                r = [x for x in R if a <= x[0] < b]
                if len(r) >= 12:
                    txt.append(f"{'<' + str(b) if a < 0 else str(a) + '+' if b > 90 else f'{a}-{b}'} min: {len(r):3} jogos, casa {fmean(x[3] for x in r):.0%} saiu {fmean(x[4] for x in r):.0%} odd {fmean(x[1] for x in r):.2f} ROI {fmean(x[1] * x[4] - 1 for x in r):+.0%}")
            print(f"  {T}' " + " | ".join(txt))
        for corte in cortes[1:]:
            for nome, ms in (("cedo", list(FAIXA[q])[:3]), ("meio", list(FAIXA[q])[3:6]), ("fim", list(FAIXA[q])[6:])):
                A = [[], []]
                for g in G:
                    for T in ms:
                        s = co.situacao(g, casa, q, T)
                        if s and prev(g["id"], q, T) >= corte and 1.4 <= s[0] <= 3.5:
                            A[lado[g["id"]]].append((s[0], s[3]))
                            break
                n = [sum(o - 1 if w else -1 for o, w in a) for a in A]
                print(f"  acréscimo {corte}+ {nome} ({ms[0]} a {ms[-1]}'), 1 por jogo, qualquer valor: {co.conta(A[0] + A[1])} | metades {n[0]:+.1f} e {n[1]:+.1f}")
