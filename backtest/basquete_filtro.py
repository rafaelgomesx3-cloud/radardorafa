"""Regra de hoje x filtro de qualidade na NBA ao vivo, como o radar faz: por jogo, 1 aposta de pontos e 1 de resultado, a primeira que aparece (29/12/2026).
Valor 4% a 15%, projeção a favor. A diferença é medida jogo a jogo (pareada). Uso: python backtest/basquete_filtro.py <tabela.json>..."""
import json
import random
import sys
from collections import defaultdict
from statistics import fmean, pstdev

sys.stdout.reconfigure(encoding="utf-8")
R = [r for x in sys.argv[1:] for r in json.load(open(x))]
s = lambda r: ((r[13] - r[14]) * r[7], (r[16] or 0) * r[7])
da = lambda r: r[8] * r[7] < 0
zebra_atras = lambda r: r[8] * r[7] > 0 and s(r)[0] < 0 and s(r)[1] < 0
TOT = {"jogo todo (hoje)": lambda r: True, "24-44'": lambda r: r[4] >= 24, "36-44'": lambda r: r[4] >= 36, "Over 24-44' + Under 36-44'": lambda r: r[4] >= (24 if r[7] == 1 else 36), "só Over 36-44'": lambda r: r[4] >= 36 and r[7] == 1}
HCP = {"os dois lados (hoje)": lambda r: True, "só quem dá pontos": da, "dá pontos + zebra perdendo": lambda r: da(r) or zebra_atras(r)}
random.seed(1)
for casa in ("unibet", "pinnacle"):
    for m, F in (("p", TOT), ("s", HCP)):
        J = defaultdict(list)
        for r in R:
            if r[5] == casa and r[6] == m and .04 <= r[11] * r[9] - 1 and r[12] >= .5 and 6 <= r[4] <= 44:
                J[r[1], r[0]].append(r)
        ids = sorted({(r[1], r[0]) for r in R if r[5] == casa and r[6] == m})
        base = None
        print(f"\n{casa} {'TOTAL' if m == 'p' else 'HANDICAP'} ({len(ids)} jogos)")
        for nome, f in F.items():
            L = {}
            for i in ids:
                r = next((r for r in sorted(J.get(i, []), key=lambda r: (r[4], -r[11] * r[9])) if f(r)), None)
                if r:
                    L[i] = [0 if r[17] == 0 else o - 1 if r[17] > 0 else -1 for o in (r[9], r[10]) if o] + [r[17]]
            g = [v[0] for v in L.values()]
            q = [sum(L[i][0] for i in ids[k::2] if i in L) for k in (0, 1)]
            t = [v[1] for v in L.values() if len(v) == 3]
            txt = f"   {nome:28} {len(g):3} ap ({len(g) / len(ids) * 12:.1f} em 12 jogos) {sum(x > 0 for x in g) / sum(x != 0 for x in g):.0%} {sum(g):+6.1f} un ({fmean(g):+.1%} ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) metades {q[0]:+.1f}/{q[1]:+.1f} | 30 s depois {sum(t):+.1f} em {len(t)}"
            v = [L[i][0] if i in L else 0 for i in ids]
            if base is None:
                base = v
            else:
                d = [a - b for a, b in zip(v, base)]
                b = sorted(sum(random.choices(d, k=len(d))) for _ in range(1500))
                txt += f" | contra hoje {sum(d):+.1f} un (de {b[37]:+.0f} a {b[1462]:+.0f})"
            print(txt)
