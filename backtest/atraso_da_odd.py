"""Quanto atraso da odd a sincronia do basquete aguenta? (usuário, 29/12/2026: "3 minutos é muito tempo, não acha?"). NBA, total, Unibet, odds segundo a segundo.
O robô vê a odd de D segundos atrás e só alerta se havia valor (4 a 15%) com o placar daquela hora E ainda há com o de agora, aos 36, 39 e 42 min, até o primeiro alerta.
A pessoa abre a casa 30 s depois e entra só se a MESMA linha ainda pagar a mínima.
Uso: python backtest/atraso_da_odd.py ler <relogio.json> <saida.json> <parte.json.gz>... --fatia n/4   |   python backtest/atraso_da_odd.py medir <temporada.json> <saida.json>..."""
import json
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
DS, MARCAS, ENTRA = (0, 30, 60, 75, 90, 120, 150, 180), (36, 39, 42), 30

if sys.argv[1] == "ler":
    from nba_enxugar import em, jogos
    k = sys.argv.index("--fatia")
    n, de = map(int, sys.argv[k + 1].split("/"))
    N, out = json.load(open(sys.argv[2])), {}
    for arq in sys.argv[4:k]:
        for i, j in jogos(arq, n, de):
            if i not in N or "unibet" not in j["odds"]:
                continue
            p, ini, o, r = N[i]["p"], datetime.fromisoformat(j["ini"].replace("Z", "+00:00")).timestamp(), j["odds"]["unibet"], {}
            pares = [(float(q.split("|")[1]), s, o[q.replace("over", "under")]) for q, s in o.items() if q.startswith("p|") and q.endswith("over") and q.replace("over", "under") in o]
            for t in MARCAS:
                a = next((x for x in p if x[1] >= t * 60), None)
                if not a:
                    continue
                T, r[t] = a[0], []
                for d in DS:
                    x = [y for y in p if y[0] <= T - d][-1:]
                    c = [(abs(u - v), l, u, v, em(s, T - ini + ENTRA), em(z, T - ini + ENTRA)) for l, s, z in pares for u, v in [(em(s, T - ini - d), em(z, T - ini - d))] if u and v]
                    r[t].append([x[0][1:4], min(c)[1:]] if x and c else None)
            out[i] = r
    json.dump(out, open(sys.argv[3], "w"))
    sys.exit(print(n, len(out), "jogos"))

import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

P, G = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(sys.argv[2])}, json.load(open(sys.argv[2]))
R = {i: r for a in sys.argv[3:] for i, r in json.load(open(a)).items()}


def soma(pf, dec, pc, pv):
    f = [max(0, min(12, 12 * k + 12 - dec)) / 12 for k in range(4)]
    return sum(projecao.nova({}, pc, pv, 48 - dec, 48, *(sum(x * y for x, y in zip(z, f)) for z in pf)))


print("atraso | alertas | ainda pagava a mínima | entradas: acerto, lucro (metades)")
for z, d in enumerate(DS):
    al, g = 0, []
    for n, i in enumerate(sorted(R)):
        j = G.get(i)
        pf = j and P.get((j["c"], j["f"], tuple(j["m"][48])))
        if not pf:
            continue
        for t in map(str, MARCAS):
            q = R[i].get(t) or []
            if not q or not q[z] or not q[0]:
                continue
            (seg, pc, pv), (l, u, v, u30, v30) = q[z]
            agora, antes = q[0][0], (seg / 60, pc, pv)
            conta = lambda s: op.chance_basquete("total", soma(pf, *s), l, s[0] / 12)
            na, nb = conta((agora[0] / 60, *agora[1:])), conta(antes)
            pa, pb, fim = op.mista(na, u, v), op.mista(nb, u, v), sum(j["fim"])
            op_ = [(c * o - 1, s, o30, c) for c, o, o30, s, nossa in ((min(pa, pb), u, u30, 1, na), (1 - max(pa, pb), v, v30, -1, 1 - na)) if 1.5 <= o <= 3.5 and .04 <= c * o - 1 <= .15 and nossa >= .5]
            if op_:
                _, s, o30, c = max(op_)
                al += 1
                if o30 and o30 >= 1.04 / c - .005:
                    g.append((n % 2, 0 if fim == l else o30 - 1 if (fim - l) * s > 0 else -1))
                break
    x = [b for _, b in g]
    if len(x) > 4:
        print(f"{d:4} s | {al:4} | {len(x):4} ({len(x) / al:.0%}) | {sum(b > 0 for b in x) / sum(b != 0 for b in x):.0%} {sum(x):+6.1f} un ({fmean(x):+.1%} ±{1.96 * pstdev(x) / len(x) ** .5:.0%}) ({sum(b for a, b in g if a == 0):+.1f}/{sum(b for a, b in g if a == 1):+.1f})")
