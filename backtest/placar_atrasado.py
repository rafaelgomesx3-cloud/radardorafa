"""Placar atrasado + odd nova = valor falso? Simula o monitor (uma volta a cada 16 s, odd do segundo, placar com atraso D) nos jogos com hora de cada cesta e de cada
mudança de odd, e mede a correção: se a linha da casa andou X+ pontos A FAVOR da aposta sem o placar visto mudar, espera a volta seguinte.
Origem: alerta Estrela Vermelha +1.5 de 30/12/2026. Uso: python backtest/placar_atrasado.py el|nba <parte.json.gz> <saida.json> [n/de]   e depois   python backtest/placar_atrasado.py resumo <saida.json>..."""
import bisect
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
DADOS = Path("C:/Users/USER/projetos/apostas-value/backtest/dados")
VOLTA, ATRASOS, SALTOS = 16, (0, 10, 20, 30), (None, 1, 1.5, 2, 2.5, 3)
OUTRAS = ("2 voltas", "parada 15", "parada 25", "parada 40")     # valor em duas voltas seguidas; ou a odd sem mudar há N s (o placar já teve tempo de chegar)
CASAS = ("bet365", "unibet", "pinnacle")


def em(s, t):
    i = bisect.bisect_right(s, t, key=lambda x: x[0]) - 1
    return (s[i][1] or 0, s[i][0]) if i >= 0 else (0, -1e9)


def minimo(el, m, t):
    if el:
        return (.03 if t < 34 else .05) if m == "s" and 30 <= t <= 37 else None
    if not 24 <= t <= 44:
        return None
    return .04 if m == "s" else .08 if t < 36 else .05


def contexto(liga):
    import basquete_odd_real as b
    if liga == "el":
        return b.perfis_el(DADOS), json.load(open(DADOS / "el_relogio.json"))
    b.preparar  # mesmas entradas do estudo oficial
    import calibrar_margem as cm
    bruto = json.load(open(DADOS / "nba_2025-26.json"))
    P = {(j["c"], j["f"], tuple(j["m"][48])): (x, y) for j, x, y in cm.carregar(str(DADOS / "nba_2025-26.json"))}
    pf = {i: P.get((g["c"], g["f"], tuple(g["m"][48]))) for i, g in bruto.items()}
    return {i: (*v, None) for i, v in pf.items() if v}, json.load(open(DADOS / "nba_relogio_2026.json"))


def jogo(el, pf, vant, p, ini, odds):
    import odd_propria as op
    import projecao
    tot, qm = (40, 10) if el else (48, 12)
    walls, fim = [x[0] - ini for x in p], p[-1][2:]
    de, ate = ((30, 37) if el else (24, 44))
    a = next((x[0] - ini for x in p if x[1] >= de * 60), None)
    z = next((x[0] - ini for x in p if x[1] >= ate * 60), None)
    if a is None or z is None or not 0 < z - a < 3 * 3600:
        return None
    G = {}
    for casa in CASAS:
        for q, s in (odds.get(casa) or {}).items():
            m, linha, lado = q.split("|")
            if m in ("s", "p"):
                G.setdefault((casa, m), {}).setdefault(float(linha), {})[lado] = s

    def principal(c, m, T):
        best, mudou = None, -1e9
        for l, d in G[c, m].items():
            A, B = d.get("over") or d.get("home"), d.get("under") or d.get("away")
            if A and B:
                (x, hx), (y, hy) = em(A, T), em(B, T)
                mudou = max(mudou, hx, hy)
                if x and y and (best is None or abs(x - y) < best[0]):
                    best = (abs(x - y), l, x, y)
        return best and (*best[1:], T - mudou)

    def visto(T):
        i = bisect.bisect_right(walls, T) - 1
        return (p[i][1] / 60, p[i][2], p[i][3]) if i >= 0 else None

    def chance(m, l, x, y, v):
        t, pc, pv = v
        f = [max(0, min(qm, qm * k + qm - t)) / qm for k in range(4)]
        nv = projecao.nova({}, pc, pv, tot - t, tot, *(sum(u * w for u, w in zip(r, f)) for r in pf))
        rs = projecao.resultado({}, pc, pv, tot - t, tot, vant, nv)
        n = op.chance_basquete(*(("hcp", rs[0] - rs[1]) if m == "s" else ("total", sum(nv))), l, t / qm, el)
        return op.mista(n, x, y)
    Ts = [a + VOLTA * k for k in range(int((z - a) / VOLTA) + 4)]
    out = []
    for casa, m in G:
        L = [principal(casa, m, T) for T in Ts]
        if not any(L):
            continue
        futuro = {}
        for D in ATRASOS:
            V, ap = [visto(T - D) for T in Ts], {x: None for x in (*SALTOS, *OUTRAS)}
            ant = None
            for k, T in enumerate(Ts):
                v, o = V[k], L[k]
                if not v or not o or o[3] > 60 or el and abs(v[1] - v[2]) >= 20:
                    continue
                vm = minimo(el, m, v[0])
                if vm is None or all(ap.values()):
                    continue
                q = chance(m, *o[:3], v)
                for r, od, sinal in ((q, o[1], 1), (1 - q, o[2], -1)):
                    ev = r * od - 1
                    if not (1.5 <= od <= 3.5 and vm <= ev <= .15):
                        continue
                    salto = 0            # quanto a linha andou a favor da aposta desde as até 3 voltas anteriores com o mesmo placar visto
                    for h in range(1, 4):
                        if k < h or not V[k - h] or V[k - h][1:] != v[1:]:
                            break
                        if L[k - h]:
                            dl = o[0] - L[k - h][0]
                            salto = max(salto, dl * sinal if m == "s" else -dl * sinal)
                    if k not in futuro:
                        real = visto(T)
                        futuro[k] = (chance(m, *o[:3], real), principal(casa, m, T + 30))
                    qr, dep = futuro[k]
                    res = fim[0] - fim[1] + o[0] if m == "s" else fim[0] + fim[1] - o[0]
                    g = 0 if res == 0 else od - 1 if res * sinal > 0 else -1
                    o30 = dep and dep[0] == o[0] and dep[1 if sinal > 0 else 2] or 0
                    x = [round(T), round(v[0], 2), sinal, o[0], od, round(ev, 4), round((qr if sinal > 0 else 1 - qr) * od - 1, 4), salto, g, o30, round(z)]
                    for lim in SALTOS:
                        if ap[lim] is None and (lim is None or salto < lim):
                            ap[lim] = x
                    for lim in OUTRAS:
                        if ap[lim] is None and (ant == (k - 1, sinal) if lim == "2 voltas" else o[3] >= int(lim.split()[1])):
                            ap[lim] = x
                    ant = (k, sinal)
                    break
            out.append([casa, m, D, {str(k): x for k, x in ap.items() if x}])
    return out


def main():
    liga, parte, saida = sys.argv[1:4]
    n, de = map(int, (sys.argv[4] if len(sys.argv) > 4 else "0/1").split("/"))
    import nba_enxugar
    pf, R = contexto(liga)
    leve = {}
    for f in (DADOS / "historico" / liga).glob("leve*.json"):
        leve.update({i: j["pre"] for i, j in json.load(open(f)).items()})
    out, fora = {}, 0
    for i, j in nba_enxugar.jogos(parte, n, de):
        x, r = pf.get(i), R.get(i)
        vant = x and (x[2] if liga == "el" else next((-leve[i][c + "|s"][0] for c in ("pinnacle", "unibet", "bet365") if c + "|s" in leve.get(i, {})), None))
        y = r and vant is not None and jogo(liga == "el", x[:2], vant, r["p"], datetime.fromisoformat(j["ini"].replace("Z", "+00:00")).timestamp(), j["odds"])
        if y:
            out[i] = y
        else:
            fora += 1
    json.dump(out, open(saida, "w"), separators=(",", ":"))
    print(liga, len(out), "jogos,", fora, "fora")


if __name__ == "__main__" and sys.argv[1] != "resumo":
    main()


def resumo(arqs):
    import collections
    from statistics import fmean, pstdev
    sys.stdout.reconfigure(encoding="utf-8")
    for liga in ("el", "nba"):
        J = {i: v for a in arqs if Path(a).name.startswith(liga) for i, v in json.load(open(a)).items()}
        ligs = [("s", "HANDICAP")] + ([("p", "TOTAL")] if liga == "nba" else [])
        for m, nome in ligs:
            for casa in CASAS:
                A = {(i, D): ap for i, v in J.items() for c, k, D, ap in v if c == casa and k == m}
                n = len({i for i, _ in A})
                if n < 20:
                    continue
                print(f"\n=== {liga.upper()} {nome} {casa} | {n} jogos")
                for D in ATRASOS:
                    base = {i: ap["None"] for (i, d), ap in A.items() if d == D and "None" in ap}
                    if len(base) < 5:
                        continue
                    f = [x for x in base.values() if x[6] < 0]
                    print(f" atraso {D:2} s | sem correção: {len(base):3} alertas | {sum(x[8] for x in base.values()):+6.1f} un | valor dito {fmean(x[5] for x in base.values()):+.1%} com o placar certo {fmean(x[6] for x in base.values()):+.1%} | falsos (valor < 0) {len(f)}, renderam {sum(x[8] for x in f):+.1f}")
                    for lim in (*SALTOS[1:], *OUTRAS):
                        novo = {i: ap[str(lim)] for (i, d), ap in A.items() if d == D and str(lim) in ap}
                        mex = {i for i in base if novo.get(i) != base[i]}
                        dif = [(novo[i][8] if i in novo else 0) - base[i][8] for i in base]
                        if mex:
                            print(f"    segura se andou {lim:>9} | {len(novo):3} alertas ({len(base) - len(novo)} a menos) | {sum(x[8] for x in novo.values()):+6.1f} un | mudança {sum(dif):+5.1f} ±{1.96 * pstdev(dif) * len(dif) ** .5:.1f} | segurou {len(mex)}: valiam {fmean(base[i][6] for i in mex):+.1%}, renderam {sum(base[i][8] for i in mex):+.1f}; depois {sum(novo[i][8] for i in mex if i in novo):+.1f}")


if __name__ == "__main__" and sys.argv[1] == "resumo":
    resumo(sys.argv[2:])
