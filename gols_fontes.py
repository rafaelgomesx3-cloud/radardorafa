"""Quem mostra o gol primeiro, a SportsAPI ou a Unibet? Só anota (pedido do usuário, 27/12/2026): não consulta nada e não mexe em alerta.

Usa as leituras que fonte_stats já faz. Por gol: a hora em que cada uma mostrou o total pela primeira vez e o intervalo desde a leitura anterior dela
("folga"), porque a Unibet é lida a cada volta e a SportsAPI a cada ~28 s: diferença menor que a folga é empate.
  dif = SportsAPI menos Unibet, em segundos (negativo = a SportsAPI viu antes).
Total que diminui (gol anulado ou corrigido) também é anotado, com a fonte e quanto tempo o gol ficou no ar.

  python gols_fontes.py     # resumo do que foi anotado"""
import json
import statistics
from datetime import datetime
from pathlib import Path

import coletor

ARQ = Path(__file__).parent / "dados" / "gols_fontes.json"
FONTES = ("api", "unibet")
_JOGOS = {}
_NOVOS = []


def _anotar(g, tipo, **k):
    _NOVOS.append({"quando": f"{datetime.now(coletor.TZ_BR):%Y-%m-%d %H:%M:%S}", "tipo": tipo, "jogo": g["nome"], "evento_id": g["id"], **k})


def ver(ev, fonte, total, minuto, t):
    """Uma leitura do total de gols. t: time.monotonic() de quando a resposta chegou."""
    g = _JOGOS.setdefault(str(ev["id"]), {"id": ev["id"], "nome": f"{ev['homeName']} x {ev['awayName']}", "n": {}, "t": {}, "viu": {}, "feito": set()})
    if total is None and fonte == "api" and fonte not in g["n"] and g["n"].get("unibet") == 0:
        total = 0                                 # ficha ainda sem lances e a Unibet em 0 x 0: parte do zero
    if total is None:
        return
    antes, folga = g["n"].get(fonte), t - g["t"].get(fonte, t)
    if folga < 0:
        return
    g["n"][fonte], g["t"][fonte] = total, t
    if antes is None or total == antes:
        return                                    # 1ª leitura: gol de antes de o radar chegar não conta
    if total < antes:
        for n in range(total + 1, antes + 1):
            v = g["viu"].pop((fonte, n), None)
            _anotar(g, "voltou atrás", fonte=fonte, gol=n, minuto=minuto, no_ar=round(t - v["t"]) if v else None)
            if all((f, n) not in g["viu"] for f in FONTES):
                g["feito"].discard(n)             # sumiu das duas: o próximo gol com este número é outro
        return
    for n in range(antes + 1, total + 1):
        g["viu"][(fonte, n)] = {"t": t, "folga": round(folga), "minuto": minuto}
        a, u = (g["viu"].get((f, n)) for f in FONTES)
        if a and u and n not in g["feito"]:
            g["feito"].add(n)
            _anotar(g, "gol", gol=n, minuto=min(a["minuto"], u["minuto"]), dif=round(a["t"] - u["t"]), folga_api=a["folga"], folga_unibet=u["folga"])


def gravar():
    if not _NOVOS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = []
    ARQ.write_text(json.dumps((d + _NOVOS)[-3000:], ensure_ascii=False, indent=1), encoding="utf-8")
    _NOVOS.clear()


def resumo(d):
    gols, volta = [x for x in d if x["tipo"] == "gol"], [x for x in d if x["tipo"] == "voltou atrás"]
    if not gols:
        return ["nenhum gol medido ainda"]
    difs = sorted(x["dif"] for x in gols)
    antes = sum(x["dif"] < -x["folga_unibet"] for x in gols)
    depois = sum(x["dif"] > x["folga_api"] for x in gols)
    return [f"{len(gols)} gols | SportsAPI menos Unibet: meio {statistics.median(difs):+.0f} s, de {difs[0]:+d} a {difs[-1]:+d} s",
            f"SportsAPI antes: {antes} | Unibet antes: {depois} | empate (dentro da folga das leituras): {len(gols) - antes - depois}",
            "voltaram atrás: " + ", ".join(f"{f} {sum(x['fonte'] == f for x in volta)}" for f in FONTES)]


if __name__ == "__main__":
    print(*resumo(json.loads(ARQ.read_text(encoding="utf-8")) if ARQ.exists() else []), sep="\n")
