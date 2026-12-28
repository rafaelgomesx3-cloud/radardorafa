"""A chance de sair mais 1 escanteio até o fim do tempo (canto_limite.BASE) acerta? Jogos com o minuto de cada escanteio (backtest/dados/cantos_minuto.json).
Confere a tabela do monitor e, para não julgar com os jogos que a criaram, refaz a tabela numa metade e mede na outra. Uso: python backtest/chance_canto_limite.py arquivo"""
import collections
import json
import math
import sys
from pathlib import Path
from statistics import fmean

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import canto_limite as cl  # noqa: E402


MIN = {"1T": (38, 39, 40, 41, 42, 43), "FT": (83, 84, 85, 86, 87, 88)}  # minuto da narração = relógio + 1


def ler(arq):
    """Jogos sem prorrogação: escanteios, chutes e gols por (minuto, acréscimo, lado)."""
    out = []
    for j in sorted(json.load(open(arq, encoding="utf-8")).values(), key=lambda j: j["data"]):
        ev = j.get("ev") or []
        if ev and not any(e[1] > 90 and not e[2] for e in ev) and max(e[1] for e in ev) >= 85:
            out.append(ev)
    return out


def estado(ev, t, m):
    """(sai mais 1?, diferença do placar, quem perde por 1 pressiona mais nos últimos 10 min?)"""
    fim = 45 if t == "1T" else 90
    depois = any(e[0] == "C" and m < e[1] <= fim for e in ev) or any(e[0] == "C" and e[1] == fim and e[2] for e in ev)
    placar = [0, 0]
    for e in ev:
        if e[0] == "G" and e[1] <= m and e[3]:
            placar = e[3]
    d = placar[0] - placar[1]
    pr = collections.Counter(e[3] for e in ev if e[0] in "SC" and m - 10 < e[1] <= m)
    a, b = ("c", "f") if d < 0 else ("f", "c")
    return depois, d, abs(d) == 1 and pr[a] > pr[b]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    G = ler(sys.argv[1])
    print(len(G), "jogos sem prorrogação com o minuto de cada escanteio")
    ep = lambda p, n: 196 * math.sqrt(p * (1 - p) / n)
    for t in ("1T", "FT"):
        print(f"\n{t}: relógio | tabela do monitor | saiu | metade ímpar prevê a par (e vice-versa) | odd mínima para 5% de valor")
        tot = []
        for m in MIN[t]:
            X = [(i, *estado(ev, t, m)) for i, ev in enumerate(G)]
            X = [x for x in X if abs(x[2]) < 3]
            s = fmean(x[1] for x in X)
            a, b = (fmean(x[1] for x in X if x[0] % 2 == k) for k in (0, 1))
            p = cl.BASE[t][m]
            tot.append((p, s))
            print(f"   {m - 1}' | {p:.1%} | {s:.1%} (±{ep(s, len(X)):.1f}) | {a:.1%} / {b:.1%} | {max(1.57, 1.05 / p):.2f}")
        print(f"   média: tabela {fmean(x[0] for x in tot):.1%}, saiu {fmean(x[1] for x in tot):.1%}")
    print("\nQuem perde por 1 pressiona mais (fim do jogo): a tabela soma 5 pontos")
    for m in (84, 86, 88):
        X = [estado(ev, "FT", m) for ev in G]
        s, n = [x[0] for x in X if x[2]], [x[0] for x in X if abs(x[1]) < 3 and not x[2]]
        print(f"   {m - 1}': com {fmean(s):.1%} ({len(s)} jogos, ±{ep(fmean(s), len(s)):.1f}) | sem {fmean(n):.1%} ({len(n)}) | tabela {cl.BASE['FT'][m]:.1%}, com bônus {cl.BASE['FT'][m] + cl.BONUS:.1%}")


if __name__ == "__main__":
    main()
