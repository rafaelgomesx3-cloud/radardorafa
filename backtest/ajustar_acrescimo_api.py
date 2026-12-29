"""Pesos do acréscimo previsto só com gols, cartões, trocas e VAR (API-Football), para canto_limite.API_*. Um peso por fator e uma constante por minuto.
Confere em metade dos jogos o que foi ajustado na outra e, no fim, ajusta em todos. Uso: python backtest/ajustar_acrescimo_api.py <pasta dados> <radar-stats/dados/futebol/jogos>"""
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from acrescimo_sem_narracao import feats, hash_estavel, lances, resolver  # noqa: E402

pasta = Path(sys.argv[1])
V = json.load(open(pasta / "cantos_minuto.json", encoding="utf-8"))
PAR = {k: v for n in (0, 1) for k, v in json.load(open(pasta / f"paradas_{n}.json", encoding="utf-8")).items()}
B = {str(x["id"]): x for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
J = {i: (*lances(P), V[i]["lg"].split("/")[1]) for i, P in PAR.items() if i in V and i in B}
ligas = sorted({j[2] for j in J.values()})
lado = {i: n % 2 for n, i in enumerate(sorted(J, key=hash_estavel))}
dif = lambda i, T: abs(sum(m <= T for m in B[i]["c"]["min_gols"]) - sum(m <= T for m in B[i]["f"]["min_gols"]))
nomes = ["subs", "var", "gols", "amar", "verm", "d0", "d2"]
for tempo, Ts in (("1T", range(39, 46)), ("FT", range(84, 91))):
    def linha(i, T):
        ls, pl, lg = J[i]
        f = feats(ls, tempo, T, dif(i, T), lg, ligas)
        # ordem: até 8 colunas quase sem freio, depois as ligas e os minutos com freio leve (resolver)
        return f + [T == t for t in Ts[1:]]
    com = [i for i in J if tempo in J[i][1]]
    def ajusta(ids):
        return resolver(*zip(*[(linha(i, T), J[i][1][tempo]) for i in ids for T in Ts]))
    W = {z: ajusta([i for i in com if lado[i] != z]) for z in (0, 1)}
    for T in (Ts[0], Ts[3]):
        r = [(J[i][1][tempo], sum(a * b for a, b in zip(W[lado[i]], linha(i, T)))) for i in com]
        y, p = [a for a, _ in r], [b for _, b in r]
        c = (fmean(a * b for a, b in r) - fmean(y) * fmean(p)) / pstdev(y) / pstdev(p)
        s = [a for a, b in r if b >= {"1T": 3, "FT": 5}[tempo]]
        print(f"{tempo} {T}': {len(r)} jogos, erro médio {fmean(abs(a - b) for a, b in r):.2f}, correlação {c:.2f}, longos {len(s)}: anunciado {fmean(s):.2f}")
    w = ajusta(com)
    n = 8 + len(ligas)
    print(tempo, "CONST", {T: round(w[0] + (w[n + k - 1] if k else 0), 2) for k, T in enumerate(Ts)})
    print(tempo, "PESOS", dict(zip(nomes, (round(x, 2) for x in w[1:8]))))
    print(tempo, "LIGA", dict(zip(ligas, (round(x, 2) for x in w[8:n]))), "| média das ligas", round(fmean(w[8:n]), 2))
