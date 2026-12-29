"""Canto limite: quantos ticks a odd anda durante o atraso da fonte, para cima (o tempo passa sem canto) ou some (saiu canto)? Unibet e bet365, jogos encerrados
(usuário, 29/12/2026). A odd vista é a de D segundos antes; a pessoa entra com a de agora, só se ela paga a mínima (a maior entre 1,57 e 1,05/chance).
Uso: python backtest/ticks_cantos.py <pasta dados> <jogos> <parte 1|2> <saida.json>   |   python backtest/ticks_cantos.py medir <saida.json>..."""
import json
import sys
from pathlib import Path
from statistics import fmean, median, pstdev

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
sys.stdout.reconfigure(encoding="utf-8")
DS = (0, 15, 30, 60, 90, 120)
if sys.argv[1] != "medir":
    import cantos_odd_real as co
    D, n = Path(sys.argv[1]), sys.argv[3]
    G = {g["id"]: g for g in co.carregar([str(D / "historico" / f"parte{n}.json.gz")], str(D / "cantos_minuto.json"), sys.argv[2])[0]}
    out = []
    for r in json.load(open(D / f"cantos_regra_{n}.json")):
        i, casa, _, q, t, p, acr = r[:7]
        g = G.get(i)
        if casa == "pinnacle" or not g:
            continue
        T, k = co.real(g, q, t), "c1" if q == "1T" else "c"
        c = sum(m <= t for m, _ in g["C"])
        s = g["odds"][casa].get(f"{k}|{c + .5}|over")
        antes = g["odds"][casa].get(f"{k}|{c - .5}|over") or [[0, 0]]
        out.append([i, casa, q, t, p, acr, r[14], [co.preco(s, T - d) or 0 for d in DS], [bool(co.preco(antes, T - d)) for d in DS]])
    json.dump(out, open(sys.argv[4], "w"))
    sys.exit(print(n, len(G), "jogos", len(out), "linhas"))
R = [r for a in sys.argv[2:] for r in json.load(open(a))]
ACR = {"1T": 3, "FT": 5}
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        x = sorted((r for r in R if r[1] == casa and r[2] == q), key=lambda r: (r[0], r[3]))
        ids = sorted({r[0] for r in x})
        lado = {i: n % 2 for n, i in enumerate(ids)}
        print(f"\n{casa} {'1º TEMPO (39-43)' if q == '1T' else 'FIM (84-88)'}: {len(ids)} jogos")
        for z, d in enumerate(DS):
            tk = [100 * (r[7][0] - r[7][z]) for r in x if r[7][z] and r[7][0] and not r[8][z]]
            canto = sum(r[8][z] for r in x) / len(x)
            sem = sum(not r[7][z] and not r[8][z] for r in x) / len(x)
            al = {}
            for r in x:
                m = max(1.57, 1.05 / r[4])
                if r[0] not in al and r[5] >= ACR[q] and m <= r[7][z] <= 3.5 and not r[8][z]:
                    al[r[0]] = (r[7][0] - 1 if r[6] else -1) if r[7][0] >= m - .005 else None
            g = [v for v in al.values() if v is not None]
            h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
            print(f"  {d:3} s: ticks típicos {median(map(abs, tk)):.0f}, média {fmean(tk):+.1f}, subiu {sum(t > 0 for t in tk) / len(tk):.0%} caiu {sum(t < 0 for t in tk) / len(tk):.0%} | saiu canto nesse tempo {canto:.0%}, fechada {sem:.0%}"
                  f" | {len(al)} alertas, ainda paga {len(g) / max(1, len(al)):.0%}, {sum(v > 0 for v in g)}V{sum(v < 0 for v in g)}D {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5 if len(g) > 1 else 0:.0f}) metades {h[0]:+.1f}/{h[1]:+.1f}")
print("\n--- SOMANDO OS TICKS ESPERADOS à odd velha (alta média da outra metade dos jogos, por casa, tempo e atraso)")
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        x = sorted((r for r in R if r[1] == casa and r[2] == q), key=lambda r: (r[0], r[3]))
        lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in x}))}
        for z, d in enumerate(DS[1:5], 1):
            sobe = [median(r[7][0] / r[7][z] for r in x if r[7][z] and r[7][0] and not r[8][z] and lado[r[0]] != k) for k in (0, 1)]
            for nome, f in (("real, sem atraso", None), ("odd velha", (1, 1)), ("com os ticks", sobe)):
                al = {}
                for r in x:
                    m = max(1.57, 1.05 / r[4])
                    v = r[7][0] if f is None else r[7][z] * f[lado[r[0]]] if not r[8][z] else 0
                    if r[0] not in al and r[5] >= ACR[q] and m <= v <= 3.5:
                        al[r[0]] = (r[7][0] - 1 if r[6] else -1) if r[7][0] >= m - .005 else None
                g = [v for v in al.values() if v is not None]
                h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
                print(f"{casa} {q} {d} s {nome:17}: {len(al):3} alertas, {len(g):3} ainda pagam ({len(g) / max(1, len(al)):.0%}), {sum(v > 0 for v in g)}V{sum(v < 0 for v in g)}D {sum(g):+.1f} un (±{1.96 * pstdev(g) * len(g) ** .5:.0f}) metades {h[0]:+.1f}/{h[1]:+.1f}" + (f" | alta {sobe[0] - 1:+.1%}/{sobe[1] - 1:+.1%}" if f is sobe else ""))
