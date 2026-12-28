"""Nossa conta do basquete (projecao + odd_propria, as fórmulas do monitor) contra a odd REAL de cada casa: total, handicap e pontos de um time.
Uma aposta por jogo e mercado, no primeiro minuto com valor. Entrada: o arquivo leve de nba_enxugar.py.
Uso: python backtest/basquete_odd_real.py <temporada.json> <leve.json>..."""
import collections
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import calibrar_margem as cm  # noqa: E402
import odd_propria as op  # noqa: E402
import projecao  # noqa: E402

NOME = {"p": "TOTAL", "s": "HANDICAP", "pt": "PONTOS DE UM TIME"}


IDADE = 60  # segundos: linha sem mudança há mais tempo que isto é tratada como parada e não entra


def preparar(temporada, leves, idade=IDADE):
    """[(jogo, [(min, casa, mercado, chance da nossa conta no over/mandante, linha, odd a, odd b, a 30 s, b 30 s, resultado)])]"""
    P = {(j["c"], j["f"], tuple(j["m"][48])): (a, b) for j, a, b in cm.carregar(temporada)}
    bruto, out, fora = json.load(open(temporada)), [], collections.Counter()
    L = {i: j for x in leves for i, j in json.load(open(x)).items()}
    for i, j in sorted(L.items(), key=lambda x: x[1]["ini"]):
        g = bruto.get(i)
        pf = g and P.get((g["c"], g["f"], tuple(g["m"][48])))
        s = next((j["pre"][c + "|s"][0] for c in ("pinnacle", "unibet", "bet365") if c + "|s" in j["pre"]), None)
        if not pf or s is None:
            fora["sem perfil" if not pf else "sem linha pré"] += 1
            continue
        fc, ff = g["fim"]
        if list(j["fim"]) != [fc, ff]:
            fora["placar final diferente"] += 1
            continue
        reg = []
        for t, (pc, pv, l) in j["t"].items():
            t = int(t)
            f = [max(0, min(12, 12 * k + 12 - t)) / 12 for k in range(4)]
            nv = projecao.nova({}, pc, pv, 48 - t, 48, *(sum(x * y for x, y in zip(z, f)) for z in pf))
            rs = projecao.resultado({}, pc, pv, 48 - t, 48, -s, nv)
            for k, v in l.items():
                *v, velha = v
                casa, m = k.split("|")
                fora[f"{casa}: linhas lidas"] += 1
                if velha > idade:
                    fora[f"{casa}: paradas há mais de {idade} s"] += 1
                    continue
                tipo, centro, final = {"p": ("total", sum(nv), fc + ff), "s": ("hcp", rs[0] - rs[1], fc - ff), "pc": ("time", nv[0], fc), "pf": ("time", nv[1], ff)}[m]
                r = final + v[0] if m == "s" else final - v[0]
                reg.append((t, casa, m, op.chance_basquete(tipo, centro, v[0], t / 12), *v, r))
        out.append((i, sorted(reg)))
    return out, fora


def apostar(J, casa, merc, conta, vmin, vmax=.15, depois=False, faixa=(6, 44)):
    ap, usados = [], set()
    for i, reg in J:
        for t, c, m, n, _, a, b, a30, b30, r in reg:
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
                    ap.append((o, 0 if r == 0 else o - 1 if r * sinal > 0 else -1, q))
                    break
    return ap


def linha(rot, ap):
    if len(ap) < 5:
        return print(f"   {rot}: {len(ap)} apostas")
    g = [x[1] for x in ap]
    print(f"   {rot}: {len(ap):4} | {sum(x > 0 for x in g)}V {sum(x < 0 for x in g)}D | odd {fmean(x[0] for x in ap):.2f} | {sum(g):+.1f} un | ROI {fmean(g):+.1%} (margem ±{1.96 * pstdev(g) / len(g) ** .5:.0%}) | dizia {fmean(x[2] for x in ap):.0%}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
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
            for a, b in ((6, 23), (24, 35), (36, 44)):
                linha(f"mistura 3%+, só dos {a:2} aos {b}'         ", apostar(J, casa, m, op.mista, .03, faixa=(a, b)))


if __name__ == "__main__":
    main()
