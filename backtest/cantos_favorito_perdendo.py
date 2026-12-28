"""Favorito perdendo por 1 ou 2 e os escanteios: ele bate mais daí até o fim? E o canto limite (mais 1 no fim do tempo) sai mais?
Uso: python backtest/cantos_favorito_perdendo.py <cantos_minuto.json> <pasta football-data> <radar-stats/dados/futebol/jogos>
O placar vem da base própria: na narração, parte dos gols veio sem ele."""
import collections
import csv
import io
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parent))
from calibrar_futebol import LG, sim


def odds(pasta):
    O = collections.defaultdict(list)
    for lg, cod in LG.items():
        for f in Path(pasta).glob(f"2[56]2[67]_{cod}.csv"):
            for r in csv.DictReader(io.StringIO(f.read_bytes().decode("utf-8-sig", "replace"))):
                try:
                    d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y")
                    o = next(tuple(float(r[p + k]) for k in "HDA") for p in ("PS", "Avg", "B365") if all(r.get(p + k) for k in "HDA"))
                    O[lg, int(r["FTHG"]), int(r["FTAG"])].append((d, r["HomeTeam"], r["AwayTeam"], o))
                except (StopIteration, KeyError, ValueError):
                    pass
    return O


def jogos(arq, pasta, base):
    O, G, sem = odds(pasta), [], 0
    B = {str(x["id"]): x for f in Path(base).glob("*.json") for x in json.loads(f.read_text(encoding="utf-8"))}
    for i, j in json.load(open(arq, encoding="utf-8")).items():
        b = B.get(i)
        if not b or any(len(b[q]["min_gols"]) != b[q]["gols"] for q in "cf"):
            continue
        ev, lg = j.get("ev") or [], j["lg"].split("/")[1]
        if lg not in LG or not ev or max(e[1] for e in ev) < 85 or any(e[1] > 90 and not e[2] for e in ev):
            continue
        lados = {e[3] for e in ev if e[0] == "C"}            # chute que vira gol vem sem o time: só o escanteio precisa do lado
        if None in lados:
            falta = {"c", "f"} - {e[3] for e in ev if e[0] in "SC"}
            if len(falta) != 1:
                sem += 1
                continue
            outro = falta.pop()                              # um dos nomes não casou em lance nenhum: os sem lado são dele
            ev = [[*e[:3], outro if e[0] == "C" and e[3] is None else e[3]] for e in ev]
        c, f = j["jogo"].split(" x ", 1)
        d = datetime.fromisoformat(j["data"].replace("Z", "+00:00")).replace(tzinfo=None)
        k = max(((sim(c, o[1]) + sim(f, o[2]), o[3]) for o in O[lg, *j["fim"]] if abs((o[0] - d).total_seconds()) < 36 * 3600), default=(0, 0))
        if k[0] > 1:
            G.append((ev, k[1], b["c"]["min_gols"], b["f"]["min_gols"]))
    return G, sem


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    G, sem = jogos(*sys.argv[1:4])
    print(len(G), "jogos com odds e escanteio minuto a minuto;", sem, "fora por lado desconhecido")
    R = []
    for i, (ev, o, gc, gf) in enumerate(G):
        fav, odd = ("c", o[0]) if o[0] <= o[2] else ("f", o[2])
        for t in (30, 45, 55, 60, 65, 70, 75, 82, 85):
            d = (sum(m <= t for m in gc) - sum(m <= t for m in gf)) * (1 if fav == "c" else -1)
            dep = [e for e in ev if e[0] == "C" and e[1] > t]
            pr = sum(e[0] == "S" and e[3] == fav and t - 10 < e[1] <= t for e in ev)
            R.append((i, t, odd, d, sum(e[3] == fav for e in dep), len(dep), pr))

    def linha(n, v, k, base):
        if len({r[0] for r in v}) < 25:
            return
        s = collections.defaultdict(list)
        for r in v:
            s[r[0]].append(r[k] - base[r[1]])
        m, b = fmean(r[k] for r in v), fmean(base[r[1]] for r in v)
        e = 1.96 * math.sqrt(sum(sum(x) ** 2 for x in s.values())) / len(v)
        print(f"  {n:44}{len(s):4} jogos | {m:.2f} (média do favorito no mesmo minuto {b:.2f}) | {100 * (m / b - 1):+.0f}% ±{100 * e / b:.0f}%")
    for nome, teto in (("favorito até 1.80", 1.8), ("super favorito até 1.50", 1.5)):
        v = [r for r in R if r[2] <= teto and 45 <= r[1] <= 75]
        for k, q in ((4, "ESCANTEIOS DO FAVORITO daí até o fim"), (5, "ESCANTEIOS DO JOGO daí até o fim")):
            base = {t: fmean(r[k] for r in v if r[1] == t) for t in {r[1] for r in v}}
            print(f"\n{nome}, 45 a 75': {q}")
            linha("perdendo por 1", [r for r in v if r[3] == -1], k, base)
            linha("perdendo por 2", [r for r in v if r[3] == -2], k, base)
            linha("perdendo por 1-2 e 3+ chutes dele em 10 min", [r for r in v if r[3] in (-1, -2) and r[6] >= 3], k, base)
            linha("empatando", [r for r in v if r[3] == 0], k, base)
            linha("ganhando", [r for r in v if r[3] > 0], k, base)
    print("\nCANTO LIMITE: sai mais 1 escanteio (de qualquer time) até o fim do jogo")
    for t in (82, 85):
        for n, f in (("favorito até 1.80 perdendo por 1-2", lambda r: r[2] <= 1.8 and r[3] in (-1, -2)), ("favorito até 2.00 perdendo por 1-2", lambda r: r[2] <= 2 and r[3] in (-1, -2)),
                     ("azarão perdendo por 1-2", lambda r: r[2] <= 1.8 and r[3] in (1, 2)), ("empate", lambda r: r[3] == 0), ("todos até 2 gols", lambda r: abs(r[3]) <= 2)):
            v = [r for r in R if r[1] == t and f(r)]
            if len(v) >= 20:
                p = fmean(r[5] > 0 for r in v)
                print(f"  depois dos {t}': {n:36}{len(v):4} jogos | {p:.0%} (±{196 * math.sqrt(p * (1 - p) / len(v)):.0f})")


if __name__ == "__main__":
    main()
