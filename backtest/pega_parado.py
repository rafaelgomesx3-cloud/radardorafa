"""A ODD AINDA ESTÁ LÁ QUANDO O ALERTA CHEGA? (usuário, 30/12/2026: "vamos calibrar, deixar perto dos 100%"). Um alerta por jogo e mercado, com a mínima de hoje; quantas vezes a casa ainda paga
a mínima 16, 32 e 48 s depois e quanto rende, esperando ou não o relógio do jogo parar. Uso: pega_parado.py s|p|el <casa> <saidas de odd_velha_extrai.py>"""
import json
import sys
import zlib
from pathlib import Path
from statistics import NormalDist, pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import odd_propria as op

sys.stdout.reconfigure(encoding="utf-8")
QUE, N = sys.argv[1], NormalDist()
EL, M = QUE == "el", "p" if QUE == "p" else "s"
QM, VE = 10 if EL else 12, 1 if QUE == "s" else 3       # VE = posição do placar de 20 s atrás
I = 3 if M == "s" else 4


def base(t):
    return (.03 if t < 33.98 else .05) if EL else .04 if M == "s" else .08 if t < 35.98 else .05


def filtro(t, s, hcp, dif, pre):
    """True = fora da regra."""
    if EL:
        return not 30 <= t <= 37 or abs(dif) >= 20
    if M == "p":
        return t < (24 if s > 0 else 36)
    return t < 6 or hcp > 0 and not (pre * s < 0 and dif * s < 0)


def na_linha(d, l, s, t):
    """O que a casa pagaria na linha l, pelo preço da linha principal dela (mesma margem da casa). A casa costuma manter a linha antiga com outra odd."""
    if d[0] == l:
        return d[1 if s > 0 else 2]
    m = 1 / d[1] + 1 / d[2]
    sd = op.margem("hcp" if M == "s" else "total", t / QM, EL)
    h = N.inv_cdf(1 / d[1] / m) * sd + (-d[0] if M == "s" else d[0])
    p = N.cdf((h + l if M == "s" else h - l) / sd)
    return 1 / (max(.01, p if s > 0 else 1 - p) * m)


def voltas(j, ch, vel, perto=0):
    """O que passa na regra de hoje em cada volta."""
    V, Q = j["v"], {r[0]: r[1:4] for r in j["o"][ch]}
    pre = j.get("pre", 0)

    def lado(k):
        """[(valor, s, linha, odd, chance)] que a regra no ar deixa passar na volta k."""
        q, v, a = Q.get(k - vel), V[k][VE] if k < len(V) else None, V[k - vel][VE] if k >= vel else None
        if not q or not v or not a:
            return []
        l, x, y = q
        n = lambda w: op.chance_basquete("hcp" if M == "s" else "total", w[I], l, w[0] / QM, EL)
        nv, p, p0, out = n(v), op.mista(n(v), x, y), op.mista(n(a), x, y), []
        for s, od in ((1, x), (-1, y)):
            c, c0, eu = (p, p0, nv) if s > 0 else (1 - p, 1 - p0, 1 - nv)
            if 1.5 <= od <= 3.5 and base(v[0]) - perto <= c * od - 1 <= .15 and (EL or .02 - perto <= c0 * od - 1 <= .15 and eu >= .5) and not filtro(v[0], s, l * s, v[1] - v[2], pre):
                out.append((c * od - 1, s, l, od, c, base(v[0])))
        return out
    return [lado(k) for k in range(len(V))]


casa = sys.argv[2]
ch = f"{casa}|{M}"
J = {i: v for a in sys.argv[3:] for i, v in json.load(open(a)).items() if ch in v["o"]}
T = {i: voltas(j, ch, 2) for i, j in J.items()}
QS = {i: {r[0]: r[1:4] for r in j["o"][ch]} for i, j in J.items()}


def parado(V, k, n):
    """Relógio parado nas últimas n voltas (tempo pedido, intervalo), pelo placar que o robô tem."""
    return k >= n and V[k][VE] and all(V[k - i][VE] and V[k - i][VE][0] == V[k][VE][0] for i in range(1, n + 1))


def firme(Q, k, n):
    """O preço da casa não mexeu nas últimas n voltas (contando o atraso de 2)."""
    q = Q.get(k - 2)
    return q and all(Q.get(k - 2 - i) == q for i in range(1, n + 1))


def seguido(L, k, o, n):
    return k >= n and all(any(x[1] == o[1] for x in L[k - i]) for i in range(1, n + 1))


FR = {"hoje": lambda *a: True}


def intervalo(V, k):
    """Fim de quarto: relógio em cima da virada."""
    r = V[k][VE][0] % QM
    return min(r, QM - r) < .02


for n in (1, 2, 3, 4, 6):
    FR[f"parado {16 * n} s"] = lambda V, Q, L, k, o, n=n: parado(V, k, n)
for n in (2, 3):
    FR[f"parado {16 * n} s + visto 2x"] = lambda V, Q, L, k, o, n=n: parado(V, k, n) and seguido(L, k, o, 1)
    FR[f"parado {16 * n} s + preço firme 16 s"] = lambda V, Q, L, k, o, n=n: parado(V, k, n) and firme(Q, k, 1)
FR["só fim de quarto"] = lambda V, Q, L, k, o: intervalo(V, k)
FR["só fim de quarto, 32 s"] = lambda V, Q, L, k, o: intervalo(V, k) and parado(V, k, 2)
FR["parado 32 s, menos fim de quarto"] = lambda V, Q, L, k, o: not intervalo(V, k) and parado(V, k, 2)


def um(i, freio):
    j, L, Q, f = J[i], T[i], QS[i], J[i]["fim"]
    V = j["v"]
    for k, ops in enumerate(L):
        ops = [o for o in ops if (M != "s" or QUE == "el" or o[2] * o[1] < 0) and freio(V, Q, L, k, o)]
        if not ops:
            continue
        ev, s, l, od, c, mi = max(ops)
        minima, placar, paga, pl = max(1.5, (1 + mi) / c), V[k][VE][1:3], [], None
        vivo = True
        for h in (1, 2, 3):
            real, d = V[k + h][VE - 1 if QUE == "s" else 1] if k + h < len(V) else None, Q.get(k + h)
            o = real and d and na_linha(d, l, s, real[0])
            paga.append(None if not o else o >= minima)
            vivo = vivo and bool(real) and real[1:3] == placar
            if vivo and o and o >= minima and pl is None:
                r = (f[0] - f[1] + l if M == "s" else f[0] + f[1] - l) * s
                pl = 0 if r == 0 else min(o, max(od, minima)) - 1 if r > 0 else -1
        r = (f[0] - f[1] + l if M == "s" else f[0] + f[1] - l) * s
        return paga, pl, r > 0 if r else None
    return None


print(f"=== {QUE} {casa}: {len(J)} jogos")
ref = None
for nome, freio in FR.items():
    R = {i: r for i in J if (r := um(i, freio))}
    if not R:
        continue
    p = []
    for h in range(3):
        z = [r[0][h] for r in R.values() if r[0][h] is not None]
        p.append(f"{sum(z) / max(1, len(z)):4.0%}")
    e = {i: r[1] for i, r in R.items() if r[1] is not None}
    ref = ref or e
    d = [e.get(i, 0) - ref.get(i, 0) for i in J]
    g = [r[2] for r in R.values() if r[2] is not None]
    mt = [sum(x for i, x in e.items() if zlib.crc32(i.encode()) % 2 == h) for h in (0, 1)]
    print(f" {nome:27}| {len(R):4} alertas | paga 16/32/48 s {' '.join(p)} | deu p/ pegar {len(e) / len(R):4.0%} ({len(e):3}) | acerto {sum(g) / max(1, len(g)):3.0%} | {sum(e.values()):+6.1f} un ({mt[0]:+.0f} {mt[1]:+.0f}) | contra hoje {sum(d):+5.1f} ±{1.96 * pstdev(d) * len(d) ** .5:.0f}")
