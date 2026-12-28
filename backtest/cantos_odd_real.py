"""Canto limite (1º e 2º tempo) e over de escanteios com o favorito perdendo, na odd REAL que cada casa mostrava com o jogo rolando (histórico do OddsPapi).
O 1º tempo conta do apito; o 2º é alinhado pelas linhas de gol e escanteio que fecham quando o lance acontece. Preço: o do minuto cheio e o de 30 s depois.
Uso: python backtest/cantos_odd_real.py <cantos_minuto.json> <radar-stats/dados/futebol/jogos> <parte1.json.gz> [parte2.json.gz]"""
import bisect
import collections
import gzip
import json
import math
import random
import sys
from pathlib import Path
from statistics import fmean, median

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import canto_limite as cl  # noqa: E402
from cantos_asiaticos import ajustar, justa, media, nb  # noqa: E402

CASAS = ("unibet", "bet365", "pinnacle")


def preco(s, t):
    """Odd em vigor aos t segundos (0 = fechada)"""
    i = bisect.bisect_right(s, t, key=lambda x: x[0]) - 1
    return s[i][1] or 0 if i >= 0 else 0


def carregar(arqs, minutos, base):
    V = json.load(open(minutos, encoding="utf-8"))
    B = {str(x["id"]): x for f in Path(base).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
    out, fora = [], collections.Counter()
    for a in arqs:
        for i, j in json.load(gzip.open(a, "rt")).items():
            b, ev = B.get(i), V[i]["ev"]
            if not b or any(len(b[q]["min_gols"]) != b[q]["gols"] for q in "cf") or max(e[1] for e in ev) < 85 or any(e[1] > 90 and not e[2] for e in ev):
                fora["dados do jogo"] += 1
                continue
            C = sorted((e[1], e[2]) for e in ev if e[0] == "C")
            gols = sorted(b["c"]["min_gols"] + b["f"]["min_gols"])
            # 2º tempo: hora em que a linha do k-ésimo lance fechou de vez menos o minuto dele
            d = []
            for pre, L in (("c", C), ("g", [(m, 0) for m in gols])):
                for k, (m, ac) in enumerate(L):
                    if 46 < m < 80 and not ac:        # só lances antes da janela: usar os do fim escolheria jogos com mais escanteios
                        for casa in CASAS:
                            s = j["odds"].get(casa, {}).get(f"{pre}|{k + .5}|over")
                            ab = [n for n, x in enumerate(s or []) if x[1]]
                            if ab and ab[-1] + 1 < len(s):
                                d.append(s[ab[-1] + 1][0] / 60 - m + .5)
            cand = [(sum(abs(x - o / 10) < .8 for x in d), o / 10) for o in range(140, 290)]
            n = max(cand)[0] if d else 0
            if n < 2:
                fora["2º tempo pela mediana"] += 1
                desloc = None
            else:
                desloc = median(x for x in d if abs(x - median(o for q, o in cand if q == n)) < .8)
            x = {k: preco(j["odds"].get("pinnacle", {}).get(f"x|0.0|{k}") or [[0, 0]], 0) or preco(j["odds"].get("bet365", {}).get(f"x|0.0|{k}") or [[0, 0]], 0) for k in ("home", "draw", "away")}
            out.append({"id": i, "lg": V[i]["lg"].split("/")[1], "C": C, "gc": b["c"]["min_gols"], "gf": b["f"]["min_gols"], "odds": j["odds"], "des": desloc, "x": x,
                        "pr": [(e[1], e[3]) for e in ev if e[0] in "SC"]})
    meio = median(g["des"] for g in out if g["des"])
    for g in out:
        g["exato"], g["des"] = g["des"] is not None, g["des"] or meio
    return out, fora


def placar(g, t):
    return sum(m <= t for m in g["gc"]), sum(m <= t for m in g["gf"])


def real(g, tempo, t):
    return t * 60 if tempo == "1T" else None if g["des"] is None else (t + g["des"]) * 60


FRESCA = None   # --fresca N: só vale odd com alguma mudança no mercado nos últimos N segundos (descarta linha parada no histórico)
IDADES = collections.defaultdict(list)


def situacao(g, casa, tempo, t):
    """(odd do over canto limite agora, odd 30 s depois, chance do mercado sem margem, saiu?) ou None"""
    T = real(g, tempo, t)
    if T is None or abs(placar(g, t)[0] - placar(g, t)[1]) > 2:
        return None
    n = sum(m <= t for m, _ in g["C"])
    o, k = g["odds"].get(casa, {}), "c1" if tempo == "1T" else "c"
    s = o.get(f"{k}|{n + .5}|over")
    if not s or not preco(s, T) or preco(o.get(f"{k}|{n - .5}|over") or [[0, 0]], T):
        return None      # linha fechada, ou a casa ainda não viu o último escanteio
    u = preco(o.get(f"{k}|{n + .5}|under") or [[0, 0]], T)
    a = preco(s, T)
    muda = max((z[i][0] for q, z in o.items() if q.startswith(f"{k}|{n + .5}|") for i in [bisect.bisect_right(z, T, key=lambda x: x[0]) - 1] if i >= 0), default=-1e9)
    IDADES[casa, tempo].append(T - muda)
    if FRESCA and T - muda > FRESCA:
        return None
    fim = 45 if tempo == "1T" else 90
    return a, preco(s, T + 30), (1 / a) / (1 / a + 1 / u) if u else None, any(t < m <= fim for m, _ in g["C"])


PARADAS = {}
cl._liga_espn = lambda x: x      # aqui a liga já vem com o nome da ESPN


def regra(g, tempo, t):
    """(chance, acréscimo previsto) pela conta do próprio monitor, só com a narração até o minuto t; None com expulsão ou sem narração"""
    lances = [{"text": x[3], "time": {"displayValue": x[0], "value": x[1]}} for x in PARADAS.get(g["id"], [])
              if x[0] and x[0].count("+") == 0 and int(x[0].split("'")[0]) <= t or x[0].startswith("45'+") and tempo == "FT"]
    if not lances:
        return None
    cl.NARRACAO.clear()
    cl.narracao(g["id"], lances)
    n = cl.NARRACAO[g["id"]]
    if any(l[0] == "verm" for l in n["lances"]):
        return None
    n["lida"], n["placa"] = True, {}
    pr = collections.Counter(l for m, l in g["pr"] if t - 10 < m <= t)
    v = {"id": g["id"], "liga": g["lg"], "min": t - 1, "placar": placar(g, t), "fav": ("c", .975 / g["x"]["home"]) if g["x"]["home"] and g["x"]["home"] <= (g["x"]["away"] or 99) else None}
    p, _ = cl.chance(v, tempo, {"chutes_c": pr["c"], "chutes_f": pr["f"], "cantos_c": 0, "cantos_f": 0})
    return p, cl.acrescimo(v, tempo)[0]


def conta(v):
    """v = [(odd, ganhou)]"""
    if not v:
        return "nenhuma"
    r = [o - 1 if w else -1 for o, w in v]
    e = 1.96 * (sum((x - fmean(r)) ** 2 for x in r) / max(len(r) - 1, 1) / len(r)) ** .5
    return f"{len(v):4} apostas | {sum(w for _, w in v)}V {sum(not w for _, w in v)}D ({fmean(w for _, w in v):.0%}) | odd média {fmean(o for o, _ in v):.2f} | {sum(r):+.1f} un | ROI {fmean(r):+.0%} (margem ±{e:.0%})"


def asiatico(g, casa, W, faixa, evmin, trinta=False, evmax=.25):
    """Primeira aposta do jogo com o favorito (até 2.00) perdendo por 1 ou 2, dos 55 aos 75': a linha de maior valor. Devolve (odd, lucro)"""
    h, a = g["x"]["home"], g["x"]["away"]
    if not h or not a or min(h, a) > 2:
        return None
    fav = 1 if h <= a else -1
    for t in range(55, 76):
        gc, gf = placar(g, t)
        if (gc - gf) * fav not in (-1, -2) or real(g, "FT", t) is None:
            continue
        T, n, o, op = real(g, "FT", t), sum(m <= t for m, _ in g["C"]), g["odds"].get(casa, {}), []
        if preco(o.get(f"c|{n - .5}|over") or [[0, 0]], T):
            continue
        p = nb(media(W, t) * 1.08, W[2])
        for k, s in o.items():
            q, l, lado = k.split("|")
            odd = preco(s, T) if q == "c" and lado == "over" and float(l) > n else 0
            if odd and faixa[0] <= odd <= faixa[1]:
                _, ganha, volta = justa(p, float(l) - n)
                ev = ganha * odd + volta - 1
                if evmin <= ev <= evmax:
                    op.append((ev, float(l), preco(s, T + 30) if trinta else odd))
        if op:
            _, l, odd = max(op)
            tot = len(g["C"])
            return (odd, odd - 1 if tot > l else 0 if tot == l else -1) if odd else None
    return None


def main():
    global FRESCA
    sys.stdout.reconfigure(encoding="utf-8")
    if "--fresca" in sys.argv:
        k = sys.argv.index("--fresca")
        FRESCA = float(sys.argv[k + 1])
        del sys.argv[k:k + 2]
    G, fora = carregar(sys.argv[3:], *sys.argv[1:3])
    for n in (0, 1):
        PARADAS.update(json.load(open(Path(sys.argv[1]).parent / f"paradas_{n}.json", encoding="utf-8")))
    print(len(G), "jogos;", dict(fora), "| intervalo até o 2º tempo (min além do relógio): mediana", median(g["des"] for g in G if g["des"]))
    for tempo, ms in (("1T", range(39, 44)), ("FT", range(84, 89))):
        print(f"\n=== CANTO LIMITE {tempo}")
        print("todos os jogos, com ou sem linha: " + " | ".join(f"{t}' saiu {fmean(any(t < m <= (45 if tempo == '1T' else 90) for m, _ in g['C']) for g in G):.0%}, tabela {cl.BASE[tempo][t]:.0%}" for t in ms))
        for casa in CASAS:
            X = [(t, s) for g in G for t in ms for s in [situacao(g, casa, tempo, t)] if s]
            if not X:
                print(casa, "sem linha aberta nesses minutos")
                continue
            alvo = sum(real(g, tempo, t) is not None for g in G for t in ms)
            print(f"{casa}: linha aberta em {len(X) / alvo:.0%} dos minutos | " + " | ".join(
                f"{t}' odd média {fmean(s[0] for q, s in X if q == t):.2f}, saiu {fmean(s[3] for q, s in X if q == t):.0%}, tabela {cl.BASE[tempo][t]:.0%}, casa {fmean([s[2] for q, s in X if q == t and s[2]] or [0]):.0%}" for t in ms if any(q == t for q, _ in X)))
            print("   apostar em todas, 1 por jogo e tempo:", conta([(s[0], s[3]) for g in G for s in [next((s for t in ms for s in [situacao(g, casa, tempo, t)] if s), None)] if s]))
            for nome, minimo, ev in (("sem exigir acréscimo, valor 5%+", 0, .05), ("REGRA DO RADAR, valor 5%+", cl.ACR_BOM[tempo], .05), ("REGRA DO RADAR, valor 5 a 10%", cl.ACR_BOM[tempo], -.10), ("REGRA DO RADAR, valor 10%+", cl.ACR_BOM[tempo], .10)):
                r = []
                for g in G:
                    for t in ms:
                        s = situacao(g, casa, tempo, t)
                        q = s and 1.57 <= s[0] <= 3.5 and regra(g, tempo, t)
                        if q and q[1] >= minimo and (.05 if ev < 0 else ev) <= q[0] * s[0] - 1 <= (.0999 if ev < 0 else .25):
                            r.append((*s, q[0]))
                            break
                print(f"   {nome}: {conta([(s[0], s[3]) for s in r])}" + (f" | a conta dizia {fmean(s[4] for s in r):.0%}, a casa {fmean([s[2] for s in r if s[2]] or [0]):.0%}" if r else ""))
                if minimo and ev == .05:
                    print("      com a odd de 30 s depois:", conta([(s[1], s[3]) for s in r if s[1]]), f"| fechou em 30 s: {sum(not s[1] for s in r)}")
        for casa in CASAS:
            v = sorted(IDADES[casa, tempo])
            if v:
                print(f"{casa}: segundos desde a última mudança da linha: mediana {v[len(v) // 2]:.0f}; até 60 s em {fmean(x <= 60 for x in v):.0%}, até 180 s em {fmean(x <= 180 for x in v):.0%}")
        X = [(regra(g, tempo, ms[2]), any(ms[2] < m <= (45 if tempo == "1T" else 90) for m, _ in g["C"])) for g in G]
        for n, f in (("acréscimo previsto longo", lambda a: a >= cl.ACR_BOM[tempo]), ("curto", lambda a: a < cl.ACR_BOM[tempo])):
            v = [(q[0], y) for q, y in X if q and f(q[1])]
            if v:
                print(f"aos {ms[2]}', {n}: {len(v)} jogos, a conta disse {fmean(a for a, _ in v):.0%}, saiu {fmean(y for _, y in v):.0%}")
    print("\n=== OVER DE ESCANTEIOS, favorito até 2.00 perdendo por 1 ou 2, 55 a 75', soma dos dois times")
    R = [(i, t, 0, 0, sum(m > t for m, _ in g["C"])) for i, g in enumerate(G) for t in range(45, 88, 3)]
    ordem = list(range(len(G)))
    random.Random(1).shuffle(ordem)
    met = {j: n % 2 for n, j in enumerate(ordem)}
    W = [ajustar([r for r in R if met[r[0]] != n]) for n in (0, 1)]     # a conta de um jogo nunca o viu
    for casa in CASAS:
        for ev in (.05, .10):
            for trinta in (False, True):
                r = [x for i, g in enumerate(G) for x in [asiatico(g, casa, W[met[i]], (1.5, 3.5), ev, trinta)] if x]
                if r:
                    l = [x[1] for x in r]
                    e = 1.96 * (sum((x - fmean(l)) ** 2 for x in l) / max(len(l) - 1, 1) / len(l)) ** .5
                    print(f"  {casa:9} valor {ev:.0%}+{' (odd 30 s depois)' if trinta else '':19}: {len(r):3} apostas | {sum(x > 0 for x in l)}V {sum(x < 0 for x in l)}D {sum(x == 0 for x in l)} devolvidas | odd média {fmean(x[0] for x in r):.2f} | {sum(l):+.1f} un | ROI {fmean(l):+.0%} (margem ±{e:.0%})")


if __name__ == "__main__":
    main()
