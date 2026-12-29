"""Over limite de gols: (A) quanto a odd anda no atraso da fonte e o que isso faz com o alerta de 15-33' e 70-80'; (B) a casa cobra o acréscimo longo previsto no
gol do fim de cada tempo, como no canto limite não cobra? (usuário, 29/12/2026: "faça o mesmo com o over limite de gols")
Uso: python backtest/over_limite_atraso.py <pasta dados> <jogos> <parte 1|2> <ticks_cantos da parte> <saida>  |  ... medir <saidas>..."""
import json
import math
import sys
from pathlib import Path
from statistics import fmean, median, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
sys.stdout.reconfigure(encoding="utf-8")
DS = (0, 15, 30, 60, 90)
CASAS = ("unibet", "bet365", "pinnacle")
if sys.argv[1] != "medir":
    import cantos_odd_real as co
    D, n = Path(sys.argv[1]), sys.argv[3]
    acr = {(r[0], r[2], r[3]): r[5] for r in json.load(open(sys.argv[4]))}
    X = {(r[0], r[1]): r for r in json.load(open(D / f"gols_odd_real_{n}.json"))}
    o25 = {r[0]: r[4] for r in X.values()}
    G = co.carregar([str(D / "historico" / f"parte{n}.json.gz")], str(D / "cantos_minuto.json"), sys.argv[2])[0]
    out, vazio = [], [[0, 0]]
    for g in G:
        if g["id"] not in o25:
            continue
        gols = sorted(g["gc"] + g["gf"])
        for T in [*range(15, 34), *range(39, 44), *range(70, 81), *range(84, 89)]:
            q = "1T" if T <= 45 else "FT"
            t, (a, b), z = co.real(g, q, T), co.placar(g, T), X.get((g["id"], T))
            if t is None or abs(a - b) > 2 or T <= 33 and not z or 70 <= T <= 80 and not z or T > 80 and not X.get((g["id"], 80)):
                continue                     # sem a linha da tabela de gols: expulsão ou odd parada
            if any(T - 3 < m <= T for m in gols):
                continue                     # gol há pouco: a odd antiga pareceria valor
            for c in CASAS:
                h, m = g["odds"].get(c, {}), "g1" if q == "1T" else "g"
                ov, un = (h.get(f"{m}|{a + b + .5}|{k}") or vazio for k in ("over", "under"))
                baixo = h.get(f"{m}|{a + b - .5}|over") or vazio
                if a + b and co.preco(baixo, t):
                    continue
                v = [[co.preco(ov, t - d) or 0, co.preco(un, t - d) or 0] for d in DS]
                dep = co.preco(ov, t + 30) or 0
                if v[0][0] > 1 and v[0][1] > 1 and 1 < 1 / v[0][0] + 1 / v[0][1] < 1.2:
                    fav = z[6] if z else None
                    out.append([g["id"], c, q, T, o25[g["id"]], z[5] if z else None, fav, acr.get((g["id"], q, T)), any(T < k <= (45 if q == "1T" else 90) for k in gols), v, dep])
    json.dump(out, open(sys.argv[5], "w"))
    sys.exit(print(n, len(G), "jogos", len(out), "linhas"))

import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402

R = sorted((r for a in sys.argv[2:] for r in json.load(open(a))), key=lambda r: (r[0], r[3]))
lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in R}))}
conta = lambda g: f"{len(g)} ap, {sum(v > 0 for v in g)}V, {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5 if len(g) > 1 else 0:.0f})"
FX = {"1T 15-33'": (15, 33), "2T 70-80'": (70, 80)}
print("A) TICKS NO ATRASO (sem gol): típicos, média, alta em %")
SOBE = {}
for c in CASAS:
    for nome, (m0, m1) in FX.items():
        x = [r for r in R if r[1] == c and m0 <= r[3] <= m1]
        t = []
        for z, d in enumerate(DS[1:], 1):
            y = [r for r in x if r[9][z][0] > 1 and r[9][0][0] <= 3.5]
            f = median(r[9][0][0] / r[9][z][0] for r in y)
            SOBE[c, nome, z] = f
            t.append(f"{d} s: {median(abs(100 * (r[9][0][0] - r[9][z][0])) for r in y):.0f} ticks, {100 * fmean(r[9][0][0] - r[9][z][0] for r in y):+.1f}, {f - 1:+.1%}, subiu {fmean(r[9][0][0] > r[9][z][0] for r in y):.0%}")
        print(f"  {c} {nome}: " + " | ".join(t))
print("\nALERTA PELO MÉTODO (pressão 4+ chutes ou favorito perdendo), por atraso. 1T: valor 3%+; 2T: até 12% abaixo da mínima. Entra na odd de agora")
MIN = {}


def minima(p):
    k = round(p, 2)
    if k not in MIN:
        MIN[k] = max(1.5, aovivo.odd_de_entrada(k))
    return MIN[k]


for c in CASAS:
    for nome, (m0, m1) in FX.items():
        for z, d in enumerate(DS):
            for soma in ((0, 1) if d in (30, 60) else (0,)):
                al = {}
                for r in R:
                    if r[1] != c or not m0 <= r[3] <= m1 or r[0] in al or not ((r[5] or 0) >= 4 or (r[6] or 0) < 0) or not r[9][z][0] > 1 or not r[9][z][1] > 1:
                        continue
                    p = aovivo.chance_1t(r[3] - 1, r[4]) if r[2] == "1T" else aovivo.chance_mais(1, r[3] - 1, r[4])
                    if (r[6] or 0) < 0:
                        p = 1 - (1 - p) ** 1.1
                    f = SOBE.get((c, nome, z), 1) if soma else 1
                    o, u, piso = r[9][z][0] * f, r[9][z][1] / f, minima(p) * (1 if r[2] == "1T" else .88)
                    piso = max(1.5, piso)
                    if piso <= o <= 3.5 and op.mista(p, o, u) * o - 1 <= .15:
                        al[r[0]] = ((r[9][0][0] - 1 if r[8] else -1) if r[9][0][0] >= piso - .005 else None)
                g = [v for v in al.values() if v is not None]
                h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
                print(f"  {c} {nome} {d:2} s{' + alta' if soma else '':7}: {len(al):3} alertas, ainda paga {len(g) / max(1, len(al)):.0%}, {conta(g)}, metades {h[0]:+.1f}/{h[1]:+.1f}")
print("\nB) GOL ANTES DA PLACA: 1/odd da casa x o que saiu, por acréscimo previsto; e entrar em tudo, 1ª odd de 1,50 a 3,50 por jogo")
for c in CASAS:
    for q, corte in (("1T", 3), ("FT", 5)):
        for nome, f in (("longo", lambda a: a >= corte), ("curto", lambda a: a < corte)):
            x = [r for r in R if r[1] == c and r[2] == q and r[7] is not None and f(r[7])]
            t = []
            for m in sorted({r[3] for r in x}):
                g = [r for r in x if r[3] == m]
                if len(g) >= 20:
                    just = fmean((1 / r[9][0][0]) / (1 / r[9][0][0] + 1 / r[9][0][1]) for r in g)
                    t.append(f"{m}' {len(g)}j casa {just:.0%} saiu {fmean(r[8] for r in g):.0%}")
            um = {}
            for r in x:
                if 1.5 <= r[9][0][0] <= 5 and r[0] not in um:
                    um[r[0]] = r[9][0][0] - 1 if r[8] else -1
            h = [sum(v for i, v in um.items() if lado[i] == k) for k in (0, 1)]
            print(f"  {c} {q} {nome}: " + " | ".join(t) + f" || tudo, odd 1,50-5: {conta(list(um.values()))} metades {h[0]:+.1f}/{h[1]:+.1f}")
