"""A regra programada em 29/12/2026 (antecipar a placa com a odd estimada), rodada no histórico com atraso de 30 e 60 s. Odd vista = a de D s antes x alta esperada;
sem a linha (simulada: 1T sem a fonte), a típica do minuto com 10%+. Entra na odd real 0 s e 30 s depois, só se paga a mínima.
Uso: python backtest/canto_regra_final.py <saidas de ticks_cantos.py>..."""
import json
import sys
from pathlib import Path
from statistics import pstdev

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
import canto_limite as cl  # noqa: E402

R = [r for a in sys.argv[1:] for r in json.load(open(a))]
Z = {0: 0, 30: 2, 60: 3}
tot = {}
for casa in ("unibet", "bet365"):
    for q in ("1T", "FT"):
        x = sorted((r for r in R if r[1] == casa and r[2] == q), key=lambda r: (r[0], r[3]))
        lado = {i: n % 2 for n, i in enumerate(sorted({r[0] for r in x}))}
        for nome, d in (("ANTES, atraso 30 s", 30), ("AGORA, atraso 30 s", 30), ("ANTES, atraso 60 s", 60), ("AGORA, atraso 60 s", 60), ("SEM LINHA, típica", 0)):
            al = {}
            for r in x:
                v = r[7][Z[d]]
                if nome.startswith("AGORA"):
                    v *= 1 + cl.SOBE[q] * d
                piso = 1.05
                if nome.startswith("SEM"):
                    v, piso = (cl.TIPICA.get(r[3] - 1, 0) if q == "1T" else 0), 1.10
                if r[0] not in al and r[5] >= cl.ACR_BOM[q] and max(1.57, piso / r[4]) <= v <= 3.5 and not r[8][Z[d]] and (r[4] * v - 1) <= .25:
                    al[r[0]] = (r[7][0] - 1 if r[6] else -1) if r[7][0] >= max(1.57, 1.05 / r[4]) - .005 else None
            g = [v for v in al.values() if v is not None]
            h = [sum(v or 0 for i, v in al.items() if lado[i] == k) for k in (0, 1)]
            t = tot.setdefault(nome, [0, 0, 0, 0, []])
            t[0] += len(al); t[1] += len(g); t[2] += sum(v > 0 for v in g); t[4] += g
            if al:
                print(f"{casa} {q} {nome}: {len(al)} alertas, {len(g)} pagam ({len(g) / len(al):.0%}), {sum(v > 0 for v in g)}V{sum(v < 0 for v in g)}D {sum(g):+.1f} un, metades {h[0]:+.1f}/{h[1]:+.1f}")
for n, t in tot.items():
    print(f"TOTAL {n}: {t[0]} alertas, {t[1]} pagam, {t[2]}V {sum(t[4]):+.1f} un (±{1.96 * pstdev(t[4]) * len(t[4]) ** .5:.0f}) ROI {sum(t[4]) / len(t[4]):+.0%}")
