"""Placar (balldontlie) e odd (PropLine) de horas diferentes: quanto alerta falso cria, e o que a conferência tira? (usuário, 29/12/2026: "crie um mecanismo de
sincronização"). NBA, total de pontos, Unibet segundo a segundo, um alerta por jogo entre os 24 e os 44 min (Under só desde os 36), valor de 4 a 15%.
A pessoa abre a casa 30 s depois e entra só se a MESMA linha ainda pagar a mínima.
Uso: python backtest/sincronia_placar_odd.py ler <relogio.json> <saida.json> <parte.json.gz>... --fatia n/3   |   ... medir <temporada.json> <saida.json>..."""
import json
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8")
DS, ENTRA = (0, 20, 30, 40, 55), 30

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
            for t in range(24, 45):
                a = next((x for x in p if x[1] >= t * 60), None)
                if not a:
                    continue
                T = a[0]
                pl = [([y for y in p if y[0] <= T - d][-1:] or [None])[0] for d in DS]
                od = []
                for d in DS:
                    c = [(abs(u - v), l, u, v, em(s, T - ini + ENTRA), em(z, T - ini + ENTRA)) for l, s, z in pares for u, v in [(em(s, T - ini - d), em(z, T - ini - d))] if u and v]
                    od.append(min(c)[1:] if c else None)
                r[t] = [[x and x[1:4] for x in pl], od]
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


def rodar(d_odd, placares, folga=None):
    """Alertas com a odd de d_odd s atrás, exigindo valor com TODOS os placares pedidos (segundos atrás). folga = valor mínimo com o placar antigo, quando menor
    que os 4% do placar de agora (o valor e a mínima são os de agora; None = a pior das duas contas). Devolve {jogo: (min, sentido, lucro ou None)}."""
    out = {}
    for i in sorted(R):
        j = G.get(i)
        pf = j and P.get((j["c"], j["f"], tuple(j["m"][48])))
        if not pf:
            continue
        for t in range(24, 45):
            pl, od = R[i].get(str(t)) or (None, None)
            q = od and od[DS.index(d_odd)]
            ss = [pl[DS.index(x)] for x in placares] if pl else [None]
            if not q or not all(ss) or any(x[0] < 1380 for x in ss):
                continue
            l, u, v, u30, v30 = q
            ns = [op.chance_basquete("total", soma(pf, s[0] / 60, s[1], s[2]), l, s[0] / 60 / 12) for s in ss]
            ms, fim = [op.mista(n, u, v) for n in ns], sum(j["fim"])
            ops = [(c * o - 1, s, o30, c) for c, o, o30, s, nossa in ((min(ms), u, u30, 1, min(ns)), (1 - max(ms), v, v30, -1, 1 - max(ns)))
                   if 1.5 <= o <= 3.5 and .04 <= c * o - 1 <= .15 and nossa >= .5 and (s > 0 or t >= 36)]
            if folga is not None:
                c0 = lambda s, m: m if s > 0 else 1 - m
                ops = [(c0(s, ms[0]) * o - 1, s, o30, c0(s, ms[0])) for s, o, o30 in ((1, u, u30), (-1, v, v30)) if 1.5 <= o <= 3.5 and .04 <= c0(s, ms[0]) * o - 1 <= .15
                       and c0(s, ns[0]) >= .5 and (s > 0 or t >= 36) and all(folga <= c0(s, m) * o - 1 <= .15 for m in ms[1:])]
            if ops:
                _, s, o30, c = max(ops)
                out[i] = t, s, (0 if fim == l else o30 - 1 if (fim - l) * s > 0 else -1) if o30 and o30 >= 1.04 / c - .005 else None
                break
    return out


def linha(nome, A):
    x = [(k % 2, A[i][2]) for k, i in enumerate(sorted(R)) if i in A and A[i][2] is not None]
    b = [v for _, v in x]
    h = [sum(v for k, v in x if k == m) for m in (0, 1)]
    print(f"  {nome:58} {len(A):4} alertas | ainda pagava {len(b):4} ({len(b) / max(1, len(A)):.0%}) | acerto {sum(v > 0 for v in b) / max(1, sum(v != 0 for v in b)):.0%} | "
          f"{sum(b):+6.1f} un ({fmean(b):+.1%} ±{1.96 * pstdev(b) / len(b) ** .5:.0%}) (metades {h[0]:+.1f}/{h[1]:+.1f})")


print(len(R), "jogos")
linha("tudo na mesma hora (o ideal)", rodar(0, [0]))
for d in (20, 30, 40, 55):
    print(f"ODD de {d} s atrás, placar de agora")
    linha("hoje: passa sem conferir", rodar(d, [0]))
    linha("conferindo com o placar da hora da odd", rodar(d, [0, d]))
for d in (20, 40):
    print(f"PLACAR de {d} s atrás, odd de agora")
    linha("hoje: manda assim", rodar(0, [d]))
    linha("relendo o placar antes de mandar", rodar(0, [d, 0]))


print("\nEXIGÊNCIA com o placar da hora da odd (com o de agora são sempre 4%)")
soma_ = {}
for d in (20, 30, 40, 55):
    print(f"ODD de {d} s atrás")
    for nome, fo in (("sem conferir", -9), ("valor -4% ou mais", -.04), ("valor 0% ou mais", 0), ("valor 2% ou mais", .02), ("valor 4% ou mais", .04)):
        A = rodar(d, [0] if fo == -9 else [0, d], fo)
        linha(nome, A)
        for i, (_, _, g) in A.items():
            soma_.setdefault(nome, []).append((g, sorted(R).index(i) % 2) if g is not None else None)
print("\nSOMA das 4 idades (as mesmas partidas, serve só para comparar)")
for nome, x in soma_.items():
    b = [v for v in x if v]
    print(f"  {nome:20} {len(x) / 4:5.0f} alertas | ainda pagava {len(b) / 4:4.0f} ({len(b) / len(x):.0%}) | {sum(v for v, _ in b) / 4:+5.1f} un, {fmean(v for v, _ in b):+.1%} por aposta | metades {sum(v for v, m in b if m == 0) / 4:+.1f}/{sum(v for v, m in b if m) / 4:+.1f}")
