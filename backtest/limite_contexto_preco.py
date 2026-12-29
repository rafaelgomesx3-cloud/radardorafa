"""A odd justa do over limite precisa mudar por campeonato ou com o favorito perdendo? (pergunta do usuário, 28/12/2026). k = quantas vezes mais gols do que a nossa conta diz.
Uso: python backtest/limite_contexto_preco.py <pasta dados>   (tabela de gols_odd_real.py)"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import aovivo  # noqa: E402
import odd_propria as op  # noqa: E402
from acrescimo_sem_narracao import hash_estavel  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1])
X = [x for n in (1, 2) for x in json.loads((D / f"gols_odd_real_{n}.json").read_text(encoding="utf-8")) if abs(x[2] - x[3]) <= 2]
lado = {i: n % 2 for n, i in enumerate(sorted({x[0] for x in X}, key=hash_estavel))}
liga = {str(j["id"]): f.stem[:-5] for f in Path("C:/Users/USER/projetos/radar-stats/dados/futebol/jogos").glob("*.json") for j in json.loads(f.read_text(encoding="utf-8"))}
sobe = lambda p, k: 1 - (1 - p) ** k


def mostra(rot, v):
    g = defaultdict(list)
    for i, p, y in v:
        g[i].append((p, y))
    if len(g) < 25:
        return print(f"   {rot:38} {len(g)} jogos")
    k = lambda w: max((a / 20 for a in range(10, 41)), key=lambda k: sum(math.log(sobe(p, k) if y else 1 - sobe(p, k)) for _, p, y in w))
    n = len(v)
    e = 1.96 * math.sqrt(sum(sum(y - p for p, y in w) ** 2 for w in g.values())) / n
    print(f"   {rot:38} {len(g):4} jogos | conta {fmean(p for _, p, _ in v):.1%} saiu {fmean(y for *_, y in v):.1%} (±{e:.1%}) | k {k(v):.2f}, metades {k([x for x in v if lado[x[0]] == 0]):.2f} {k([x for x in v if lado[x[0]] == 1]):.2f}")


for nome, de, ate, f, z in (("1º TEMPO 15-33'", 15, 33, aovivo.chance_1t, 9), ("48-69'", 48, 69, lambda t, o: aovivo.chance_mais(1, t, o), 8), ("2º TEMPO 70-80'", 70, 80, lambda t, o: aovivo.chance_mais(1, t, o), 8)):
    Y = [x for x in X if de <= x[1] <= ate]
    t = lambda q: [(x[0], f(x[1], x[4]), x[z] > 0) for x in Y if q(x)]
    print(nome)
    mostra("todos", t(lambda x: True))
    mostra("favorito perdendo", t(lambda x: (x[6] or 0) < 0))
    mostra("favorito empatando", t(lambda x: x[6] == 0))
    mostra("favorito ganhando", t(lambda x: (x[6] or 0) > 0))
    mostra("sem favorito", t(lambda x: x[6] is None))
    for l in sorted({liga.get(x[0]) for x in Y} - {None}):
        mostra(l, t(lambda x: liga.get(x[0]) == l))
    q = "g1" if z == 9 else "g"
    for casa in ("unibet", "bet365", "pinnacle"):
        for k in (1, 1.1, 1.2):
            feito, g = set(), []
            for x in Y:
                v = x[7].get(f"{casa}|{q}|0")
                if v and x[0] not in feito and (x[6] or 0) < 0 and 1.5 <= v[0] <= 3.5 and .03 <= op.mista(sobe(f(x[1], x[4]), k), v[0], v[1]) * v[0] - 1 <= .15:
                    feito.add(x[0])
                    g.append(v[0] - 1 if x[z] > 0 else -1)
            print(f"      favorito perdendo, {casa}, conta x{k}, valor 3%+: {len(g)} ap, {sum(g):+.1f} un")
