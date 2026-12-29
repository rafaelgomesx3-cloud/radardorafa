"""EuroLeague ao vivo: handicap pela NOSSA conta, dos 30 aos 37 min (pedido do usuário, 29/12/2026: alerta de verdade, com consulta inteligente).

O gatilho é a conta: placar + handicap de antes do jogo no tempo que falta, meio a meio com a odd da Unibet. Deu 3% de valor ou mais, alerta. Não depende de a Pinnacle ter
preço nem gasta crédito: em 302 jogos (backtest/el_conta_pinnacle.py) foram 165 apostas e +27,8 un (com a odd de 30 s depois, +11,8 em 120), e a confirmação da Pinnacle não
melhorou a escolha. Fora desses minutos a conta não rende (20-37': +1,1), e o total e os pontos de um time seguem só no modelo atual.

Consultas: o placar vem da lista que o monitor já leu. As odds do jogo só são usadas dos 30 aos 37 min e enquanto não há aposta de resultado nele; se o monitor já as leu
nesta volta, nada sai a mais; se não leu, no máximo 1 leitura por minuto. Antes do envio, a releitura de sempre (sincronia.reconferir).
Desligar: "el_gatilho": false. Resultado: python el_gatilho.py"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import bot
import coletor
import economia
import linha_pre
import linhas_nba
import nba_perfil
import odd_propria
import projecao
import sincronia

SK, NOME, TOT, QM, INI, FIM = "basketball_euroleague", "EuroLeague", 40, 10, 30, 37
LISTA_VALE, LEITURA_CADA = 30, 55       # segundos
_LEU = {}                               # jogo -> relógio da última leitura que este arquivo pediu


def no_minuto(dec):
    return INI - .02 <= dec <= FIM


def projetar(cfg, e, dec, pc, pf):
    """(casa, visitante) no fim do jogo, para o handicap; None sem o perfil ou sem a linha de antes do jogo."""
    casa, fora, resta = e["homeName"], e["awayName"], TOT - dec
    pre, fonte = linha_pre.euroleague(e["id"], casa, fora)
    if pre is None:
        return None
    quartos = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
    perfil = lambda n, adv, lado: sum(f * nba_perfil.esperado_time(n, adv, lado, f"q{i + 1}", liga="euroleague") for i, f in quartos if f > 0)
    try:
        pontos = projecao.nova(cfg, pc, pf, resta, TOT, perfil(casa, fora, "casa"), perfil(fora, casa, "fora"))
    except (TypeError, KeyError):       # time sem jogos na temporada
        return None
    r = pontos and projecao.resultado(cfg, pc, pf, resta, TOT, pre, pontos)
    return (*r, fonte) if r else None


def melhor(cfg, e, dec, of, res):
    """(seleção, odd, chance, valor) do lado com valor no handicap principal da Unibet, ou None."""
    u = (linhas_nba.montar({}, of, e["homeName"], e["awayName"])[1] or {}).get("hcp")
    if not u:
        return None
    p = odd_propria.mista(odd_propria.chance_basquete("hcp", res[0] - res[1], u[0], 4 * dec / TOT, True), u[1], u[2])
    lados = [(f"{e['homeName']} {u[0]:+g}", u[1], p), (f"{e['awayName']} {-u[0]:+g}", u[2], 1 - p)]
    ok = [(s, o, q, q * o - 1) for s, o, q in lados
          if cfg.get("el_gatilho_ev", .03) <= q * o - 1 <= cfg.get("ev_maximo", .15) and cfg.get("aovivo_odd_minima", 1.5) <= o <= cfg.get("odd_maxima", 3.5)]
    return max(ok, key=lambda x: x[3], default=None)


def _odds(e):
    """Odds do jogo: as desta volta, se o monitor já leu; senão, uma leitura por minuto. None = ainda não é a hora."""
    u, t = sincronia.url_jogo(e["id"]), time.monotonic()
    if u not in coletor.LIDAS:
        if t - _LEU.get(e["id"], -1e9) < LEITURA_CADA:
            return None
        _LEU[e["id"]] = t
    return coletor.kambi_ofertas(e, u)


def checar(cfg, evs, avisados, plan):
    """[(aposta, mensagem)] desta volta. evs: lista ao vivo da EuroLeague que o monitor leu; plan: planilha ao vivo."""
    visto = economia._VISTO.get(("real", "euroleague"))
    if not cfg.get("el_gatilho", False) or not visto or time.monotonic() - visto["t"] > LISTA_VALE:
        return []                       # sem placar desta volta, a conta estaria velha
    com = {p["evento_id"] for p in plan if p.get("esporte") == "Basquete" and bot.tipo_basquete(p) == "resultado"}
    out = []
    for x in evs or []:
        try:
            e, ld = x["event"], x.get("liveData") or {}
            clock, placar = ld.get("matchClock") or {}, ld.get("score") or {}
            dec, pc, pf = float(clock["minute"]) + float(clock.get("second") or 0) / 60, int(placar["home"]), int(placar["away"])
        except (KeyError, TypeError, ValueError):
            continue
        if not no_minuto(dec) or str(clock.get("periodId", "")).upper().startswith("OVERTIME") or abs(pc - pf) >= 20 or f"k{e['id']}" in com:
            continue
        try:
            res = projetar(cfg, e, dec, pc, pf)
            of = res and _odds(e)
            m = of and melhor(cfg, e, dec, of, res)
        except Exception as ex:
            print(f"EuroLeague, nossa conta: {type(ex).__name__} {ex}", flush=True)
            continue
        if not m:
            continue
        sel, odd, p, ev = m
        chave = f"nba|{e['id']}|spreads|{sel}|conta"
        if chave in avisados:
            continue
        avisados.append(chave)
        out.append(_alerta(cfg, e, clock, dec, pc, pf, res, sel, odd, p, ev))
    return out


def _alerta(cfg, e, clock, dec, pc, pf, res, sel, odd, p, ev):
    casa, fora, parado = e["homeName"], e["awayName"], clock.get("running") is False
    q = min(int(dec // QM) + 1, 4)
    falta = q * QM - dec
    quando = "fim do Q3" if parado and abs(dec - 30) < .02 else ("falta/tempo técnico · " if parado else "") + f"Q{q} {int(falta)}:{int(falta % 1 * 60):02d}"
    un = .5 if ev < .06 else 1.0 if ev < .10 else 1.5
    stake = un * cfg.get("unidade", 100)
    conta = f"projeção {casa} {res[0]:.0f} x {res[1]:.0f} {fora} ({res[2]})"
    idade = time.monotonic() - economia._VISTO[("real", "euroleague")]["t"]
    linha = {"esporte": "Basquete", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": e["start"], "liga": NOME, "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{casa} x {fora}",
             "casa_time": casa, "fora_time": fora, "tipo": "Handicap", "mercado": "spreads", "selecao": sel, "casa": coletor.casa_ao_vivo(True), "odd": round(odd, 3), "odd_justa": round(1 / p, 3),
             "ev": round(ev, 4), "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": quando, "placar_alerta": f"{pc} x {pf}", "idade_justa": round(idade), "momento": conta,
             "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, "quartos": round(dec / QM, 2), "conta_el": True}
    return linha, [("", False), (f"🔴 🏀 Handicap · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · {'⏸️ ' if parado else ''}{quando}", False),
                   (f"➡️ {sel} @ {odd:.2f} · mín {1 / p * (1 + cfg.get('el_gatilho_ev', .03)):.2f}", True), (f"EV {ev * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                   (f"📌 {conta}. Preço justo pela nossa conta, sem a Pinnacle", False)]


def resumo(plan):
    from sombra_nba import _linha
    ps = [p for p in plan if p.get("sport_key") == SK and p["mercado"] == "spreads"]
    return "\n".join(["EuroLeague ao vivo, handicap", _linha("nossa conta, 30-37 min", [p for p in ps if p.get("conta_el")]), _linha("contra a Pinnacle", [p for p in ps if not p.get("conta_el")])])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo(json.loads((Path(__file__).resolve().parent / "dados" / "planilha_aovivo.json").read_text(encoding="utf-8"))))
