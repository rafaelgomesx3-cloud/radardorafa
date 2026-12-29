"""NBA, VENCEDOR ao vivo: a nossa conta (handicap zero) contra a odd REAL de cada casa (pedido do usuário, 28/12/2026). Uma aposta por jogo, no primeiro minuto com valor.
Uso: python backtest/vencedor_nba_odd_real.py <temporada.json> <relogio.json> <casa> <pasta nba com leve*.json> <parte.json.gz>...   (um processo por casa)"""
import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402
from nba_enxugar import em  # noqa: E402

IDADE = 60


def preparar(temporada, relogio, casa, pasta, partes):
    P, bruto, N = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(temporada)}, json.load(open(temporada)), json.load(open(relogio))
    pre = {i: j["pre"] for x in Path(pasta).glob("leve*.json") for i, j in json.load(open(x)).items()}
    out, fora = [], Counter()
    for a in partes:
        for i, j in json.load(gzip.open(a, "rt", encoding="utf-8")).items():
            g, o = bruto.get(i), j["odds"].get(casa) or {}
            pf = g and P.get((g["c"], g["f"], tuple(g["m"][48])))
            vant = next((-pre[i][c + "|s"][0] for c in ("pinnacle", "unibet", "bet365") if c + "|s" in pre.get(i, {})), None)
            h, w = next((s for q, s in o.items() if q.endswith("|home")), None), next((s for q, s in o.items() if q.endswith("|away")), None)
            motivo = "sem odd" if not h or not w else "sem perfil" if not pf else "sem linha pré" if vant is None else "placar diferente" if N.get(i, {"p": [[0] * 4]})["p"][-1][2:] != g["fim"] else None
            if motivo:
                fora[motivo] += 1
                continue
            p, ini, reg = N[i]["p"], datetime.fromisoformat(j["ini"].replace("Z", "+00:00")).timestamp(), []
            for t in range(6, 45):
                k, ant = next((x for x in p if x[1] >= t * 60), None), [x for x in p if x[1] <= t * 60]
                if not k or not ant:
                    continue
                T, pc, pv = k[0] - ini, ant[-1][2], ant[-1][3]
                x, y = em(h, T), em(w, T)
                if not x or not y:
                    fora["minutos fechados"] += 1
                    continue
                if T - max([z[0] for s in (h, w) for z in s if z[0] <= T]) > IDADE:
                    fora["minutos parados"] += 1
                    continue
                f = [max(0, min(12, 12 * q + 12 - t)) / 12 for q in range(4)]
                nv = projecao.nova({}, pc, pv, 48 - t, 48, *(sum(u * v for u, v in zip(z, f)) for z in pf))
                rs = projecao.resultado({}, pc, pv, 48 - t, 48, vant, nv)
                fora["minutos bons"] += 1
                reg.append((t, op.chance_basquete("hcp", rs[0] - rs[1], 0, t / 12), x, y, em(h, T + 30), em(w, T + 30), g["fim"][0] > g["fim"][1], vant, pc - pv))
            out.append((j["ini"], reg))
    return sorted(out, key=lambda x: x[0]), fora


def apostar(J, conta, vmin, vmax=.15, faixa=(6, 44), odd=(1.5, 3.5), depois=False):
    ap = []
    for n, (_, reg) in enumerate(J):
        for t, nossa, a, b, a30, b30, v, vant, dif in reg:
            if not faixa[0] <= t <= faixa[1] or (t >= 36 and abs(dif) >= 20):
                continue
            p = conta(nossa, a, b)
            k = next(((q, o, o30, v is lado, s) for q, o, o30, lado, s in ((p, a, a30, True, 1), (1 - p, b, b30, False, -1)) if odd[0] <= o <= odd[1] and vmin <= q * o - 1 <= vmax), None)
            if k:
                q, o, o30, ganhou, s = k
                if depois:
                    if not o30 or q * o30 < 1:
                        break          # fechou ou perdeu o valor em 30 s: não dava para entrar
                    o = o30
                ap.append((o, o - 1 if ganhou else -1, q, vant * s, dif * s, n * 2 >= len(J)))
                break
    return ap


def linha(rot, ap):
    if len(ap) < 8:
        return print(f"   {rot:38} {len(ap)} apostas")
    g = [x[1] for x in ap]
    print(f"   {rot:38} {len(ap):4} | {sum(x > 0 for x in g)}V {sum(x < 0 for x in g)}D ({fmean(x > 0 for x in g):.0%}) | odd {fmean(x[0] for x in ap):.2f} | {sum(g):+.1f} un | ROI {fmean(g):+.1%} (±{1.96 * pstdev(g) / len(g) ** .5:.0%}) | dizia {fmean(x[2] for x in ap):.0%}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    casa = sys.argv[3]
    J, fora = preparar(sys.argv[1], sys.argv[2], casa, sys.argv[4], sys.argv[5:])
    print(f"===== {casa}: {len(J)} jogos; {dict(fora)}")
    F, E = defaultdict(list), []
    for _, reg in J:
        for t, n, a, b, _, _, v, *_ in reg:
            if t % 3 == 0:
                F[min(9, int(n * 10))].append((n, v))
                E.append([-math.log(p if v else 1 - p) for p in (n, (1 / a) / (1 / a + 1 / b), op.mista(n, a, b))])
    print("   disse->saiu: " + " | ".join(f"{fmean(x[0] for x in v):.0%}->{fmean(x[1] for x in v):.0%}" for _, v in sorted(F.items())))
    print("   erro nossa / casa / mistura (menor = melhor): " + " / ".join(f"{fmean(x[z] for x in E):.4f}" for z in range(3)))
    m, so = op.mista, lambda n, a, b: n
    base = apostar(J, m, .03)
    linha("REGRA DO RADAR (mistura 3%+)", base)
    linha("  1ª metade da temporada", [x for x in base if not x[5]])
    linha("  2ª metade", [x for x in base if x[5]])
    linha("  entrando 30 s depois", apostar(J, m, .03, depois=True))
    for a, b in ((6, 23), (24, 35), (36, 44)):
        linha(f"  só {a} a {b}'", apostar(J, m, .03, faixa=(a, b)))
        linha(f"  só {a} a {b}', 30 s depois", apostar(J, m, .03, faixa=(a, b), depois=True))
    for nome, f in (("favorito do pré", lambda x: x[3] > 0), ("zebra do pré", lambda x: x[3] < 0), ("ganhando", lambda x: x[4] > 0), ("perdendo", lambda x: x[4] < 0), ("favorito perdendo", lambda x: x[3] > 0 > x[4])):
        linha("  " + nome, [x for x in base if f(x)])
    linha("mistura 4%+", apostar(J, m, .04))
    linha("mistura 6%+", apostar(J, m, .06))
    linha("mistura 3%+, odd 1,20 a 6,00", apostar(J, m, .03, odd=(1.2, 6)))
    linha("só a nossa conta 5%+", apostar(J, so, .05))
    linha("só a nossa conta 10%+ sem teto", apostar(J, so, .10, 9))


if __name__ == "__main__":
    main()
