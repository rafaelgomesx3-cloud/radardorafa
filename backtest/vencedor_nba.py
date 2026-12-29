"""NBA, VENCEDOR ao vivo pela nossa conta (pedido do usuário, 28/12/2026): a chance que ela diz bate com o que acontece?
Vencedor = handicap zero: diferença projetada (placar + linha de antes do jogo) e o erro do handicap (odd_propria). Resultado com prorrogação.
Uso: python backtest/vencedor_nba.py <temporada.json>"""
import collections
import json
import math
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
G = [j for j, *_ in cm.carregar(sys.argv[1])]
print(len(G), "jogos; exemplo de campos:", list(G[0])[:12], "| linha pré:", G[0]["sp"], "| placar final:", G[0].get("fim"))
sinal = fmean((1 if (j["fim"][0] - j["fim"][1]) * float(j["sp"]) > 0 else -1) for j in G if float(j["sp"]))
s = 1 if sinal > 0 else -1         # sp é a vantagem ou o handicap do mandante? decide pelo que acerta mais o vencedor
print("sinal da linha pré:", s, f"(acerto {abs(sinal):.2f})")
R = []
for n, j in enumerate(G):
    for t in range(6, 47):
        a, b = j["m"][t]
        d = projecao.diferenca(a - b, s * float(j["sp"]), 48 - t, 48)
        R.append((n, t, a - b, d, j["fim"][0] > j["fim"][1]))
phi = lambda d, m: min(.97, max(.03, .5 + .5 * math.erf(d / m / math.sqrt(2))))
for nome, lo, hi in (("jogo todo", 6, 46), ("6 a 23'", 6, 23), ("24 a 35'", 24, 35), ("36 a 44'", 36, 44)):
    F = collections.defaultdict(list)
    for n, t, dif, d, v in R:
        if lo <= t <= hi and not (t >= 36 and abs(dif) >= 20):
            p = phi(d, op.margem("hcp", t / 12))
            p, v = (p, v) if p >= .5 else (1 - p, not v)
            F[min(9, int(p * 10))].append((p, v, n))
    print(f"{nome}: " + " | ".join(f"disse {fmean(x[0] for x in f):.0%} saiu {fmean(x[1] for x in f):.0%} ({len({x[2] for x in f})} jogos)" for _, f in sorted(F.items())))
# margem própria do vencedor? ajusta na metade dos jogos, confere na outra
for metade in (0, 1):
    nota = lambda k, z: fmean(-math.log(p if v else 1 - p) for n, t, dif, d, v in R if n % 2 == z and t % 3 == 0 for p in [phi(d, k * op.margem("hcp", t / 12))])
    k = min((x / 20 for x in range(14, 29)), key=lambda k: nota(k, metade))
    print(f"metade {metade}: melhor margem = {k:.2f} x a do handicap; erro na outra metade {nota(k, 1 - metade):.4f} contra {nota(1, 1 - metade):.4f} sem mexer")
