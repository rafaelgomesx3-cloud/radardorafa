"""Nossa odd justa ao vivo no basquete (sem a Pinnacle) contra a da Pinnacle e o resultado real. Só leitura. Uso: python backtest/conta_propria.py [pasta radar-stats/dados]
Margem de erro: jogos completos da base própria (o que faltava fazer, no fim de cada quarto, contra a média de ataque e defesa). Prova: apostas anotadas pelo
monitor (alertas, quase entradas e barradas) com folga_nova; uma por jogo, mercado e seleção. ATENÇÃO: a lista só tem casos em que a Pinnacle via valor."""
import collections
import json
import math
import random
import sys
from pathlib import Path
from statistics import mean, pstdev

R = Path(__file__).resolve().parents[1]
BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else R.parent / "radar-stats" / "dados"
FI = lambda z: 0.5 + 0.5 * math.erf(z / math.sqrt(2))


def margens():
    js = [j for j in json.loads((BASE / "nba" / "jogos_2026-27.json").read_text(encoding="utf-8")) if len(j["c"]["q"]) >= 4]
    fez, levou = collections.defaultdict(list), collections.defaultdict(list)
    for j in js:
        for k, o in ("cf", "fc"):
            fez[j[k]["id"]].append(sum(j[k]["q"][:4]))
            levou[j[k]["id"]].append(sum(j[o]["q"][:4]))
    out = {}
    for n in range(4):
        t, s, d = [], [], []
        for j in js:
            r = []
            for k, o in ("cf", "fc"):
                esp = (mean(fez[j[k]["id"]]) + mean(levou[j[o]["id"]])) / 2 * (4 - n) / 4
                r.append(sum(j[k]["q"][n:]) - esp)
            t += r
            s.append(sum(r))
            d.append(r[0] - r[1])
        out[n] = {"pontos_time": pstdev(t), "totals": pstdev(s), "spreads": pstdev(d)}
    out[4] = {"pontos_time": 1.5, "totals": 2.0, "spreads": 1.5}
    return len(js), out


def sd(M, merc, quartos):
    merc = "spreads" if merc == "h2h" else merc
    a = min(3, int(quartos))
    return M[a][merc] + (M[a + 1][merc] - M[a][merc]) * (min(quartos, 4) - a)


def erro(ps, f):
    return mean(-math.log(max(1e-6, f(p) if p["g"] else 1 - f(p))) for p in ps)


def lucro(ps):
    return sum(p["odd"] - 1 if p["g"] else -1 for p in ps)


def ic(ps, f, n=1500):
    """Intervalo de 95% de uma soma/média, sorteando JOGOS inteiros (apostas do mesmo jogo andam juntas)."""
    g = collections.defaultdict(list)
    for p in ps:
        g[p["evento_id"]].append(p)
    g, rnd = list(g.values()), random.Random(1)
    v = sorted(f([p for j in rnd.choices(g, k=len(g)) for p in j]) for _ in range(n))
    return v[int(n * .025)], v[int(n * .975)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    n, M = margens()
    print(n, "jogos na base; margem de erro por quartos já jogados:", {q: {k: round(v, 1) for k, v in x.items()} for q, x in M.items()})
    vistos, ps = set(), []
    for a in ("planilha_aovivo", "planilha_quase", "planilha_barradas"):
        for p in json.loads((R / "dados" / f"{a}.json").read_text(encoding="utf-8")):
            k = (p["evento_id"], p["mercado"], p["selecao"])
            if p.get("folga_nova") is None or p.get("quartos") is None or p.get("resultado") not in ("ganhou", "perdeu") or p.get("liga") != "NBA" or k in vistos:
                continue
            vistos.add(k)
            s = sd(M, p["mercado"], p["quartos"])
            ps.append(dict(p, g=p["resultado"] == "ganhou", nossa=min(.98, max(.02, FI(p["folga_nova"] / s))), pin=1 / p["odd_justa"], uni=1 / p["odd"] / 1.06))
    print(len(ps), "apostas de", len({p["evento_id"] for p in ps}), "jogos")
    grupos = {"tudo": ps, **{m: [p for p in ps if p["mercado"] == m] for m in ("totals", "pontos_time", "spreads")}}
    for nome, x in grupos.items():
        fs = {"nossa": lambda p: p["nossa"], "Pinnacle": lambda p: p["pin"], "metade": lambda p: (p["nossa"] + p["pin"]) / 2, "Unibet sem margem": lambda p: p["uni"]}
        dif = ic(x, lambda y: erro(y, fs["nossa"]) - erro(y, fs["Pinnacle"]))
        print(f"\n{nome}: {len(x)} | acertou {mean(p['g'] for p in x):.1%} | previa: " + ", ".join(f"{k} {mean(map(f, x)):.1%} (erro {erro(x, f):.4f})" for k, f in fs.items()))
        print(f"   nossa menos Pinnacle: {erro(x, fs['nossa']) - erro(x, fs['Pinnacle']):+.4f}, 95% de {dif[0]:+.4f} a {dif[1]:+.4f} (negativo = a nossa erra menos)")
    print("\nPor faixa da nossa conta:")
    for a, b in ((0, .35), (.35, .45), (.45, .55), (.55, .65), (.65, 1.01)):
        x = [p for p in ps if a <= p["nossa"] < b]
        if x:
            print(f"   {a:.0%} a {b:.0%}: {len(x)} | nossa {mean(p['nossa'] for p in x):.0%}, Pinnacle {mean(p['pin'] for p in x):.0%}, saiu {mean(p['g'] for p in x):.0%}")
    print("\nSe entrasse só pela nossa conta (1 un cada):")
    for corte in (.03, .05, .08, .12, .20):
        x = [p for p in ps if p["nossa"] * p["odd"] - 1 >= corte]
        c = ic(x, lambda y: lucro(y) / max(1, len(y)))
        print(f"   valor {corte:.0%}+: {sum(p['g'] for p in x)}V {sum(not p['g'] for p in x)}D | {lucro(x):+.1f} un | {lucro(x) / len(x):+.1%} por aposta, 95% de {c[0]:+.0%} a {c[1]:+.0%}")
    x = [p for p in ps if p["nossa"] * p["odd"] - 1 < 0]
    print(f"   sem valor pela nossa: {sum(p['g'] for p in x)}V {sum(not p['g'] for p in x)}D | {lucro(x):+.1f} un | {lucro(x) / len(x):+.1%} por aposta")


if __name__ == "__main__":
    main()
