"""Prova geral da precificação do futebol (usuário, 29/12/2026: "faça a precificação do futebol, temos que [deixar] tudo muito bem assentado").
intervalo <football-data>                  gols do 2º tempo pela conta do monitor em 10 temporadas; 2017 a 2023 nunca entraram no ajuste dela
minuto    <football-data> <jogos>          a conta minuto a minuto em 2026/27, por placar, favorito e força; e se corrigir ajuda em jogos não vistos
peso      <pasta dados> <unibet|bet365|pinnacle>   quanto pesar a nossa conta contra a da casa, com odds reais (erro da chance, metades de jogos)
correcao  <football-data> <jogos> <pasta dados>    correção aprendida SÓ em 2017-2023, provada em 2023-26, em 2026/27 minuto a minuto e nas odds reais
pre       <football-data>                  antes do jogo: a Pinnacle sem a margem acerta? e o lucro de seguir o valor dela na bet365, em 10 temporadas
Uma correção só vale se aparece com o mesmo sinal, fora da margem, em épocas diferentes, e melhora jogos que não viu. Só mede, não muda nada."""
import collections
import csv
import io
import json
import math
import random
import re
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean

A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
sys.stdout.reconfigure(encoding="utf-8")
_env = {"math": math}
for _f in ("chance_mais", "chance_1t"):
    exec(re.search(rf"^def {_f}.*?(?=\n\n\n)", (A.parent / "aovivo.py").read_text(encoding="utf-8"), re.S | re.M)[0], _env)   # as contas do monitor, sem carregar o monitor
MAIS, T1 = _env["chance_mais"], _env["chance_1t"]
mu_ft = lambda t, o: -math.log(1 - MAIS(1, t, o, ajuste=False))      # gols esperados, sem o ajuste por quantidade (medido em `correcao`)
mu_1t = lambda t, o: -math.log(1 - T1(t, o))
po = lambda mu, n: 1 - sum(math.exp(-mu) * mu ** k / math.factorial(k) for k in range(n))      # n ou mais
perda = lambda p, y: -math.log(min(1, max(1e-9, p if y else 1 - p)))


def par(r, *pares):
    for ks in pares:
        try:
            x = [1 / float(r[k]) for k in ks]
            return [v / sum(x) for v in x]
        except (KeyError, ValueError, TypeError, ZeroDivisionError):
            pass
    return None


def csvs(pasta, so=None):
    for a in sorted(Path(pasta).glob("[0-9][0-9][0-9][0-9]_*.csv")):
        temp, liga = a.stem.split("_")
        if so and temp != so:
            continue
        for r in csv.DictReader(io.StringIO(a.read_bytes().decode("utf-8-sig", "replace"))):
            o = par(r, ("P>2.5", "P<2.5"), ("Avg>2.5", "Avg<2.5"), ("BbAv>2.5", "BbAv<2.5"), ("B365>2.5", "B365<2.5"))
            x = par(r, ("PSH", "PSD", "PSA"), ("AvgH", "AvgD", "AvgA"), ("B365H", "B365D", "B365A"))
            try:
                g = [int(r[k]) for k in ("HTHG", "HTAG", "FTHG", "FTAG")]
            except (KeyError, ValueError, TypeError):
                continue
            if o and x and .2 < o[0] < .95:
                yield temp, liga, r, o[0], x, g


def razao(L):
    """gols que saíram / gols da conta, com a margem de 95%. L = [(saiu, mu)]"""
    s, m = sum(a for a, _ in L), sum(b for _, b in L)
    return s / m, 1.96 * sum((a - b) ** 2 for a, b in L) ** .5 / m


def situacao(d, x):
    """d = diferença de gols a favor do mandante; x = chances de antes do jogo."""
    f, forte = (1 if x[0] >= x[2] else -1), max(x[0], x[2])
    if d == 0:
        return "empate"
    return ("favorito" if forte >= .5 else "equilibrado,") + (" ganhando" if d * f > 0 else " perdendo") + (" por 2+" if abs(d) > 1 else " por 1")


def intervalo(fd):
    J = list(csvs(fd))
    eras = {"2017 a 2020": ("1718", "1819", "1920"), "2020 a 2023": ("2021", "2122", "2223"), "2023 a 2026": ("2324", "2425", "2526"), "2026/27": ("2627",)}
    era = {t: e for e, ts in eras.items() for t in ts}
    print(len(J), "jogos. Gols do 2º tempo: saiu / conta (margem 95%). As duas primeiras épocas a conta nunca viu.\n")
    R = [(era[t], lg, o, x, g[0] - g[1], g[0] + g[1], g[2] + g[3] - g[0] - g[1], mu_ft(45, o)) for t, lg, _, o, x, g in J if t in era]

    def quadro(nome, chave, minimo=150):
        print(nome)
        F = collections.defaultdict(lambda: collections.defaultdict(list))
        for r in R:
            F[chave(r)][r[0]].append((r[6], r[7]))
        for k in sorted(F, key=str):
            print(f"  {k!s:26} " + " | ".join((lambda v: f"{v[0]:.3f} ±{v[1]:.3f} ({len(F[k][e])})")(razao(F[k][e])) if len(F[k][e]) >= minimo else "-" for e in eras))
        print()
    print(" " * 28, " | ".join(eras))
    quadro("TODOS", lambda r: "")
    quadro("chance de Over 2.5 antes do jogo", lambda r: f"{min(.7, max(.35, int(r[2] * 20) / 20)):.0%}+")
    quadro("gols no 1º tempo", lambda r: min(4, r[5]))
    quadro("situação no intervalo", lambda r: situacao(r[4], r[3]))
    quadro("0 x 0 / empate com gols", lambda r: "0x0" if r[5] == 0 else "empate com gols" if r[4] == 0 else "alguém na frente")
    quadro("liga", lambda r: r[1], 200)
    print("Disse -> saiu, mais 1 / 2 / 3 gols no 2º tempo:")
    for e in eras:
        v = [r for r in R if r[0] == e]
        print(f"  {e}: " + " | ".join(f"{fmean(MAIS(n, 45, r[2]) for r in v):.1%} -> {fmean(r[6] >= n for r in v):.1%}" for n in (1, 2, 3)))
    # correções aprendidas numa época, provadas nas outras
    print("\nErro da chance de sair mais 1 (e mais 2) no 2º tempo; correção aprendida em TODAS as outras épocas (menos = melhor; diferença contra a conta de hoje x 10.000)")
    CH = {"nível": lambda r: 0, "nível + situação": lambda r: situacao(r[4], r[3]), "nível + gols no 1º tempo": lambda r: min(4, r[5]), "nível + liga": lambda r: r[1],
          "nível + Over 2.5": lambda r: int(r[2] * 20)}
    for nome, ch in CH.items():
        l = []
        for e in eras:
            F = collections.defaultdict(lambda: [60.0, 60.0])       # puxa para 1 quem tem pouco jogo
            for r in R:
                if r[0] != e:
                    F[ch(r)][0] += r[6]
                    F[ch(r)][1] += r[7]
            for n in (1, 2):
                dif = [perda(po(r[7] * F[ch(r)][0] / F[ch(r)][1], n), r[6] >= n) - perda(po(r[7], n), r[6] >= n) for r in R if r[0] == e]
                m = fmean(dif)
                l.append(f"{m * 1e4:+6.1f} ±{1.96 * (fmean((d - m) ** 2 for d in dif) / len(dif)) ** .5 * 1e4:.1f}")
        print(f"  {nome:26} " + " | ".join(l))


def cruzar(fd, js):
    """Jogos de 2026/27 com odds de antes do jogo e o minuto de cada gol: (data, liga, over 2.5, 1x2, gols da casa, de fora)"""
    from calibrar_futebol import LG, sim
    O, G = collections.defaultdict(list), []
    for _, lg, r, o, x, g in csvs(fd, "2627"):
        d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
        O[lg, g[2], g[3]].append((d, r["HomeTeam"], r["AwayTeam"], o, x))
    for nome, cod in LG.items():
        for a in Path(js).glob(f"{nome}_*.json"):
            for j in json.loads(a.read_text(encoding="utf-8")):
                c, f = j["c"], j["f"]
                if len(c["min_gols"]) != c["gols"] or len(f["min_gols"]) != f["gols"]:
                    continue
                d = datetime.fromisoformat(j["inicio"].replace("Z", "+00:00")).replace(tzinfo=None)
                k = max(((sim(c["time"], y[1]) + sim(f["time"], y[2]), y[3], y[4]) for y in O[cod, c["gols"], f["gols"]] if abs((y[0] - d).total_seconds()) < 36 * 3600), default=(0,), key=lambda z: z[0])
                if k[0] > 1:
                    G.append((d, cod, k[1], k[2], c["min_gols"], f["min_gols"]))
    return sorted(G, key=lambda g: g[0])


def minuto(fd, js):
    G = cruzar(fd, js)
    print(len(G), f"jogos, {G[0][0]:%d/%m} a {G[-1][0]:%d/%m/%Y}")
    novos = [g for g in G if g[0] >= datetime(2026, 12, 21, 12)]
    gol = lambda g, t: sum(m <= t for m in g[4]) - sum(m <= t for m in g[5])
    falta = lambda g, t: sum(m > t for m in g[4] + g[5])
    falta1 = lambda g, t: sum(t < m <= 45 for m in g[4] + g[5])
    FAIXAS = (("20 a 40'", range(20, 41, 5), falta, mu_ft), ("50 a 65'", range(50, 66, 5), falta, mu_ft), ("70 a 80'", range(70, 81, 5), falta, mu_ft), ("1º tempo, 15 a 33'", range(15, 34, 6), falta1, mu_1t))

    def quadro(nome, chave, H):
        print(nome)
        for fx, ts, fal, mu in FAIXAS:
            F = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0]))
            for i, g in enumerate(H):
                for t in ts:
                    v = F[chave(g, t)][i]                # um jogo conta uma vez só na margem
                    v[0] += fal(g, t)
                    v[1] += mu(t, g[2])
            print(f"  {fx}: " + " | ".join(f"{k}: {z[0]:.2f} ±{z[1]:.2f} ({len(F[k])})" for k in sorted(F, key=str) if len(F[k]) >= 40 for z in [razao(F[k].values())]))
        print()
    quadro("TODOS (saiu / conta)", lambda g, t: "todos", G)
    if len(novos) >= 40:
        quadro("JOGOS NOVOS, desde 21/12 (a conta nunca viu)", lambda g, t: "novos", novos)
    quadro("até outubro / novembro em diante", lambda g, t: "até out" if g[0] < datetime(2026, 11, 1) else "nov-dez", G)
    quadro("situação", lambda g, t: situacao(gol(g, t), g[3]), G)
    quadro("gols até ali", lambda g, t: min(3, sum(m <= t for m in g[4] + g[5])), G)
    quadro("Over 2.5 antes do jogo", lambda g, t: "até 50%" if g[2] < .5 else "50 a 60%" if g[2] < .6 else "60%+", G)
    print("Correção aprendida até outubro, provada em novembro e dezembro, e ao contrário: erro de 'sai mais 1' contra a conta de hoje x 10.000")
    corte = datetime(2026, 11, 1)
    for fx, ts, fal, mu in FAIXAS:
        for nome, ch in (("nível", lambda g, t: 0), ("situação", lambda g, t: situacao(gol(g, t), g[3])), ("gols até ali", lambda g, t: min(3, sum(m <= t for m in g[4] + g[5])))):
            l = []
            for lado in (0, 1):
                F = collections.defaultdict(lambda: [40.0, 40.0])
                for g in G:
                    if (g[0] < corte) != bool(lado):
                        for t in ts:
                            v = F[ch(g, t)]
                            v[0] += fal(g, t) / len(ts)
                            v[1] += mu(t, g[2]) / len(ts)
                dif = [fmean(perda(po(mu(t, g[2]) * F[ch(g, t)][0] / F[ch(g, t)][1], 1), fal(g, t) > 0) - perda(po(mu(t, g[2]), 1), fal(g, t) > 0) for t in ts) for g in G if (g[0] < corte) == bool(lado)]
                m = fmean(dif)
                l.append(f"{m * 1e4:+.1f} ±{1.96 * (fmean((d - m) ** 2 for d in dif) / len(dif)) ** .5 * 1e4:.1f}")
            print(f"  {fx:20} {nome:14} {' | '.join(l)}")


def peso(dados, casa):
    from acrescimo_sem_narracao import hash_estavel
    X = [x for n in (1, 2) for x in json.loads((Path(dados) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
    pl = {(x[0], x[1]): x[2] + x[3] for x in X}
    X = [x for x in X if pl.get((x[0], x[1] - 3)) == x[2] + x[3] == pl.get((x[0], x[1] - 1))]       # logo depois do gol a odd do histórico ainda é a antiga
    lg = lambda p: math.log(p / (1 - p))
    PESOS = (0, .1, .2, .3, .4, .5, .6, .7, .8, 1)
    print(f"{casa}: erro da chance x 10.000 contra a casa sozinha (menos = melhor), por peso da nossa conta; ± = 95% por jogo")
    print(f"{'':32}" + " ".join(f"{w:>7.0%}" for w in PESOS))
    for nome, q, de, ate, ks in (("mais 1, 12 a 43'", "g", 12, 43, (0,)), ("mais 1, 48 a 69'", "g", 48, 69, (0,)), ("over limite 2T, 70 a 80'", "g", 70, 80, (0,)), ("mais 2, 12 a 43'", "g", 12, 43, (1,)),
                                 ("mais 2, 48 a 80'", "g", 48, 80, (1,)), ("over limite 1T, 15 a 33'", "g1", 15, 33, (0,)), ("Under, jogo morno, 12 a 80'", "g", 12, 80, (0, 1))):
        J = collections.defaultdict(list)
        for i, t, a, b, o25, ch, sf, od, f, f1 in X:
            if not de <= t <= ate or nome.startswith("Under") and (ch > 2 or abs(a - b) > 1):
                continue
            for k in ks:
                v = od.get(f"{casa}|{q}|{k}")
                if v:
                    u = (1 / v[0]) / (1 / v[0] + 1 / v[1])
                    n = min(.97, max(.03, T1(t, o25) if q == "g1" else MAIS(k + 1, t, o25)))
                    if .1 < u < .9:              # onde há aposta possível
                        J[i].append((lg(n), lg(u), (f1 if q == "g1" else f) > k))
        if len(J) < 60:
            print(f"  {nome:30} só {len(J)} jogos")
            continue
        P = {i: [fmean(perda(1 / (1 + math.exp(-(w * n + (1 - w) * u))), y) - perda(1 / (1 + math.exp(-u)), y) for n, u, y in v) * 1e4 for w in PESOS] for i, v in J.items()}
        M = [fmean(p[z] for p in P.values()) for z in range(len(PESOS))]
        rnd, js = random.Random(7), list(P)
        meio = PESOS.index(.5)
        bs = sorted(fmean(P[rnd.choice(js)][meio] for _ in js) for _ in range(400))
        met = [fmean(p[meio] for i, p in P.items() if int(hash_estavel(i), 16) % 2 == h) for h in (0, 1)]
        n, u, y = (fmean(fmean(z) for z in ([f(a) for a in v] for v in J.values())) for f in (lambda a: 1 / (1 + math.exp(-a[0])), lambda a: 1 / (1 + math.exp(-a[1])), lambda a: a[2]))
        print(f"  {nome:30}" + " ".join(f"{m:+7.1f}" for m in M) + f" | meio a meio {bs[10]:+.0f} a {bs[389]:+.0f}, metades {met[0]:+.0f}/{met[1]:+.0f} | nossa {n:.1%}, casa {u:.1%}, saiu {y:.1%} ({len(J)} jogos)")


def estado(a, b, x):
    """0x0, empate com gols, favorito (50%+) perdendo ou o resto. x = chances de antes do jogo."""
    if a == b:
        return "0x0" if a == 0 else "empate"
    f = 1 if x[0] >= x[2] else -1
    return "favorito perdendo" if max(x[0], x[2]) >= .5 and (a - b) * f < 0 else "outro"


def fator(L, n):
    """multiplicador dos gols esperados que faz a conta acertar a frequência de n gols ou mais. L = [(saiu, mu)]"""
    alvo, a, b = sum(s >= n for s, _ in L), .5, 2.0
    for _ in range(40):
        m = (a + b) / 2
        a, b = (m, b) if sum(po(mu * m, n) for _, mu in L) < alvo else (a, m)
    return a


def correcao(fd, js, dados):
    R = [(t, g[2] + g[3] - g[0] - g[1], mu_ft(45, o), estado(g[0], g[1], x)) for t, _, _, o, x, g in csvs(fd)]
    velho = [r for r in R if r[0] <= "2223"]
    F = {n: fator([r[1:3] for r in velho], n) for n in (1, 2, 3)}
    E = {(n, e): fator([r[1:3] for r in velho if r[3] == e], n) for n in (1, 2, 3) for e in ("0x0", "empate", "favorito perdendo", "outro")}
    print("Aprendido em", len(velho), "jogos de 2017 a 2023 | por quantidade de gols:", {n: round(v, 3) for n, v in F.items()})
    print("   por situação:", {f"{e}, mais {n}": round(v, 3) for (n, e), v in E.items()})
    contas = {"quantidade": lambda mu, n, e: po(mu * F[n], n), "quantidade + situação": lambda mu, n, e: po(mu * E[n, e], n)}

    def provar(nome, L):
        """L = {jogo: [(n, mu, estado, saiu?)]}"""
        for c, f in contas.items():
            dif = [fmean(perda(f(mu, n, e), y) - perda(po(mu, n), y) for n, mu, e, y in v) for v in L.values()]
            m = fmean(dif)
            hoje, nova, saiu = (fmean(fmean(q(*z) for z in v) for v in L.values()) for q in (lambda n, mu, e, y: po(mu, n), lambda n, mu, e, y: f(mu, n, e), lambda n, mu, e, y: y))
            print(f"  {nome:34} {c:22} {m * 1e4:+6.1f} ±{1.96 * (fmean((d - m) ** 2 for d in dif) / len(dif)) ** .5 * 1e4:4.1f} | sem ajuste {hoje:.1%}, com {nova:.1%}, saiu {saiu:.1%} ({len(L)} jogos)")
    print("\nProva em jogos não vistos: erro da chance contra a conta sem ajuste x 10.000 (menos = melhor)")
    for n in (1, 2):
        for nome, ts in (("2023 a 2026", ("2324", "2425", "2526")), ("2026/27", ("2627",))):
            provar(f"intervalo, mais {n}, {nome}", {i: [(n, r[2], r[3], r[1] >= n)] for i, r in enumerate(R) if r[0] in ts})
    G = cruzar(fd, js)
    for n in (1, 2):
        for nome, ts in (("20 a 40'", range(20, 41, 5)), ("50 a 65'", range(50, 66, 5)), ("70 a 80'", range(70, 81, 5))):
            provar(f"2026/27, {nome}, mais {n}", {i: [(n, mu_ft(t, g[2]), estado(sum(m <= t for m in g[4]), sum(m <= t for m in g[5]), g[3]), sum(m > t for m in g[4] + g[5]) >= n) for t in ts] for i, g in enumerate(G)})
    odds(dados, contas)


def odds(dados, contas):
    """As regras de gols do monitor nas odds reais, com a conta de hoje e com as corrigidas. Uma aposta por jogo."""
    from acrescimo_sem_narracao import hash_estavel
    X = [x for n in (1, 2) for x in json.loads((Path(dados) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
    pl = {(x[0], x[1]): x[2] + x[3] for x in X}
    X = [x for x in X if pl.get((x[0], x[1] - 3)) == x[2] + x[3] == pl.get((x[0], x[1] - 1))]
    lg = lambda p: math.log(p / (1 - p))
    print("\nMeio a meio com a casa, odds reais: erro da chance com o ajuste contra a conta sem ajuste x 10.000")
    for casa in ("unibet", "bet365", "pinnacle"):
        for nome, de, ate, k in (("mais 1, 12 a 43'", 12, 43, 0), ("mais 1, 48 a 69'", 48, 69, 0), ("mais 1, 70 a 80'", 70, 80, 0), ("mais 2, 12 a 80'", 12, 80, 1)):
            J = {c: collections.defaultdict(list) for c in contas}
            Q = collections.defaultdict(list)
            for x in X:
                v = x[7].get(f"{casa}|g|{k}")
                u = v and (1 / v[0]) / (1 / v[0] + 1 / v[1])
                if not v or not de <= x[1] <= ate or not .1 < u < .9:
                    continue
                e, mu, y = ("0x0" if x[2] == 0 else "empate") if x[2] == x[3] else "favorito perdendo" if (x[6] or 0) < 0 else "outro", mu_ft(x[1], x[4]), x[8] > k
                m2 = lambda n: 1 / (1 + math.exp(-(lg(min(.97, max(.03, n))) + lg(u)) / 2))
                h = m2(po(mu, k + 1))
                Q[x[0]].append((h, m2(contas["quantidade"](mu, k + 1, e)), y))
                for c, f in contas.items():
                    J[c][x[0]].append(perda(m2(f(mu, k + 1, e)), y) - perda(h, y))
            l = []
            for c in contas:
                dif = [fmean(v) for v in J[c].values()]
                m = fmean(dif)
                l.append(f"{c} {m * 1e4:+.1f} ±{1.96 * (fmean((d - m) ** 2 for d in dif) / len(dif)) ** .5 * 1e4:.1f}")
            print(f"  {casa:9} {nome:17} " + " | ".join(l) + " | sem ajuste {:.1%}, quantidade {:.1%}, saiu {:.1%}".format(*(fmean(fmean(z[i] for z in v) for v in Q.values()) for i in range(3))) + f" ({len(Q)} jogos)")
    mista = lambda n, u: 1 / (1 + math.exp(-(lg(min(.97, max(.03, n))) + lg(u)) / 2))
    print("\nLucro nas odds reais (835 jogos), nossa + casa 3%+: apostas, acerto, unidades, metades | 30 s depois")
    for nome, under, ok in (("Under, jogo morno", 1, lambda x: x[5] <= 2 and abs(x[2] - x[3]) <= 1), ("Over com pressão", 0, lambda x: x[5] >= 4 and abs(x[2] - x[3]) <= 2)):
        for casa in ("unibet", "bet365", "pinnacle"):
            for c, f in {"sem ajuste": lambda mu, n, e: po(mu, n), **contas}.items():
                A, B, feito = [[], []], [], set()
                for x in X:
                    if x[0] in feito or not ok(x):
                        continue
                    e = ("0x0" if x[2] == 0 else "empate") if x[2] == x[3] else "favorito perdendo" if (x[6] or 0) < 0 else "outro"
                    for k in (0, 1):
                        v = x[7].get(f"{casa}|g|{k}")
                        if not v:
                            continue
                        p = mista(f(mu_ft(x[1], x[4]), k + 1, e), (1 / v[0]) / (1 / v[0] + 1 / v[1]))
                        p, o, o3 = (1 - p if under else p), v[under], v[2 + under]
                        if 1.5 <= o <= 3.5 and .03 <= p * o - 1 <= .15:
                            w = (x[8] > k) != bool(under)
                            feito.add(x[0])
                            A[int(hash_estavel(x[0]), 16) % 2].append(o - 1 if w else -1)
                            if o3 and p * o3 >= 1:
                                B.append(o3 - 1 if w else -1)
                            break
                t = A[0] + A[1]
                print(f"  {nome:18} {casa:9} {c:22} {len(t):3} ap, {fmean(z > 0 for z in t) if t else 0:.0%}, {sum(t):+6.1f} un ({sum(A[0]):+.1f}/{sum(A[1]):+.1f}) | {sum(B):+.1f} em {len(B)}")


def shin(odds):
    """A mesma conta de coletor._shin (penaltyblog, que só existe no GitHub), aqui sem a biblioteca."""
    q = [1 / o for o in odds]
    s, a, b = sum(q), 0.0, .4
    f = lambda z: [((z * z + 4 * (1 - z) * x * x / s) ** .5 - z) / (2 * (1 - z)) for x in q]
    for _ in range(30):
        z = (a + b) / 2
        a, b = (z, b) if sum(f(z)) > 1 else (a, z)
    p = f(a)
    return [x / sum(p) for x in p]


def pre(fd):
    eras = {"2017-20": ("1718", "1819", "1920"), "2020-23": ("2021", "2122", "2223"), "2023-26": ("2324", "2425", "2526"), "2026/27": ("2627",)}
    J = [(t, r, g) for t, _, r, _, _, g in csvs(fd)]
    M = {"vencedor": (("PSH", "PSD", "PSA"), ("B365H", "B365D", "B365A")), "gols 2.5": (("P>2.5", "P<2.5"), ("B365>2.5", "B365<2.5"))}
    for merc, (P, B) in M.items():
        S = []
        for t, r, g in J:
            try:
                p, b = [float(r[k]) for k in P], [float(r[k]) for k in B]
            except (KeyError, ValueError, TypeError):
                continue
            if min(p + b) <= 1 or not 1 < sum(1 / x for x in p) < 1.12:
                continue
            j = shin(p)
            z = (0 if g[2] > g[3] else 1 if g[2] == g[3] else 2) if len(p) == 3 else (0 if g[2] + g[3] > 2 else 1)
            soma = sum(1 / x for x in p)
            S += [(t, j[i], 1 / p[i] / soma, b[i], i == z) for i in range(len(p))]
        print(f"\n{merc}: {len(S) // len(P)} jogos. Pinnacle sem a margem: disse -> saiu")
        for nome, i in (("Shin (a do radar)", 1), ("divisão simples", 2)):
            F = collections.defaultdict(list)
            for s in S:
                F[min(8, int(s[i] * 10))].append((s[i], s[4]))
            print(f"  {nome:18} " + " | ".join(f"{fmean(a for a, _ in v):.1%} -> {fmean(b for _, b in v):.1%}" for _, v in sorted(F.items())) + f" | erro {fmean(perda(s[i], s[4]) for s in S):.5f}")
        print("  seguir o valor na bet365 (odd 1,50 a 3,50): por época, apostas, lucro por aposta ± margem")
        for ev in (.01, .02, .03, .05, .08):
            l = []
            for e, ts in eras.items():
                L = [o - 1 if y else -1 for t, p, _, o, y in S if t in ts and 1.5 <= o <= 3.5 and ev <= p * o - 1 <= .15]
                m = fmean(L) if L else 0
                l.append(f"{e}: {len(L):4} ap {m:+.1%} ±{1.96 * (fmean((x - m) ** 2 for x in L) / len(L)) ** .5:.1%}" if len(L) > 20 else f"{e}: {len(L)} ap")
            print(f"    valor {ev:.0%}+: " + " | ".join(l))


if __name__ == "__main__":
    {"intervalo": intervalo, "minuto": minuto, "peso": peso, "correcao": correcao, "pre": pre}[sys.argv[1]](*sys.argv[2:])
