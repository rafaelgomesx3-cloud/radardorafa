"""Gols do futebol ao vivo na odd REAL (pedido do usuário, 28/12/2026): as contas do monitor (chance_mais, chance_1t, mista) contra Unibet, bet365 e Pinnacle.
Só minuto em que a casa já viu todos os gols (a linha de baixo fechou). Pressão = chutes dos dois times nos últimos 10 min.
1º: python backtest/gols_odd_real.py tabela <pasta dados> <jogos> <1|2>  (partes em paralelo)   2º: ... medir <pasta dados>"""
import collections
import json
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import cantos_odd_real as co  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel, lances  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[2])
CASAS = ("unibet", "bet365", "pinnacle")


def tabela(jogos, n):
    V = json.load(open(D / "cantos_minuto.json", encoding="utf-8"))
    P = {i: lances(x)[0] for k in (0, 1) for i, x in json.load(open(D / f"paradas_{k}.json", encoding="utf-8")).items()}
    G, _ = co.carregar([str(D / "historico" / f"parte{n}.json.gz")], str(D / "cantos_minuto.json"), jogos)
    out, vazio = [], [[0, 0]]
    for g in G:
        o25 = None
        for c in ("pinnacle", "bet365", "unibet"):
            h = g["odds"].get(c, {})
            a, b = (co.preco(h.get(f"g|2.5|{k}") or vazio, 0) for k in ("over", "under"))
            if a > 1 and b > 1:
                o25 = (1 / a) / (1 / a + 1 / b)
                break
        if not o25:
            continue
        S, gols = [e[1] for e in V[g["id"]]["ev"] if e[0] == "S"], g["gc"] + g["gf"]
        x = g["x"]
        fav = None if not x["home"] or not x["away"] or min(x["home"], x["away"]) > 2 else 1 if x["home"] < x["away"] else -1
        for T in range(12, 81):
            t = co.real(g, "1T" if T <= 45 else "FT", T)
            a, b = co.placar(g, T)
            if t is None or 44 <= T <= 47 or any(l[0] == "verm" and l[1] <= T for l in P.get(g["id"], [])):
                continue
            od = {}
            for c in CASAS:
                h = g["odds"].get(c, {})
                for q in ("g", "g1"):
                    if q == "g1" and T > 40 or a + b and co.preco(h.get(f"{q}|{a + b - .5}|over") or vazio, t):
                        continue
                    for k in (0, 1):
                        L = a + b + k + .5
                        v = [co.preco(h.get(f"{q}|{L}|{z}") or vazio, t + s) for s in (0, 30) for z in ("over", "under")]
                        if v[0] > 1 and v[1] > 1 and 1 < 1 / v[0] + 1 / v[1] < 1.2:
                            od[f"{c}|{q}|{k}"] = v
            if od:
                out.append([g["id"], T, a, b, o25, sum(T - 10 < m <= T for m in S), fav and (a - b) * fav, od, len(gols) - a - b, sum(m <= 45 for m in gols) - a - b])
    (D / f"gols_odd_real_{n}.json").write_text(json.dumps(out), encoding="utf-8")
    print(n, len(G), "jogos,", len(out), "minutos")


def medir():
    X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
    # logo depois de um gol a odd antiga ainda aparece no histórico e parece valor: só placar igual ao de 3 minutos antes (olha só para trás)
    placar = {(x[0], x[1]): x[2] + x[3] for x in X}
    if "--cru" not in sys.argv:
        X = [x for x in X if placar.get((x[0], x[1] - 3)) == x[2] + x[3] and placar.get((x[0], x[1] - 1)) == x[2] + x[3]]
    lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
    print(len(lado), "jogos")
    um = [x for x in X if x[1] % 10 == 0]
    print("CHANCE DE MAIS UM GOL (minutos 20, 30, ... 80), pela Unibet:")
    F = collections.defaultdict(list)
    for x in um:
        v = x[7].get("unibet|g|0")
        if v:
            p = aovivo.chance_mais(1, x[1], x[4])
            F[int(p * 10)].append((p, (1 / v[0]) / (1 / v[0] + 1 / v[1]), x[8] > 0))
    print("  " + " | ".join(f"nossa {fmean(y[0] for y in f):.0%}, casa {fmean(y[1] for y in f):.0%}, saiu {fmean(y[2] for y in f):.0%} ({len(f)})" for _, f in sorted(F.items())))

    def apostar(casa, q, lado_, conta, filtro, de, ate, minimo):
        R, R30, feito = [[], []], [], set()
        for x in X:
            i, T, a, b, o25, ch, sf, od, falta, falta1 = x
            if i in feito or not de <= T <= ate or not filtro(x):
                continue
            for k in (0, 1) if q == "g" else (0,):
                v = od.get(f"{casa}|{q}|{k}")
                if not v:
                    continue
                p = aovivo.chance_1t(T, o25) if q == "g1" else aovivo.chance_mais(k + 1, T, o25)
                o, u, o3 = (v[0], v[1], v[2]) if lado_ == "Over" else (v[1], v[0], v[3])
                p = p if lado_ == "Over" else 1 - p
                p = op.mista(p, o, u) if conta == "mista" else p
                if 1.5 <= o <= 3.5 and minimo <= p * o - 1 <= .15:
                    w = ((falta1 if q == "g1" else falta) > k) == (lado_ == "Over")
                    R[lado[i]].append((o, w))
                    if o3 and p * o3 >= 1:
                        R30.append((o3, w))
                    feito.add(i)
                    break
        n = [sum(o - 1 if w else -1 for o, w in r) for r in R]
        return f"{co.conta(R[0] + R[1])} | metades {n[0]:+.1f} e {n[1]:+.1f} | 30 s depois {sum(o - 1 if w else -1 for o, w in R30):+.1f} em {len(R30)}"
    livre, press = lambda x: abs(x[2] - x[3]) <= 2, lambda x: abs(x[2] - x[3]) <= 2 and x[5] >= 4
    CASOS = [("Over, pressão, nossa+casa 3%+ (regra)", "g", "Over", "mista", press, 12, 80, .03), ("Over, sem olhar pressão, nossa+casa 3%+", "g", "Over", "mista", livre, 12, 80, .03), ("Over em TODA situação de pressão, odd 1,50+ (sem exigir valor)", "g", "Over", "mista", press, 12, 80, -.15),
             ("Over, pressão, só a nossa 5%+", "g", "Over", "nossa", press, 12, 80, .05), ("   mesma, 12 a 45'", "g", "Over", "nossa", press, 12, 43, .05), ("   mesma, 48 a 69'", "g", "Over", "nossa", press, 48, 69, .05),
             ("Over limite 70 a 80', 5+ chutes, só a nossa 5%+", "g", "Over", "nossa", lambda x: livre(x) and x[5] >= 5, 70, 80, .05),
             ("Over, favorito perdendo por 1 ou 2, só a nossa 5%+", "g", "Over", "nossa", lambda x: x[6] in (-1, -2), 12, 80, .05),
             ("Over limite 1º tempo 15 a 33', 5+ chutes, 5%+", "g1", "Over", "nossa", lambda x: livre(x) and x[5] >= 5, 15, 33, .05), ("   nossa+casa 3%+, 5+ chutes", "g1", "Over", "mista", lambda x: livre(x) and x[5] >= 5, 15, 33, .03), ("   nossa+casa 3%+, sem olhar chutes", "g1", "Over", "mista", livre, 15, 33, .03), ("   sem olhar chutes", "g1", "Over", "nossa", livre, 15, 33, .05),
             ("Under, jogo morno (até 2 chutes), nossa+casa 3%+ (regra)", "g", "Under", "mista", lambda x: abs(x[2] - x[3]) <= 1 and x[5] <= 2, 12, 80, .03)]
    for casa in CASAS:
        print(f"\n=== {casa}")
        for nome, *c in CASOS:
            print(f"  {nome}: {apostar(casa, c[0], c[1], c[2], c[3], *c[4:])}")


if __name__ == "__main__":
    tabela(sys.argv[3], sys.argv[4]) if sys.argv[1] == "tabela" else medir()
