"""Prova geral da precificação do basquete (usuário, 29/12/2026: "refaça a precificação da NBA e da EuroLeague, quero tudo muito bem assentado").
  nova   <jogos_2026-27.json> <pasta dos dados>       a conta de hoje na temporada que a calibragem nunca viu
  peso   <temporada.json | el:pasta> <leve.json>...   quanto pesar a nossa conta contra a da casa, com odds reais (erro da chance e lucro)"""
import collections
import json
import math
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import linha_pre  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

FI = lambda z: .5 + .5 * math.erf(z / math.sqrt(2))
DESV = (-9, -6, -4, -2, 2, 4, 6, 9)
lp = lambda p, y: -math.log(max(1e-6, p if y else 1 - p))
ic = lambda v: 1.96 * pstdev(v) / len(v) ** .5


def relatorio(nome, E, el):
    print(f"\n=== {nome}")
    for k in ("total", "hcp", "time"):
        F, por = collections.defaultdict(list), []
        for t, es in sorted(E[k].items()):
            s, mais = op.margem(k, t / (10 if el else 12), el), op.MAIS_EL[k] if el else 0
            es = [e - mais for e in es]
            perda = lambda m: fmean(lp(min(.97, max(.03, FI(-d / (s * m)))), e > d) for e in es for d in DESV)
            por.append(f"{t}': viés {fmean(es):+.1f} ±{ic(es):.1f}, melhor margem x{min((x / 20 for x in range(14, 30)), key=perda):.2f}")
            for e in es:
                for d in DESV:
                    F[min(9, int(FI(-d / s) * 10))].append((FI(-d / s), e > d))
        print(f"{k:5} {len(es)} | " + " | ".join(por))
        print("      disse->saiu: " + " | ".join(f"{fmean(x[0] for x in v):.0%}->{fmean(x[1] for x in v):.0%}" for i, v in sorted(F.items()) if i >= 5))


def nova(arq, pasta):
    G = sorted((j for j in json.load(open(arq, encoding="utf-8")) if len(j["c"]["q"]) >= 4 and j["c"]["pts"] and j["fase"] == 2), key=lambda j: j["inicio"])
    T, S, E, ant = collections.defaultdict(lambda: {"casa": [], "fora": []}), [[0, 1e-9] for _ in range(4)], {k: collections.defaultdict(list) for k in ("total", "hcp", "time")}, []

    def perfil(t, adv, l):
        a, o, b = T[t], T[adv], "fora" if l == "casa" else "casa"
        x, y = a[l] if len(a[l]) >= 4 else a["casa"] + a["fora"], o[b] if len(o[b]) >= 4 else o["casa"] + o["fora"]
        if min(len(x), len(y)) < 4:
            return None
        L = [z[0] / z[1] for z in S]
        return [L[i] + .65 * (fmean(q[0][i] for q in x) - L[i] + fmean(q[1][i] for q in y) - L[i]) for i in range(4)]
    dias = collections.defaultdict(list)
    for j in G:
        dias[j["inicio"][:10]].append(j)
    for d in sorted(dias):
        mando, r = linha_pre.calcular(ant) if len(ant) >= linha_pre.MIN_JOGOS else (0, {})
        for j in dias[d]:
            c, f, qc, qf = j["c"]["time"], j["f"]["time"], j["c"]["q"], j["f"]["q"]
            a, b, x, y = perfil(c, f, "casa"), perfil(f, c, "fora"), r.get(c), r.get(f)
            if not (a and b and x and y):
                continue
            for q in (1, 2, 3):
                pc, pf, t = sum(qc[:q]), sum(qf[:q]), 12 * q
                nv = projecao.nova({}, pc, pf, 48 - t, 48, sum(a[q:]), sum(b[q:]))
                rs = projecao.resultado({}, pc, pf, 48 - t, 48, mando + x[0] - y[0], nv)
                E["total"][t].append(j["c"]["pts"] + j["f"]["pts"] - sum(nv))
                E["hcp"][t].append(j["c"]["pts"] - j["f"]["pts"] - rs[0] + rs[1])
                E["time"][t] += [j["c"]["pts"] - nv[0], j["f"]["pts"] - nv[1]]
        for j in dias[d]:
            qc, qf = j["c"]["q"][:4], j["f"]["q"][:4]
            T[j["c"]["time"]]["casa"].append((qc, qf))
            T[j["f"]["time"]]["fora"].append((qf, qc))
            ant.append((d, j["c"]["time"], j["f"]["time"], qc, qf))
            for k in range(4):
                S[k][0] += qc[k] + qf[k]
                S[k][1] += 2
    relatorio("NBA 2026/27 (nunca vista; handicap pela força dos times, sem a linha de antes do jogo)", E, False)
    import basquete_odd_real as b
    P, R, E = b.perfis_el(pasta), json.load(open(Path(pasta) / "el_relogio.json")), {k: collections.defaultdict(list) for k in ("total", "hcp", "time")}
    for i, (pa, pb, v) in P.items():
        if not i.startswith("E2026") or R[i]["p"][-1][1] > 2401:      # como na calibragem: sem prorrogação
            continue
        p, (fc, ff) = R[i]["p"], R[i]["fim"]
        for t in (10, 15, 20, 25, 28, 30, 33, 35, 37):
            pc, pf = (max([x[k] for x in p if x[1] <= t * 60] or [0]) for k in (2, 3))
            q = [max(0, min(10, 10 * k + 10 - t)) / 10 for k in range(4)]
            nv = projecao.nova({}, pc, pf, 40 - t, 40, *(sum(x * y for x, y in zip(z, q)) for z in (pa, pb)))
            rs = projecao.resultado({}, pc, pf, 40 - t, 40, v, nv)
            E["total"][t].append(fc + ff - sum(nv))
            E["hcp"][t].append(fc - ff - rs[0] + rs[1])
            E["time"][t] += [fc - nv[0], ff - nv[1]]
    relatorio("EUROLEAGUE 2026/27 (nunca vista)", E, True)


def peso(temporada, leves):
    import basquete_odd_real as b
    el, (J, _) = temporada.startswith("el:"), b.preparar(temporada, leves)
    PS = (0, .25, .4, .5, .6, .75, 1)
    fx = ((30, 37),) if el else ((6, 23), (24, 35), (36, 44))
    minimo = .03 if el else .04
    print(len(J), "jogos | erro da chance por peso da nossa conta (0 = só a casa, 1 = só a nossa); embaixo, lucro apostando com cada peso")
    for casa in ("unibet", "bet365", "pinnacle"):
        for m in ("p", "s", "pt"):
            for f0, f1 in fx:
                D, B = {p: [] for p in PS}, {p: [] for p in PS}
                for n, (_, reg) in enumerate(J):
                    L = [r for r in reg if r[1] == casa and (r[2] if r[2] in "ps" else "pt") == m and f0 <= r[0] <= f1]
                    if not L:
                        continue
                    for p in PS:
                        q = [(op.mista(r[3], r[5], r[6], p), r) for r in L]
                        v = [lp(c, r[9] > 0) for c, r in q if r[9]]
                        if v:
                            D[p].append(fmean(v))
                        feito = set()
                        for c, r in q:
                            for z, x, o in ((1, c, r[5]), (-1, 1 - c, r[6])):
                                if 1.5 <= o <= 3.5 and minimo <= x * o - 1 <= .15 and r[2] not in feito and (x > .0 and (r[3] if z == 1 else 1 - r[3]) >= .5):
                                    feito.add(r[2])
                                    B[p].append((n % 2, 0 if not r[9] else o - 1 if r[9] * z > 0 else -1))
                if len(D[0]) < 50:
                    continue
                dif = [x - y for x, y in zip(D[.5], D[0])]
                print(f"{casa:8} {({'p': 'total', 's': 'handicap', 'pt': 'time'})[m]:8} {f0}-{f1} ({len(D[0])}) " + " ".join(f"{p:g}:{fmean(D[p]):.4f}" for p in PS) + f" | meio a meio - casa {fmean(dif):+.4f} ±{ic(dif):.4f}")
                print("            " + " ".join(f"{p:g}: {len(B[p])} ap {sum(x for _, x in B[p]):+.1f} ({sum(x for h, x in B[p] if h == 0):+.0f}/{sum(x for h, x in B[p] if h == 1):+.0f})" for p in PS[1:] if B[p]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    nova(*sys.argv[2:4]) if sys.argv[1] == "nova" else peso(sys.argv[2], sys.argv[3:])
