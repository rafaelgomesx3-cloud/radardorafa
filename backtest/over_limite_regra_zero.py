"""Over limite do 2º tempo (70 a 80'): alerta de hoje (método, odd até 12% abaixo da mínima) x REGRA DOS 0% (só valor de 0% ou mais). Usuário, 02/01/2027: "deixa como está e anota a
regra dos 0% e me diga a diferença de alertas que deixariam de sair". Nada muda no robô: o valor (ev) de cada alerta já fica na planilha.
1) alertas reais; 2) simulação nas odds gravadas (gols_odd_real), 1 por jogo, 4+ chutes em 10 min. Não simula: 2+ no gol, expulsão, favorito perdendo, 4 abertos em 45 min.
Uso: python backtest/over_limite_regra_zero.py <pasta dados do backtest>"""
import json, sys
from pathlib import Path
from statistics import pstdev
A = Path(__file__).resolve().parent
sys.path[:0] = [str(A.parent), str(A)]
import aovivo
import odd_propria as op
sys.stdout.reconfigure(encoding="utf-8")
CFG = json.loads((A.parent / "config.json").read_text(encoding="utf-8"))


def conta(nome, r):
    """r = [(odd, ganhou)]"""
    g = [o - 1 if w else -1 for o, w in r]
    m = f" {100*sum(g)/len(g):+.1f}% ±{196*pstdev(g)/len(g)**.5:.0f}" if len(g) > 1 else ""
    print(f"  {nome:30} {len(g):4} alertas | {sum(w for _, w in r)}V {sum(not w for _, w in r)}D | {sum(g):+.1f} un{m}")


P = [p for p in json.loads((A.parent / "dados/planilha_aovivo.json").read_text(encoding="utf-8")) if p.get("limite_metodo")]
print("ALERTAS REAIS do método")
for p in P:
    print(f"  {p['detectada'][:10]} {p['jogo']} {p['selecao']} @{p['odd']} {p['minuto']}' valor {100*p['ev']:+.1f}% {p['resultado']} | regra dos 0%: {'SAI' if p['ev'] >= 0 else 'não sai'}")
F = [p for p in P if p["resultado"] in ("ganhou", "perdeu")]
conta("hoje", [(p["odd"], p["resultado"] == "ganhou") for p in F]); conta("com a regra dos 0%", [(p["odd"], p["resultado"] == "ganhou") for p in F if p["ev"] >= 0])
X = [x for n in (1, 2) for x in json.loads((Path(sys.argv[1]) / f"gols_odd_real_{n}.json").read_text(encoding="utf-8"))]
pl = {(x[0], x[1]): x[2] + x[3] for x in X}
X = sorted((x for x in X if 70 <= x[1] <= 80 and abs(x[2] - x[3]) <= 2 and x[5] >= 4 and all(pl.get((x[0], x[1] - d)) == x[2] + x[3] for d in (1, 3))), key=lambda x: x[1])
for casa in ("bet365", "unibet", "pinnacle"):
    hoje, zero = {}, {}
    for x in X:
        v = x[7].get(f"{casa}|g|0")
        if not v:
            continue
        p = aovivo.chance_mais(1, x[1], x[4])
        minima = max(1.5, aovivo.odd_de_entrada(p, CFG["odd_propria_ev"]))
        ev = op.mista(p, v[0], v[1]) * v[0] - 1
        if not max(1.5, minima * (1 - CFG.get("janela_folga", .12))) <= v[0] <= min(3.5, minima * 1.12) or ev > .15:
            continue
        hoje.setdefault(x[0], (v[0], x[8] >= 1))
        if ev >= 0:
            zero.setdefault(x[0], (v[0], x[8] >= 1))
    print(f"\nODDS GRAVADAS, {casa}: {len({x[0] for x in X if x[7].get(casa + '|g|0')})} jogos com 4+ chutes")
    conta("hoje", list(hoje.values())); conta("com a regra dos 0%", list(zero.values())); conta("deixariam de sair", [v for i, v in hoje.items() if i not in zero])
