"""Margem pedida em cada mercado do futebol (pedido do usuário, 28/12/2026): odd da casa, odd justa, mínima pedida e lucro com margem de 0 a 10%, na odd real.
1º (partes em paralelo): python backtest/margem_futebol.py tabela <pasta dados> <jogos> <1|2>    2º: ... medir <pasta dados> (usa também gols_odd_real_*.json)"""
import json
import random
import sys
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import cantos_odd_real as co  # noqa: E402
import coletor  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D, CASAS, MARGENS = Path(sys.argv[2]), ("unibet", "bet365", "pinnacle"), (0, .01, .02, .03, .05, .08, .10)


def tabela(jogos, n):
    """[mercado, casa, jogo, odd, odd 30 s depois, chance da conta, lucro por unidade se entrar agora como fração (1 ganhou, 0 perdeu, .5 devolvida)]"""
    G, _ = co.carregar([str(D / "historico" / f"parte{n}.json.gz")], str(D / "cantos_minuto.json"), jogos)
    for k in (0, 1):
        co.PARADAS.update(json.load(open(D / f"paradas_{k}.json", encoding="utf-8")))
    out = []
    for g in G:
        for tempo, ms in (("1T", range(39, 44)), ("FT", range(84, 89))):
            r = {}
            for t in ms:
                for casa in CASAS:
                    s = co.situacao(g, casa, tempo, t)
                    if s and 1.57 <= s[0] <= 3.5:
                        r[t] = r[t] if t in r else co.regra(g, tempo, t)
                        if r[t] and r[t][1] >= co.cl.ACR_BOM[tempo]:
                            out.append([f"Canto limite {tempo}", casa, g["id"], s[0], s[1], r[t][0], int(s[3])])
        # antes do jogo, 10 min para o apito: a Pinnacle sem margem é a referência
        P, X = g["odds"].get("pinnacle", {}), {}
        for k in P:
            q, l, lado = k.split("|")
            if q in ("g", "c", "x"):
                X.setdefault((q, l), {})[lado] = co.preco(P[k], -600)
        gols, cantos = [len(g["gc"]), len(g["gf"])], len(g["C"])
        for (q, l), v in X.items():
            if len(v) != (3 if q == "x" else 2) or min(v.values()) <= 1:
                continue
            justa = coletor._shin(v)
            for casa in ("unibet", "bet365"):
                for lado, p in justa.items():
                    s = g["odds"].get(casa, {}).get(f"{q}|{l}|{lado}")
                    o = s and co.preco(s, -600)
                    if not o or not 1.5 <= o <= 3.5 or q != "x" and float(l) % 1 != .5:
                        continue
                    if q == "x":
                        w = {"home": gols[0] > gols[1], "draw": gols[0] == gols[1], "away": gols[0] < gols[1]}[lado]
                    else:
                        w = ((sum(gols) if q == "g" else cantos) > float(l)) == (lado == "over")
                    out.append([{"g": "Pré-jogo: gols", "c": "Pré-jogo: escanteios", "x": "Pré-jogo: vencedor"}[q], casa, g["id"], o, co.preco(s, -570), p, int(w)])
    # over de escanteios com o favorito perdendo: a conta de um jogo nunca o viu
    ordem = sorted(range(len(G)), key=lambda i: hash_estavel(G[i]["id"]))
    met = {j: k % 2 for k, j in enumerate(ordem)}
    R = [(i, t, 0, 0, sum(m > t for m, _ in g["C"])) for i, g in enumerate(G) for t in range(45, 88, 3)]
    W = [co.ajustar([r for r in R if met[r[0]] != k]) for k in (0, 1)]
    asia = [[casa, ev, trinta, g["id"], *x] for casa in CASAS for ev in MARGENS for trinta in (0, 1) for i, g in enumerate(G) for x in [co.asiatico(g, casa, W[met[i]], (1.5, 3.5), ev, bool(trinta))] if x]
    (D / f"margem_futebol_{n}.json").write_text(json.dumps({"x": out, "asia": asia}), encoding="utf-8")
    print(n, len(G), "jogos,", len(out), "situações,", len(asia), "do asiático")


def gols():
    X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
    pl = {(x[0], x[1]): x[2] + x[3] for x in X}
    for i, T, a, b, o25, ch, sf, od, falta, falta1 in X:
        if not pl.get((i, T - 3)) == a + b == pl.get((i, T - 1)):
            continue
        for casa in CASAS:
            for nome, q, lado, ok in (("Over de gols com pressão", "g", 0, ch >= 4 and abs(a - b) <= 2), ("Under de gols, jogo morno", "g", 1, ch <= 2 and abs(a - b) <= 1), ("Over de gols 1º tempo", "g1", 0, 15 <= T <= 33 and ch >= 5 and abs(a - b) <= 2)):
                for k in (0, 1) if ok and q == "g" else (0,) if ok else ():
                    v = od.get(f"{casa}|{q}|{k}")
                    if not v or not 1.5 <= v[lado] <= 3.5:
                        continue
                    p = aovivo.chance_1t(T, o25) if q == "g1" else aovivo.chance_mais(k + 1, T, o25)
                    p = op.mista(1 - p if lado else p, v[lado], v[1 - lado])
                    yield nome, casa, i, v[lado], v[2 + lado], p, int(((falta1 if q == "g1" else falta) > k) != bool(lado))


def linha(L):
    """L = [(jogo, odd, lucro)]"""
    if not L:
        return "nenhuma"
    r = [x[2] for x in L]
    h = [sum(x[2] for x in L if int(hash_estavel(x[0]), 16) % 2 == k) for k in (0, 1)]
    e = 1.96 * (sum((x - fmean(r)) ** 2 for x in r) / max(len(r) - 1, 1) / len(r)) ** .5
    return f"{len(r):4} ap, {fmean(x > 0 for x in r):.0%}, {sum(r):+6.1f} un, ROI {fmean(r):+.0%}±{e:.0%}, metades {h[0]:+.1f}/{h[1]:+.1f}"


def medir():
    T = [json.loads((D / f"margem_futebol_{n}.json").read_text(encoding="utf-8")) for n in (1, 2)]
    M = {}
    for x in [*[tuple(x) for t in T for x in t["x"]], *gols()]:
        M.setdefault((x[0], x[1]), []).append(x[2:])
    USO = {"Canto limite 1T": .05, "Canto limite FT": .05, "Over de gols com pressão": .03, "Under de gols, jogo morno": .03, "Over de gols 1º tempo": .03}
    for (nome, casa), X in sorted(M.items(), key=lambda k: (k[0][0], CASAS.index(k[0][1]))):
        uso, teto = USO.get(nome, .02), .25 if "Canto" in nome else .15
        print(f"\n{nome} | {casa} | odd da casa {fmean(x[1] for x in X):.2f}, justa {fmean(1 / x[3] for x in X):.2f}, mínima {fmean((1 + uso) / x[3] for x in X):.2f} | {len({x[0] for x in X})} jogos | conta {fmean(x[3] for x in X):.0%}, saiu {fmean(x[4] for x in X):.0%}")
        for m in MARGENS:
            a, b, visto = [], [], set()
            for i, o, o3, p, w in X:
                if m <= p * o - 1 <= teto and i not in visto:
                    visto.add(i)
                    a.append((i, o, o - 1 if w else -1))
                    if o3:
                        b.append(o3 - 1 if w else -1)
            print(f"   {m:4.0%}{' <- hoje' if m == uso else '':8} {linha(a)} | 30 s depois {sum(b):+.1f} em {len(b)}")
    A = [x for t in T for x in t["asia"]]
    for casa in CASAS:
        print(f"\nOver de escanteios, favorito perdendo | {casa}")
        for m in MARGENS:
            a, b = [[(x[3], x[4], x[5]) for x in A if x[0] == casa and x[1] == m and x[2] == k] for k in (0, 1)]
            print(f"   {m:4.0%} {linha(a)} | 30 s depois {sum(x[2] for x in b):+.1f} em {len(b)}")


if __name__ == "__main__":
    tabela(sys.argv[3], sys.argv[4]) if sys.argv[1] == "tabela" else medir()
