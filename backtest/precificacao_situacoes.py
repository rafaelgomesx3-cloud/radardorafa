"""A nossa conta erra para algum lado em situações especiais? (usuário, 29/12/2026: "quero tudo muito bem assentado"). Viés = final menos projeção.
Mede em dois grupos separados de jogos: só vale o que se repete nos dois. Depois testa a correção (ritmo do jogo e goleada) ajustada num grupo e conferida no outro.
Uso: python backtest/precificacao_situacoes.py <nba_2025-26.json> <pasta com el2024/el2025/el_relogio>"""
import collections
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402
from calibrar_margem import DESVIOS, perda  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")


def linhas_nba():
    """[(grupo, minuto, dif, vantagem pré, pontos a mais que o perfil esperava até agora, erro do total, erro do handicap, resta do perfil)]"""
    R = cm.carregar(sys.argv[1])
    for n, (j, a, b) in enumerate(R):
        for t in (12, 18, 24, 30, 36, 39, 42, 44):
            pc, pf = j["m"][t]
            f = [max(0, min(12, 12 * k + 12 - t)) / 12 for k in range(4)]
            ra, rb = (sum(x * y for x, y in zip(z, f)) for z in (a, b))
            nv = projecao.nova({}, pc, pf, 48 - t, 48, ra, rb)
            rs = projecao.resultado({}, pc, pf, 48 - t, 48, float(j["sp"]), nv)
            yield n % 2, t, pc - pf, float(j["sp"]), pc + pf - (sum(a) + sum(b) - ra - rb), sum(j["fim"]) - sum(nv), j["fim"][0] - j["fim"][1] - rs[0] + rs[1], ra + rb


def linhas_el():
    import linha_pre
    for g, arq in ((0, "el2024.json"), (1, "el2025.json")):
        G = [j for j in json.load(open(Path(sys.argv[2]) / arq)) if j["fim"] == j["of"] and sum(j["m"][40]) > 90]
        T, S, ant, dias = collections.defaultdict(lambda: {"casa": [], "fora": []}), [[0, 1e-9] for _ in range(4)], [], collections.defaultdict(list)

        def perfil(t, adv, l):
            a, o, b = T[t], T[adv], "fora" if l == "casa" else "casa"
            x, y = a[l] if len(a[l]) >= 4 else a["casa"] + a["fora"], o[b] if len(o[b]) >= 4 else o["casa"] + o["fora"]
            if min(len(x), len(y)) < 4:
                return None
            L = [s[0] / s[1] for s in S]
            return [L[i] + .65 * (fmean(q[0][i] for q in x) - L[i] + fmean(q[1][i] for q in y) - L[i]) for i in range(4)]
        for j in G:
            dias[j["d"]].append(j)
        for d in sorted(dias):
            mando, r = linha_pre.calcular(ant) if len(ant) >= linha_pre.MIN_JOGOS else (0, {})
            for j in dias[d]:
                a, b, x, y = perfil(j["c"], j["f"], "casa"), perfil(j["f"], j["c"], "fora"), r.get(j["c"]), r.get(j["f"])
                if not (a and b and x and y):
                    continue
                v = mando + x[0] - y[0]
                for t in (10, 15, 20, 25, 30, 33, 35, 37):
                    pc, pf = j["m"][t]
                    f = [max(0, min(10, 10 * k + 10 - t)) / 10 for k in range(4)]
                    ra, rb = (sum(p * q for p, q in zip(z, f)) for z in (a, b))
                    nv = projecao.nova({}, pc, pf, 40 - t, 40, ra, rb)
                    rs = projecao.resultado({}, pc, pf, 40 - t, 40, v, nv)
                    yield g, t, pc - pf, v, pc + pf - (sum(a) + sum(b) - ra - rb), sum(j["fim"]) - sum(nv) - op.MAIS_EL["total"], j["fim"][0] - j["fim"][1] - rs[0] + rs[1], ra + rb
            for j in dias[d]:
                m = j["m"]
                q = [[m[10 * k + 10][s] - m[10 * k][s] for k in range(4)] for s in (0, 1)]
                T[j["c"]]["casa"].append((q[0], q[1]))
                T[j["f"]]["fora"].append((q[1], q[0]))
                ant.append((j["d"], j["c"], j["f"], q[0], q[1]))
                for k in range(4):
                    S[k][0] += q[0][k] + q[1][k]
                    S[k][1] += 2


def mostra(v):
    return f"{fmean(v):+5.1f} ±{1.96 * pstdev(v) / len(v) ** .5:.1f} ({len(v)})" if len(v) > 15 else "poucos"


for nome, L, fases, el in (("NBA 2025/26", list(linhas_nba()), ((12, 24), (30, 36), (39, 44)), False), ("EUROLEAGUE 24/25 e 25/26", list(linhas_el()), ((10, 20), (25, 30), (33, 37)), True)):
    print(f"\n##### {nome}: viés em pontos, grupo A | grupo B")
    SIT = {"todos": lambda r: True, "parelho (até 5)": lambda r: abs(r[2]) <= 5, "goleada (20+)": lambda r: abs(r[2]) >= 20, "15 a 19": lambda r: 15 <= abs(r[2]) < 20,
           "ritmo alto (8+ acima)": lambda r: r[4] >= 8, "ritmo baixo (8+ abaixo)": lambda r: r[4] <= -8, "favorito perdendo": lambda r: r[2] * r[3] < 0 and abs(r[3]) >= 3}
    for s, f in SIT.items():
        for a, b in fases:
            x = [[r for r in L if r[0] == g and a <= r[1] <= b and f(r)] for g in (0, 1)]
            sg = lambda r: 1 if r[3] > 0 else -1      # handicap: do lado do favorito
            lado = (lambda r: 1 if r[2] > 0 else -1) if "goleada" in s or "15 a" in s else sg
            print(f"   {s:24} {a}-{b}: total " + " | ".join(mostra([r[5] for r in y]) for y in x) + f"   handicap ({'quem vence' if lado is not sg else 'favorito'}) " + " | ".join(mostra([r[6] * lado(r) for r in y]) for y in x))
    print("   correção do total: erro da chance fora do grupo, hoje -> corrigido (quanto do ritmo passa para o resto do jogo)")
    ganho = []
    for t in sorted({r[1] for r in L}):
        g = [[r for r in L if r[0] == k and r[1] == t] for k in (0, 1)]
        mg, linha = op.margem("total", t / (10 if el else 12), el), []
        for tr, te in ((g[0], g[1]), (g[1], g[0])):
            mx, my = fmean(r[4] for r in tr), fmean(r[5] for r in tr)
            w = sum((r[4] - mx) * (r[5] - my) for r in tr) / (sum((r[4] - mx) ** 2 for r in tr) + 1e-9)
            u, c = perda([r[5] for r in te], mg), perda([r[5] - w * r[4] for r in te], mg)
            ganho.append(c - u)
            linha.append(f"peso {w:+.3f}: {u:.4f}->{c:.4f}")
        print(f"      {t}': " + " | ".join(linha))
    print(f"   média da mudança: {fmean(ganho):+.5f} (negativo = melhor), melhorou em {sum(x < 0 for x in ganho)} de {len(ganho)}; linhas a {DESVIOS} pontos")
