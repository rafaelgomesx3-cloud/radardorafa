"""Nossa conta do basquete (projecao + odd_propria, as fórmulas do monitor) contra a odd REAL de cada casa: total, handicap e pontos de um time.
Uma aposta por jogo e mercado, no primeiro minuto com valor. Entrada: o arquivo leve de nba_enxugar.py.
Uso: python backtest/basquete_odd_real.py <temporada.json> <leve.json>...
EuroLeague: python backtest/basquete_odd_real.py el:<pasta com el2025.json e el_relogio.json> <leve.json>...   (janela dos 30 aos 37' escolhida antes de ver os dados)"""
import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

NOME = {"p": "TOTAL", "s": "HANDICAP", "pt": "PONTOS DE UM TIME"}


LADO = {}  # (jogo, minuto, casa): vantagem esperada antes do jogo e vantagem de agora, do mandante
FAIXAS = [(6, 44), (6, 23), (24, 35), (36, 44)]   # EuroLeague: as mesmas frações do jogo (main)
IDADE = 60  # segundos: linha sem mudança há mais tempo que isto é tratada como parada e não entra


def perfis_el(pasta):
    """{id: (perfil da casa, perfil do visitante, vantagem esperada do mandante)} com jogos anteriores da mesma temporada, como em calibrar_margem_el"""
    import linha_pre
    R, G = json.load(open(Path(pasta) / "el_relogio.json")), collections.defaultdict(list)
    ids = {(*j["cod"], *j["fim"]): i for i, j in R.items() if i.startswith("E2025")}
    for j in json.load(open(Path(pasta) / "el2025.json")):
        if j["fim"] == j["of"] and sum(j["m"][40]) > 90:
            G[2025].append((j["d"], j["c"], j["f"], j["m"], ids.get((j["c"], j["f"], *j["fim"]))))
    for i, j in R.items():
        if i.startswith("E2026"):
            m = [[max([x[k] for x in j["p"] if x[1] <= t * 60] or [0]) for k in (2, 3)] for t in range(41)]
            G[2026].append((datetime.fromtimestamp(j["p"][0][0], timezone.utc).strftime("%Y-%m-%d"), *j["cod"], m, i))
    out = {}
    for g in G.values():
        T, S, ant, dias = collections.defaultdict(lambda: {"casa": [], "fora": []}), [[0, 1e-9] for _ in range(4)], [], collections.defaultdict(list)

        def perfil(t, adv, l):
            a, o, b = T[t], T[adv], "fora" if l == "casa" else "casa"
            x, y = a[l] if len(a[l]) >= 4 else a["casa"] + a["fora"], o[b] if len(o[b]) >= 4 else o["casa"] + o["fora"]
            if min(len(x), len(y)) < 4:
                return None
            L = [z[0] / z[1] for z in S]
            return [L[i] + .65 * (fmean(q[0][i] for q in x) - L[i] + fmean(q[1][i] for q in y) - L[i]) for i in range(4)]
        for x in g:
            dias[x[0]].append(x)
        for d in sorted(dias):
            mando, r = linha_pre.calcular(ant) if len(ant) >= linha_pre.MIN_JOGOS else (0, {})
            for _, c, f, m, i in dias[d]:
                a, b, x, y = perfil(c, f, "casa"), perfil(f, c, "fora"), r.get(c), r.get(f)
                if i and a and b and x and y:
                    out[i] = (a, b, mando + x[0] - y[0])
            for _, c, f, m, i in dias[d]:
                q = [[m[10 * k + 10][z] - m[10 * k][z] for k in range(4)] for z in (0, 1)]
                T[c]["casa"].append((q[0], q[1]))
                T[f]["fora"].append((q[1], q[0]))
                ant.append((d, c, f, q[0], q[1]))
                for k in range(4):
                    S[k][0] += q[0][k] + q[1][k]
                    S[k][1] += 2
    return out


def preparar(temporada, leves, idade=IDADE):
    """[(jogo, [(min, casa, mercado, chance da nossa conta no over/mandante, linha, odd a, odd b, a 30 s, b 30 s, resultado)])]"""
    el, out, fora = temporada[3:] if temporada.startswith("el:") else None, [], collections.Counter()
    tot, qm = (40, 10) if el else (48, 12)
    if el:
        E = perfis_el(el)
        fins = {i: j["fim"] for i, j in json.load(open(Path(el) / "el_relogio.json")).items()}
    else:
        P, bruto = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(temporada)}, json.load(open(temporada))
    L = {i: j for x in leves for i, j in json.load(open(x)).items()}
    for i, j in sorted(L.items(), key=lambda x: x[1]["ini"]):
        if el:
            pf, vant, g = E.get(i, (None,))[:2] if i in E else None, E[i][2] if i in E else None, {"fim": fins.get(i)}
        else:
            g = bruto.get(i)
            pf = g and P.get((g["c"], g["f"], tuple(g["m"][48])))
            vant = next((-j["pre"][c + "|s"][0] for c in ("pinnacle", "unibet", "bet365") if c + "|s" in j["pre"]), None)
        if not pf or vant is None:
            fora["sem perfil" if not pf else "sem linha pré"] += 1
            continue
        fc, ff = g["fim"]
        if list(j["fim"]) != [fc, ff]:
            fora["placar final diferente"] += 1
            continue
        reg = []
        for t, (pc, pv, l) in j["t"].items():
            t = int(t)
            if t >= tot:
                continue
            f = [max(0, min(qm, qm * k + qm - t)) / qm for k in range(4)]
            nv = projecao.nova({}, pc, pv, tot - t, tot, *(sum(x * y for x, y in zip(z, f)) for z in pf))
            rs = projecao.resultado({}, pc, pv, tot - t, tot, vant, nv)
            for k, v in l.items():
                *v, velha = v
                casa, m = k.split("|")
                fora[f"{casa}: linhas lidas"] += 1
                if velha > idade:
                    fora[f"{casa}: paradas há mais de {idade} s"] += 1
                    continue
                tipo, centro, final = {"p": ("total", sum(nv), fc + ff), "s": ("hcp", rs[0] - rs[1], fc - ff), "pc": ("time", nv[0], fc), "pf": ("time", nv[1], ff)}[m]
                r = final + v[0] if m == "s" else final - v[0]
                reg.append((t, casa, m, op.chance_basquete(tipo, centro, v[0], t / qm, bool(el)), *v, r))
                LADO[i, t, casa] = (vant, pc - pv) if m == "s" else LADO.get((i, t, casa))
        out.append((i, sorted(reg)))
    return out, fora


def apostar(J, casa, merc, conta, vmin, vmax=.15, depois=False, faixa=None):
    faixa = faixa or FAIXAS[0]
    ap, usados = [], set()
    for i, reg in J:
        for t, c, m, n, lin, a, b, a30, b30, r in reg:
            if c != casa or (m if m in "ps" else "pt") != merc or (i, m) in usados or not faixa[0] <= t <= faixa[1]:
                continue
            p = conta(n, a, b)
            for q, o, o30, sinal in ((p, a, a30, 1), (1 - p, b, b30, -1)):
                if 1.5 <= o <= 3.5 and vmin <= q * o - 1 <= vmax:
                    usados.add((i, m))
                    if depois:
                        if not o30 or q * o30 - 1 < 0:
                            break
                        o = o30
                    ap.append((o, 0 if r == 0 else o - 1 if r * sinal > 0 else -1, q, sinal, lin * sinal, *(x * sinal for x in LADO.get((i, t, c)) or (0, 0))))
                    break
    return ap


def linha(rot, ap):
    if len(ap) < 5:
        return print(f"   {rot}: {len(ap)} apostas")
    g = [x[1] for x in ap]
    print(f"   {rot}: {len(ap):4} | {sum(x > 0 for x in g)}V {sum(x < 0 for x in g)}D | odd {fmean(x[0] for x in ap):.2f} | {sum(g):+.1f} un | ROI {fmean(g):+.1%} (margem ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) | dizia {fmean(x[2] for x in ap):.0%}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1].startswith("el:"):
        FAIXAS[:] = [(5, 37), (5, 19), (20, 29), (30, 37)]
    J, fora = preparar(sys.argv[1], sys.argv[2:])
    print(len(J), "jogos;", dict(fora))
    print("O que a nossa conta diz -> o que saiu (linha principal da casa), e o erro da chance (menor = melhor): nossa / casa / mistura")
    import math
    for m in ("p", "s", "pt"):
        for casa in ("unibet", "pinnacle", "bet365"):
            F, E = collections.defaultdict(list), []
            for _, reg in J:
                for t, c, k, n, _, a, b, _, _, r in reg:
                    if c == casa and (k if k in "ps" else "pt") == m and r and t % 3 == 0:
                        F[min(4, max(0, int((n - .25) * 10)))].append((n, r > 0))
                        E.append([-math.log(p if r > 0 else 1 - p) for p in (n, (1 / a) / (1 / a + 1 / b), op.mista(n, a, b))])
            if E:
                print(f"   {NOME[m]} {casa}: " + " | ".join(f"{fmean(x[0] for x in v):.0%}->{fmean(x[1] for x in v):.0%} ({len(v)})" for _, v in sorted(F.items())) + " || erro " + " / ".join(f"{fmean(x[z] for x in E):.4f}" for z in range(3)))
    so = lambda n, a, b: n
    for m in ("p", "s", "pt"):
        for casa in ("unibet", "pinnacle", "bet365"):
            if not any(c == casa and (k if k in "ps" else "pt") == m for _, reg in J for _, c, k, *_ in reg):
                continue
            print(f"\n=== {NOME[m]} na {casa}")
            linha("mistura (regra do radar) 3%+         ", apostar(J, casa, m, op.mista, .03))
            linha("mistura 3%+, odd de 30 s depois      ", apostar(J, casa, m, op.mista, .03, depois=True))
            linha("mistura 6%+                          ", apostar(J, casa, m, op.mista, .06))
            linha("só a nossa conta 5%+                 ", apostar(J, casa, m, so, .05))
            linha("só a nossa conta 10%+ (sem teto)     ", apostar(J, casa, m, so, .10, 9))
            for a, b in FAIXAS[1:]:
                linha(f"mistura 3%+, só dos {a:2} aos {b}'         ", apostar(J, casa, m, op.mista, .03, faixa=(a, b)))
                linha(f"só a nossa 10%+, só dos {a:2} aos {b}'     ", apostar(J, casa, m, so, .10, 9, faixa=(a, b)))

    print("\n##### OVER x UNDER (as mesmas apostas, separadas pelo lado)")
    for m in ("p", "pt"):
        for casa in ("unibet", "pinnacle"):
            for nome, conta, v, teto in (("mistura 3%+", op.mista, .03, .15), ("só a nossa 10%+", so, .10, 9)):
                for a, b in FAIXAS:
                    ap = apostar(J, casa, m, conta, v, teto, faixa=(a, b))
                    for lado, z in (("Over ", 1), ("Under", -1)):
                        linha(f"{NOME[m]} {casa} {nome} {a}-{b}' {lado}", [x for x in ap if x[3] == z])

    print("\n##### HANDICAP por tipo de lado (mistura 3%+)")
    for casa in ("unibet", "pinnacle"):
        for a, b in FAIXAS:
            ap = apostar(J, casa, "s", op.mista, .03, faixa=(a, b))
            for nome, f in (("dá pontos (-)", lambda x: x[4] < 0), ("recebe pontos (+)", lambda x: x[4] > 0), ("favorito do pré", lambda x: x[5] > 0), ("zebra do pré", lambda x: x[5] < 0),
                            ("time ganhando", lambda x: x[6] > 0), ("time perdendo", lambda x: x[6] < 0), ("favorito perdendo", lambda x: x[5] > 0 > x[6])):
                linha(f"{casa} {a}-{b}' {nome:18}", [x for x in ap if f(x)])


if __name__ == "__main__":
    main()
