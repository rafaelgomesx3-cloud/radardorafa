"""Dá para prever o acréscimo sem a narração da ESPN? Só com o que uma API de eventos traz: gols, cartões, trocas e VAR (sem o tempo parado por lesão).
Pesos ajustados em metade dos jogos e usados na outra. Depois refaz o canto limite na odd real com a previsão nova.
Uso: python backtest/acrescimo_sem_narracao.py <cantos_minuto.json> <radar-stats/dados/futebol/jogos> <parte1.json.gz> [parte2.json.gz] [--so-previsao]"""
import collections
import json
import sys
from pathlib import Path
from statistics import fmean, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import canto_limite as cl  # noqa: E402
import cantos_odd_real as co  # noqa: E402

ORIG = cl.acrescimo


def lances(P):
    cl.NARRACAO.clear()
    cl.narracao("x", [{"text": x[3], "time": {"displayValue": x[0], "value": x[1]}} for x in P])
    n = cl.NARRACAO.pop("x")
    return n["lances"], {k: v[0] for k, v in n["placa"].items()}


def feats(ls, tempo, T, dif, liga, ligas):
    ini = 0 if tempo == "1T" else 45
    l = [x for x in ls if ini < x[1] <= T and not (tempo == "1T" and x[2])]
    q = lambda k: sum(x[0] == k for x in l)
    pares = {x[1] for x in l if x[0] == "sub"}
    return [1, len(pares), q("var"), q("gol"), q("amar"), q("verm"), dif == 0, dif >= 2, *(liga == x for x in ligas)]


def resolver(X, y, l2=8.0):
    n = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) + (l2 if i == j and i > 7 else .01 if i == j else 0) for j in range(n)] + [sum(r[i] * v for r, v in zip(X, y))] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda k: abs(A[k][i]))
        A[i], A[p] = A[p], A[i]
        for k in range(n):
            if k != i and A[i][i]:
                f = A[k][i] / A[i][i]
                A[k] = [a - f * b for a, b in zip(A[k], A[i])]
    return [A[i][n] / A[i][i] for i in range(n)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    so = "--so-previsao" in sys.argv
    if so:
        sys.argv.remove("--so-previsao")
    pasta, V = Path(sys.argv[1]).parent, json.load(open(sys.argv[1], encoding="utf-8"))
    PAR = {}
    for n in (0, 1):
        PAR.update(json.load(open(pasta / f"paradas_{n}.json", encoding="utf-8")))
    B = {str(x["id"]): x for f in Path(sys.argv[2]).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
    J = {i: (*lances(P), V[i]["lg"].split("/")[1], V[i]["ev"]) for i, P in PAR.items() if i in V and i in B}
    ligas = sorted({j[2] for j in J.values()})
    lado = {i: n % 2 for n, i in enumerate(sorted(J, key=lambda z: hash_estavel(z)))}
    dif = lambda i, T: abs(sum(m <= T for m in B[i]["c"]["min_gols"]) - sum(m <= T for m in B[i]["f"]["min_gols"]))
    W, PRED = {}, {}
    for tempo, T in (("1T", 40), ("FT", 85)):
        for z in (0, 1):
            X, y = zip(*[(feats(ls, tempo, T, dif(i, T), lg, ligas), pl[tempo]) for i, (ls, pl, lg, _) in J.items() if lado[i] != z and tempo in pl])
            W[tempo, z] = resolver(X, y)
        R = []
        for i, (ls, pl, lg, ev) in J.items():
            if tempo not in pl:
                continue
            cl.NARRACAO["x"] = {"lances": ls, "placa": {}, "lida": True}
            velho = ORIG({"id": "x", "min": T - 1, "placar": (dif(i, T), 0), "liga": lg}, tempo)[0]
            novo = sum(a * b for a, b in zip(W[tempo, lado[i]], feats(ls, tempo, T, dif(i, T), lg, ligas)))
            R.append((pl[tempo], velho, novo, any(e[0] == "C" and T < e[1] <= (45 if tempo == "1T" else 90) for e in ev)))
        cl.NARRACAO.clear()
        y = [r[0] for r in R]
        print(f"\n{tempo}, aos {T}': {len(R)} jogos, acréscimo anunciado médio {fmean(y):.2f}")
        corr = lambda k: (fmean(r[0] * r[k] for r in R) - fmean(y) * fmean(r[k] for r in R)) / pstdev(y) / pstdev(r[k] for r in R)
        corte = cl.ACR_BOM[tempo]
        n = sum(r[1] >= corte for r in R)
        lim = sorted((r[2] for r in R), reverse=True)[n - 1]
        for nome, k, c in (("com a narração", 1, corte), ("sem a narração, mesmo corte", 2, corte), (f"sem a narração, corte {lim:.1f} (mesma quantidade)", 2, lim)):
            s, f = [r for r in R if r[k] >= c], [r for r in R if r[k] < c]
            print(f"   {nome}: erro médio {fmean(abs(r[0] - r[k]) for r in R):.2f} min, correlação {corr(k):.2f} | {len(s)} jogos longos: anunciado {fmean(r[0] for r in s):.2f}, saiu canto {fmean(r[3] for r in s):.0%} | curtos {fmean(r[0] for r in f):.2f}, {fmean(r[3] for r in f):.0%}")
        PRED[tempo] = lim
    if so:
        return

    def novo(v, tempo):
        n, i, T = cl.NARRACAO.get(v["id"]), v["id"], v["min"] + 1
        if not n or i not in J:
            return ORIG(v, tempo)
        x = sum(a * b for a, b in zip(W[tempo, lado[i]], feats(n["lances"], tempo, T, abs(v["placar"][0] - v["placar"][1]), v["liga"], ligas)))
        return round(min(max(x, 0), 12), 1), "previsto"
    cl.acrescimo = novo
    cl.ACR_BOM = {t: round(PRED[t], 1) for t in PRED}
    print("\nCANTO LIMITE NA ODD REAL, previsão SEM a narração, cortes", cl.ACR_BOM)
    co.main()


def hash_estavel(z):
    import hashlib
    return hashlib.md5(z.encode()).hexdigest()


if __name__ == "__main__":
    main()
