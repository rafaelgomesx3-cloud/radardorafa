"""O histórico de escanteios dos dois times (só jogos anteriores) e o ritmo do próprio jogo melhoram a chance do canto limite? (pedido do usuário, 28/12/2026)
Uso: python backtest/historico_canto_limite.py cantos_minuto.json <radar-stats/dados/futebol/jogos>"""
import collections
import json
import math
import random
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import canto_limite as cl  # noqa: E402
from chance_canto_limite import MIN, estado  # noqa: E402


def historico(pasta):
    """{id do jogo: (média de escanteios nos jogos anteriores dos dois times - média da liga até ali, nº de jogos do time com menos)}"""
    out = {}
    for a in Path(pasta).glob("*.json"):
        ant, lig = collections.defaultdict(list), []
        for x in sorted(json.loads(a.read_text(encoding="utf-8")), key=lambda x: x["inicio"]):
            c, f = x["c"], x["f"]
            if c.get("escanteios") is None or f.get("escanteios") is None:
                continue
            hc, hf, tot = ant[c["id"]], ant[f["id"]], c["escanteios"] + f["escanteios"]
            if min(len(hc), len(hf)) >= 5:
                m = fmean(lig)
                enc = lambda h: (fmean(h) - m) * len(h) / (len(h) + 8)  # poucos jogos: puxa para a média da liga
                out[str(x["id"])] = enc(hc) + enc(hf), m
            hc.append(tot)
            hf.append(tot)
            lig.append(tot)
    return out


def ajustar(X, n):
    """Regressão logística com a chance da tabela como ponto de partida (n pesos), por Newton."""
    w = [0.0] * n
    for _ in range(8):
        g, H = [0.0] * n, [[1e-6 * (a == b) for b in range(n)] for a in range(n)]
        for z, u, y, _ in X:
            p = 1 / (1 + math.exp(-z - sum(a * b for a, b in zip(w, u))))
            for a in range(n):
                g[a] += (y - p) * u[a]
                for b in range(n):
                    H[a][b] += p * (1 - p) * u[a] * u[b]
        M = [H[a] + [g[a]] for a in range(n)]
        for a in range(n):  # eliminação de Gauss
            pv = M[a][a]
            M[a] = [v / pv for v in M[a]]
            for b in range(n):
                if b != a:
                    k = M[b][a]
                    M[b] = [v - k * q for v, q in zip(M[b], M[a])]
        w = [x + M[a][n] for a, x in enumerate(w)]
    return w


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    D, H = json.load(open(sys.argv[1], encoding="utf-8")), historico(sys.argv[2])
    L = []
    for i, j in D.items():
        ev = j.get("ev") or []
        if not ev or any(e[1] > 90 and not e[2] for e in ev) or max(e[1] for e in ev) < 85 or i not in H:
            continue
        for t in MIN:
            for m in MIN[t]:
                y, d, press = estado(ev, t, m)
                if abs(d) >= 3:
                    continue
                p = min(.97, cl.BASE[t][m] + (cl.BONUS if t == "FT" and press else 0))
                ja = sum(e[0] == "C" and e[1] <= m for e in ev)
                L.append((i, t, m, p, y, H[i][0], ja - H[i][1] * m / 95))
    ids = sorted({x[0] for x in L})
    print(f"{len(ids)} jogos com 5+ jogos anteriores dos dois times; histórico varia ±{pstdev([H[i][0] for i in ids]):.1f} escanteios")
    print("\nPor faixa (disse a tabela -> saiu):")
    for nome, k in (("histórico dos times", 5), ("ritmo neste jogo", 6)):
        for t in MIN:
            X = sorted((x for x in L if x[1] == t), key=lambda x: x[k])
            for q, r in enumerate(("poucos escanteios", "médio", "muitos escanteios")):
                v = X[len(X) * q // 3:len(X) * (q + 1) // 3]
                por = collections.defaultdict(list)
                for x in v:
                    por[x[0]].append(x[4] - x[3])
                dif = fmean(x[4] - x[3] for x in v)
                e = 196 * math.sqrt(sum(sum(a - dif for a in g) ** 2 for g in por.values())) / len(v)
                print(f"   {nome}, {t}, {r}: {fmean(x[3] for x in v):.1%} -> {fmean(x[4] for x in v):.1%} ({dif * 100:+.1f} ± {e:.1f})")
    lg = lambda p: math.log(p / (1 - p))
    modelos = {"tabela (hoje)": lambda x: [], "só nível": lambda x: [1.0], "+ histórico": lambda x: [1.0, x[5]], "+ ritmo do jogo": lambda x: [1.0, x[6]], "+ os dois": lambda x: [1.0, x[5], x[6]]}
    print("\nErro da chance em jogos não vistos (10 rodadas de 5 partes):")
    res = {k: collections.defaultdict(list) for k in modelos}
    for rod in range(10):
        s = ids[:]
        random.Random(rod).shuffle(s)
        g = {i: n % 5 for n, i in enumerate(s)}
        for k, u in modelos.items():
            for q in range(5):
                W = {}
                for t in MIN:
                    X = [(lg(x[3]), u(x), x[4], 0) for x in L if x[1] == t and g[x[0]] != q]
                    W[t] = ajustar(X, len(X[0][1])) if X[0][1] else []
                for x in L:
                    if g[x[0]] == q:
                        p = 1 / (1 + math.exp(-lg(x[3]) - sum(a * b for a, b in zip(W[x[1]], u(x)))))
                        res[k][x[0]].append(-math.log(p if x[4] else 1 - p))
    base = {i: fmean(v) for i, v in res["tabela (hoje)"].items()}
    for k, r in res.items():
        d = [fmean(r[i]) - base[i] for i in ids]
        print(f"   {k}: {fmean(fmean(r[i]) for i in ids):.4f} | contra hoje {fmean(d):+.4f} ± {1.96 * pstdev(d) / math.sqrt(len(d)):.4f}")
    for t in MIN:
        print("   pesos com todos os jogos,", t, [round(w, 3) for w in ajustar([(lg(x[3]), [1.0, x[5], x[6]], x[4], 0) for x in L if x[1] == t], 3)])


if __name__ == "__main__":
    main()
