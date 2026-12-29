"""EuroLeague: a nossa conta é o GATILHO e 1 crédito grátis da The Odds API busca o preço da Pinnacle naquele minuto (ideia do usuário, 29/12/2026). SÓ ANOTA.

O crédito vai só para o handicap: a The Odds API quase nunca trouxe a linha de pontos de um time (21/12), que fica anotada sem consulta.
Dispara dos 30 aos 37 min quando a mistura nossa+Unibet dá valor na odd da Unibet, que já é lida de graça: handicap e Over de um time, 1 vez por jogo e mercado
(no handicap, 1 crédito a cada 2 jogos, em média). Medido em 302 jogos (backtest/el_gatilho.py), gatilho de 3%: no handicap a Pinnacle NÃO ajuda a escolher (confirma: 38 apostas +1,5 un;
nega: 79 com +14,3); nos pontos de um time ajuda (confirma: 59 com +12,0; nega: 121 com -4,5). Poucos jogos: por isso só anota.
Créditos: os mesmos das confirmações ao vivo, até el_gatilho_dia por dia, para não tirar os da NBA. Desligar: "el_gatilho": false. Resumo: python el_gatilho.py"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import bot
import confirmar
import linhas_nba
import odd_propria

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_el_gatilho.json"
SK, INI, FIM = "basketball_euroleague", 30, 37


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def candidatas(cfg, e, dec, placar, of, pontos, resultado):
    """Apostas com valor pela nossa conta neste minuto, a melhor de cada mercado."""
    if not INI - .02 <= dec <= FIM:
        return []
    casa, fora, out = e["homeName"], e["awayName"], []
    _, uni, _ = linhas_nba.montar({}, of, casa, fora)
    q = 4 * dec / 40

    def por(merc, tipo, chance, odd, rotulo):
        ev = chance * odd - 1
        if cfg.get("el_gatilho_ev", .03) <= ev <= cfg.get("ev_maximo", .15) and 1.5 <= odd <= 3.5:
            out.append({"inicio": e["start"], "esporte": "Basquete", "liga": "EuroLeague", "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{casa} x {fora}", "casa_time": casa, "fora_time": fora,
                        "tipo": tipo, "mercado": merc, "selecao": rotulo, "odd": odd, "odd_justa": round(1 / chance, 3), "ev": round(ev, 4), "minuto": round(dec, 1), "placar_alerta": f"{placar[0]} x {placar[1]}",
                        "stake": 0.0, "resultado": "pendente"})
    if resultado and (u := (uni or {}).get("hcp")):
        p = odd_propria.mista(odd_propria.chance_basquete("hcp", resultado[0] - resultado[1], u[0], q, True), u[1], u[2])
        por("spreads", "Handicap", p, u[1], f"{casa} {u[0]:+g}")
        por("spreads", "Handicap", 1 - p, u[2], f"{fora} {-u[0]:+g}")
    for i, (lado, nome) in enumerate((("home", casa), ("away", fora))):
        u = linhas_nba._principal(((of or {}).get("parciais") or {}).get((0, lado)), "Over", "Under")
        if pontos and u:
            por("pontos_time", "Pontos do time", odd_propria.mista(odd_propria.chance_basquete("time", pontos[i], u[0], q, True), u[1], u[2]), u[1], f"{nome} Over {u[0]:g}")
    melhor = {}
    for p in sorted(out, key=lambda p: -p["ev"]):
        melhor.setdefault(p["mercado"], p)
    return list(melhor.values())


def _pinnacle(cfg, p):
    """O que a Pinnacle diz da aposta agora: 1 crédito. Anota em p."""
    t, merc = time.monotonic(), confirmar.merc_de(p)
    if not merc:
        p["pinnacle"] = "não consultada"
        return
    if not cfg.get("api_key") or t < confirmar._PAUSA["ate"]:
        p["pinnacle"] = "sem crédito"
        return
    try:
        uso = confirmar._uso()
        meus = uso.get("el_gatilho", 0)
        if uso["usadas"] >= confirmar.tetos(cfg, uso)[0] or meus >= cfg.get("el_gatilho_dia", 6):
            p["pinnacle"] = "sem crédito"
            return
        ev = confirmar.evento_api(cfg, p, t)
        if not ev:
            p["pinnacle"] = "jogo fora da The Odds API"
            return
        d, _, _ = bot._get(f"/sports/{SK}/events/{ev['id']}/odds", {"apiKey": cfg["api_key"], "bookmakers": "pinnacle", "markets": merc, "oddsFormat": "decimal"})
    except Exception as ex:                      # nunca imprime a URL: ela leva a chave
        cod = getattr(ex, "code", "")
        if cod in (401, 429):
            confirmar._PAUSA["ate"] = t + 3600
        p["pinnacle"] = f"falhou: {type(ex).__name__} {cod}".strip()
        return
    uso["usadas"] += 1
    uso["el_gatilho"] = meus + 1
    confirmar.ARQ.write_text(json.dumps(uso, ensure_ascii=False, indent=1), encoding="utf-8")
    r = confirmar.chance_justa(p, d, datetime.now(timezone.utc))
    if not r:
        p["pinnacle"] = "sem a linha"
        return
    ev = r[0] * p["odd"] - 1
    p.update(ev_pinnacle=round(ev, 4), idade_pinnacle=round(r[1]), pinnacle="preço velho" if r[1] > cfg.get("aovivo_idade_max_seg", 60) else "confirma" if ev >= .03 else "valor de 0 a 3%" if ev >= 0 else "nega")


def olhar(cfg, e, dec, placar, of, pontos, resultado):
    """Chamada a cada leitura de um jogo da EuroLeague. Devolve quantas anotou; um erro aqui nunca atrapalha o monitor."""
    if not cfg.get("el_gatilho", False):
        return 0
    try:
        novas = candidatas(cfg, e, dec, placar, of, pontos, resultado)
        if not novas:
            return 0
        plan = ler()
        feitas = {(p["evento_id"], p["mercado"]) for p in plan}
        novas = [p for p in novas if (p["evento_id"], p["mercado"]) not in feitas]
        for p in novas:
            p["detectada"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            _pinnacle(cfg, p)
            print(f"EuroLeague, gatilho (só anota): {p['jogo']} {p['selecao']} @ {p['odd']} | nossa conta {p['ev']:.1%} | Pinnacle: {p['pinnacle']}", flush=True)
        if novas:
            ARQ.parent.mkdir(exist_ok=True)
            ARQ.write_text(json.dumps(plan + novas, ensure_ascii=False, indent=1), encoding="utf-8")
        return len(novas)
    except Exception as ex:
        print(f"EuroLeague, gatilho: {type(ex).__name__} {ex}", flush=True)
        return 0


def resumo(plan=None):
    from sombra_nba import _linha
    plan = ler() if plan is None else plan
    if not plan:
        return "Gatilho da EuroLeague: nada anotado ainda"
    out = ["Gatilho da EuroLeague (só anota)"]
    for m, nome in (("spreads", "handicap"), ("pontos_time", "pontos de um time")):
        ps = [p for p in plan if p["mercado"] == m]
        out.append(_linha(nome, ps))
        out += [_linha(f"  Pinnacle: {k}"[:24], [p for p in ps if p["pinnacle"] == k]) for k in sorted({p["pinnacle"] for p in ps})]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
