"""Monitor ao vivo da NBA (grátis): odd da Kambi/Unibet contra o preço justo da Pinnacle ao vivo,
filtrado pela leitura do jogo (regras do "trader de basquete ao vivo"):
- só entra com amostra mínima (>= 6 min jogados) e longe do fim (>= 2 min restantes), nunca na prorrogação;
- sem entrada em garbage time (4º quarto com diferença >= 20);
- pontos (jogo e time): a projeção tem que concordar com a aposta. Desde 26/12/2026 = pontos já feitos + perfil da temporada no tempo que falta
  (projecao.py; antes, metade do que falta era ritmo do jogo e exagerava em começo quente ou frio; config projecao_nova_pontos);
- vencedor/handicap: a projeção da diferença final tem que cobrir a aposta. Desde 26/12/2026 = placar de agora + handicap pré-jogo
  no tempo que falta (projecao.py; na EuroLeague, linha_pre.py; config projecao_nova_resultado); e não entra contra um "run" forte e recente (>= 10 pontos de diferença nos últimos 3 min);
- Pinnacle e Kambi precisam concordar (senão é preço velho, não valor);
- stake fixa em unidades (0,5 / 1 / 1,5 un conforme o EV), no máximo 2 entradas por jogo.
"""
import json
from datetime import datetime, timezone
from functools import partial

import analista
import acompanhar
import agenda
import barradas
import bot
import coletor
import contexto
import nba_perfil
import odd_propria
import linhas_nba
import odd_alta
import fonte_nba
import linha_pre
import projecao as proj_sombra
import revisao
import economia
import espn
import sincronia
import sombra_espn
import sem_preco
import el_vivo
import turno

LIGA_PIN = 487
KAMBI_NBA = f"{coletor.KAMBI}/listView/basketball/nba/all/all/in-play.json?lang=en_GB&market=GB&useCombined=true"
LIGAS_AV = {  # liga -> (id Pinnacle, listView Kambi ao vivo, minutos por quarto, nome, sport_key)
    "nba": (487, KAMBI_NBA, 12, "NBA", "basketball_nba"),
    "euroleague": (382, f"{coletor.KAMBI}/listView/basketball/euroleague/all/all/in-play.json?lang=en_GB&market=GB&useCombined=true",
                   10, "EuroLeague", "basketball_euroleague"),
}
ESPN_ID = {}   # evento Kambi -> id ESPN (ou None)
from pathlib import Path
PLAN_QUASE = Path(__file__).resolve().parent / "dados" / "planilha_quase.json"  # EV+ barradas por UM filtro (não vão ao Telegram)


FILTRO_EL_TIME = "EuroLeague: pontos de um time só anotado"  # -7,5 un em 302 jogos (backtest/el_over_under.py; ok do usuário em 29/12/2026)
FILTRO_JANELA = "pontos de um time: só Over, fora da janela de minutos"


def dentro(cfg, chave, liga, dec):
    """True/False se o minuto está na faixa da config; None quando a regra não vale (EuroLeague ou desligada com null)."""
    j = cfg.get(chave)
    return None if liga != "nba" or not j else j[0] - .02 <= dec <= j[1]


def fora_da_janela(cfg, liga, dec, merc, lado):
    """Pontos de um time na NBA: só o Over, na janela nba_time_over. Contra a Pinnacle ao vivo, dos 36 aos 44 min: dos 24 aos 35 não deu lucro e tomava a vaga do
    total de pontos (742 jogos com odd real, backtest/nba_ajustes_atual.py; ok do usuário em 29/12/2026). Pela nossa conta (sem a odd da casa) também dos 36 aos 44, desde 31/12/2026. O resto é só anotado."""
    d = dentro(cfg, "nba_time_over", liga, dec)
    return merc == "pontos_time" and d is not None and not (d and lado == "Over")


FILTRO_NBA = "NBA, fora do filtro"


def fora_do_filtro(cfg, liga, dec, merc, lado, hcp=0, dif=0, pre=None):
    """FILTRO DE QUALIDADE da NBA, só no modelo novo (pedido do usuário, 29/12/2026; a calibragem não mudou). Só cabe 1 aposta de pontos e 1 de resultado
    por jogo, e a que sai cedo toma a vaga da boa. Total: Over desde os 24 min, Under desde os 36. Handicap: quem dá pontos, ou a zebra que está perdendo.
    dif = placar do mandante menos o do visitante; pre = vantagem do mandante antes do jogo. Medido como o radar faz, 575 e 670 jogos com odd real
    (backtest/basquete_filtro.py), hoje -> filtro: total Unibet 496 apostas -4,0 un -> 400 +45,1; Pinnacle 637 +53,6 -> 538 +74,7; handicap Unibet 315 +31,0 ->
    233 +45,4; Pinnacle 521 +50,0 -> 422 +71,0; lucro nas duas metades de todos. A faixa foi escolhida nestes jogos: rever com alertas reais. O resto fica anotado.
    SEM A ZEBRA desde 30/12/2026 (usuário: "esse handicap temos que aprimorar"; config zebra_perdendo): com a odd de 32 s e entrando 16 s depois, só quem dá pontos levou a Unibet
    de -15,0 para +7,6 un (458 -> 328 alertas) e a Pinnacle de +12,0 para +30,0 (633 -> 558)."""
    f = cfg.get("nba_filtro")
    if liga != "nba" or not f:
        return False
    if merc == "totals":
        return dec < f["over_desde" if lado == "Over" else "under_desde"] - .02
    if merc == "spreads" and hcp > 0:
        s = 1 if lado == "home" else -1
        return not (f.get("zebra_perdendo", True) and pre is not None and pre * s < 0 and dif * s < 0)
    return False


def destaque(cfg, liga, dec, merc, lado, hcp):
    """Frase da estrela nos lados que repetiram o lucro nas duas metades dos jogos: Over dos 36 aos 44 min e handicap de quem dá pontos desde os 24."""
    if merc in ("totals", "pontos_time") and lado == "Over" and dentro(cfg, "nba_janela", liga, dec):
        return "⭐ Over no início do último quarto: a melhor janela no histórico"
    if merc == "spreads" and hcp < 0 and dentro(cfg, "nba_destaque_hcp", liga, dec):
        return "⭐ Handicap de quem dá pontos no 2º tempo: o melhor lado no histórico"
    return None


def _ao_vivo():
    """A planilha das apostas ao vivo (aovivo.PLAN_AV)."""
    try:
        return json.loads((PLAN_QUASE.parent / "planilha_aovivo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def quase(avisados, chave, linha, motivo):
    """Registra uma quase entrada (para calibrar os filtros no fim do teste)."""
    if avisados is barradas.AVISADOS or avisados is SOMBRA_AVISADOS:
        return  # preço velho: não serve para calibrar os outros filtros
    k = "q|" + chave
    if k in avisados:
        return
    avisados.append(k)
    linha = dict(linha, filtro=motivo)
    plan = (json.loads(PLAN_QUASE.read_text(encoding='utf-8')) if PLAN_QUASE.exists() else [])
    plan.append(linha)
    PLAN_QUASE.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")



SOMBRA_AVISADOS = []  # o modelo novo rodando só para anotar (sombra_nba.py)
PRE_TOTAL = {}  # evento Kambi -> linha de total do 1º momento visto (expectativa de pontos)


IDADE_PIN = {}  # {"s": idade em segundos do preço ao vivo da Pinnacle}
PLACAR_PIN = {}  # (casa, fora) -> placar ao vivo na Pinnacle


def pinnacle_nba(liga_pin=None):
    """{(casa, fora): {"h2h": {home, away}, "spreads": {pontos_mandante: {home, away}}, "totals": {linha: {over, under}}}}"""
    reg = {}
    url_j = f"{coletor.PIN}/sports/4/matchups/live"
    jogos = sincronia.pin(url_j)
    IDADE_PIN["placar"] = coletor.IDADE.get(url_j)
    for m in jogos:
        if m.get("type") != "matchup" or m.get("units") != "Regular" or (m.get("league") or {}).get("id") != (liga_pin or LIGA_PIN):
            continue
        ps = {p.get("alignment"): p.get("name") for p in m.get("participants", [])}
        if "home" in ps and "away" in ps:
            reg[m["id"]] = (ps["home"], ps["away"])
            st = {p.get("alignment"): (p.get("state") or {}).get("score") for p in m.get("participants", [])}
            PLACAR_PIN[(ps["home"], ps["away"])] = (st.get("home"), st.get("away"))
    out = {}
    if not reg:
        return out
    url = f"{coletor.PIN}/sports/4/markets/live/straight"
    mercados = sincronia.pin(url)
    IDADE_PIN["s"] = coletor.IDADE.get(url)
    for mk in mercados:
        mid = mk.get("matchupId")
        if mid not in reg or mk.get("period") != 0 or mk.get("status") != "open":
            continue
        if mk["type"] == "team_total" and mk.get("side") in ("home", "away"):
            d = {p["designation"]: p for p in mk.get("prices", [])}
            if "over" in d and "under" in d and d["over"].get("points") is not None:
                j = out.setdefault(reg[mid], {"h2h": {}, "spreads": {}, "totals": {}, "times": {"home": {}, "away": {}}})
                j["times"][mk["side"]][float(d["over"]["points"])] = {"over": coletor._dec(d["over"]["price"]), "under": coletor._dec(d["under"]["price"])}
            continue
        j = out.setdefault(reg[mid], {"h2h": {}, "spreads": {}, "totals": {}, "times": {"home": {}, "away": {}}})
        pr = mk.get("prices", [])
        if mk["type"] == "moneyline" and not mk.get("isAlternate"):
            j["h2h"] = {p["designation"]: coletor._dec(p["price"]) for p in pr}
        elif mk["type"] == "spread":
            d = {p["designation"]: p for p in pr}
            if "home" in d and "away" in d and d["home"].get("points") is not None:
                j["spreads"][float(d["home"]["points"])] = {"home": coletor._dec(d["home"]["price"]), "away": coletor._dec(d["away"]["price"])}
        elif mk["type"] == "total" and pr and pr[0].get("points") is not None:
            j["totals"][float(pr[0]["points"])] = {p["designation"]: coletor._dec(p["price"]) for p in pr}
    return out


def _espn(e):
    """Últimos 3 min (pontos de cada time) e problemas de falta, pelo play-by-play/box score da ESPN."""
    eid = espn.achar(ESPN_ID, e["id"], lambda: analista.espn_evento({"sport_key": "basketball_nba", "inicio": e["start"],
                                                                     "casa_time": e["homeName"], "fora_time": e["awayName"]})[1])
    if not eid:
        return None
    s = json.loads(sincronia.espn(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}", analista._get))
    comp = s.get("header", {}).get("competitions", [{}])[0]
    id_casa = next((c["team"]["id"] for c in comp.get("competitors", []) if c.get("homeAway") == "home"), None)
    jogadas = []
    for p in s.get("plays", []):
        try:
            q = int(p["period"]["number"])
            mm, ss = (p.get("clock", {}).get("displayValue") or "0:0").split(":")
            restante = int(mm) * 60 + float(ss)
        except Exception:
            continue
        dur = 720 if q <= 4 else 300
        decorrido = (min(q, 4) - 1) * 720 + max(q - 4, 0) * 300 + (dur - restante)
        if p.get("scoringPlay"):
            jogadas.append((decorrido, (p.get("team") or {}).get("id") == id_casa, int(p.get("scoreValue") or 0)))
    agora = max([j[0] for j in jogadas], default=0)
    dif, pior = 0, {"home": 0, "away": 0}  # maior desvantagem de cada time até aqui
    for _, casa_, v in sorted(jogadas, key=lambda j: j[0]):
        dif += v if casa_ else -v
        pior = {"home": min(pior["home"], dif), "away": min(pior["away"], -dif)}
    ult = [j for j in jogadas if j[0] >= agora - 180]
    pc, pf = sum(v for t, c, v in ult if c), sum(v for t, c, v in ult if not c)
    faltas = []
    for t in s.get("boxscore", {}).get("players", []):
        for grp in t.get("statistics", []):
            rot = [k.upper() for k in grp.get("labels") or grp.get("keys") or []]
            if "PF" not in rot:
                continue
            i = rot.index("PF")
            for a in grp.get("athletes", []):
                try:
                    pf_ = int(a["stats"][i])
                except Exception:
                    continue
                if a.get("starter") and pf_ >= 4:
                    faltas.append(f"{a['athlete']['displayName']} ({t['team']['abbreviation']}) {pf_} faltas")
    return {"ult3_casa": pc, "ult3_fora": pf, "faltas": faltas, "pior": pior, "linha_pre": proj_sombra.linha_pre(s, e.get("homeName", ""), analista.casar), "amostra_min": round(min(agora, 180) / 60, 1) if jogadas else 0}


PONTOS = {}     # evento Kambi -> [(minutos jogados, pontos do mandante, do visitante)], lido da Unibet
LINHA_PRE = {}  # evento Kambi -> última linha pré-jogo que a ESPN informou


def _pelo_placar(eid, dec):
    """Reserva de _espn (26/12/2026): últimos 3 min pela diferença entre os placares da Unibet que este monitor já leu, sem consulta
    nova. Sem leitura de 3 min atrás (tolerância de 20 s), None, como antes. Problemas de falta só a ESPN informa."""
    h = PONTOS.get(eid, [])
    antes = min((x for x in h if abs(dec - 3 - x[0]) <= 1 / 3), key=lambda x: abs(dec - 3 - x[0]), default=None)
    if not antes or not h or h[-1][0] != dec:
        return None
    casa, fora = h[-1][1] - antes[1], h[-1][2] - antes[2]
    if casa < 0 or fora < 0 or casa + fora > 40:
        return None  # placar corrigido ou leitura errada
    difs = [c - f for _, c, f in h] + [0]
    return {"ult3_casa": casa, "ult3_fora": fora, "faltas": [], "pior": {"home": min(difs), "away": -max(difs)}, "linha_pre": LINHA_PRE.get(eid),
            "amostra_min": 3, "fonte": "placar"}


PLACARES = {}  # evento Kambi -> [(minutos jogados, vantagem do mandante)], visto por este monitor


def _sombra(cfg, eid, dec, dif, tot, esp, rem, cands):
    """Modo sombra da economia da ESPN: só anota (sombra_espn.py)."""
    try:
        placar = _pelo_placar(eid, dec)
        contra = lambda x: abs(x["ult3_casa"] - x["ult3_fora"]) >= 10 and (x["ult3_casa"] > x["ult3_fora"])
        lados = lambda x: (contra(x), contra({"ult3_casa": x["ult3_fora"], "ult3_fora": x["ult3_casa"]}))
        rem_p = remontada(cfg, eid, dec, dif, tot, placar) if placar else None
        igual = not (placar and esp) or (lados(placar) == lados(esp) and (rem_p or [None])[0] == (rem or [None])[0])
        valor = bool(rem_p) or any(c[4] * c[3] - 1 >= 0.01 and cfg.get("aovivo_odd_minima", 1.5) <= c[3] <= cfg.get("odd_maxima", 3.5) for c in cands)
        sombra_espn.basquete(eid, dec, esp, placar, valor, igual, sombra_espn.quando(ESPN_ID.get(eid), "basketball/nba"))
    except Exception as ex:
        print(f"economia da ESPN (sombra): {type(ex).__name__} {ex}", flush=True)


def remontada(cfg, eid, dec, dif, tot, esp):
    """REMONTADA (ideia do usuário, 25/12/2026): time que perdia por 15+ e encostou (até 8 atrás) com uma corrida de 8+ pontos em 3
    minutos, do intervalo até faltarem 4 min. Medido em 192 jogos da NBA (25/11 a 24/12/2026): com a corrida ele venceu 14 de 37 (38%);
    só encostando, 19 de 66 (29%). O handicap 2,5 além da desvantagem cobriu 24 de 37 (65%): vem primeiro (opcoes_remontada). A odd ainda precisa ter valor contra a Pinnacle. Devolve (lado, texto) ou None."""
    if not cfg.get("remontada_ativa", True) or not dif or not tot / 2 <= dec <= tot - 4:
        return None
    lado, s = ("home", 1) if dif < 0 else ("away", -1)
    h = PLACARES.get(eid, [])
    pior = min([s * d for _, d in h] + [((esp or {}).get("pior") or {}).get(lado, 0)])
    antes = next((d for t, d in reversed(h) if dec - 5 <= t <= dec - 3), None)
    if esp and esp["amostra_min"] >= 3:
        corrida = s * (esp["ult3_casa"] - esp["ult3_fora"])
    elif antes is not None:
        corrida = s * (dif - antes)
    else:
        return None
    if abs(dif) > cfg.get("remontada_atras_max", 8) or pior > -cfg.get("remontada_pior", 15) or corrida < cfg.get("remontada_corrida", 8):
        return None
    return lado, f"perdia por {-pior:.0f}, agora por {abs(dif)}; fez {corrida:.0f} pontos a mais nos últimos 3 min"


def opcoes_remontada(cfg, cands, lado_rem, atras, ev_min, ev_max):
    """A aposta da remontada, em lista de 0 ou 1: o handicap a favor de quem encostou, com linha a pelo menos remontada_linha_alem além da
    desvantagem de agora (maior EV); sem handicap com valor, o vencedor."""
    ok = [c for c in cands if c[0] in ("spreads", "h2h") and c[6] == lado_rem and ev_min <= c[4] * c[3] - 1 <= ev_max and abs(c[4] - c[5]) <= cfg.get("aovivo_divergencia_max", 0.10)
          and cfg.get("aovivo_odd_minima", 1.5) <= c[3] <= cfg.get("odd_maxima", 3.5)]
    hcp = [c for c in ok if c[0] == "spreads" and float(c[2].split()[-1]) >= atras + cfg.get("remontada_linha_alem", 2.5)]
    return sorted(hcp or [c for c in ok if c[0] == "h2h"], key=lambda c: -c[4] * c[3])[:1]


def _stake_un(evp):
    return 0.5 if evp < 0.06 else 1.0 if evp < 0.10 else 1.5


_ULTIMA = {}  # liga -> última lista ao vivo lida (economia.pula_basquete)


def _sem_ler(liga, tot):
    """Volta em que a lista foi dispensada: o ritmo do monitor, a troca de turno e a renovação da Pinnacle seguem contando os jogos da última."""
    for x in _ULTIMA.get(liga, []):
        clock = (x.get("liveData") or {}).get("matchClock") or {}
        dec = float(clock.get("minute") or 0) + float(clock.get("second") or 0) / 60
        if 0 < dec <= tot and not str(clock.get("periodId", "")).upper().startswith("OVERTIME"):
            coletor.RITMO["jogos"] += 1
            turno.basquete(x["event"]["id"], dec, clock.get("running"), tot)
    sincronia.USADAS.add(sincronia.VIVO["Basquete"])


NOSSA = "nossa conta"
VAZIO = {"h2h": {}, "spreads": {}, "totals": {}, "times": {"home": {}, "away": {}}}
FOLGA_SEM_PRECO, ODD_COMUM = 1.10, 1.87  # sem preço: 10% de folga (aprovado em 28/12/2026) e a odd que as casas costumam dar na linha principal


def _vez(cfg, novas, evs, tot):
    """Jogos que podem virar alerta agora e cabem nas consultas do minuto."""
    try:
        novas.pre_nba()
    except Exception as ex:
        print(f"NBA, linha de antes do jogo: {type(ex).__name__} {ex}", flush=True)
    jogos = []
    for x in evs:
        try:
            c, p = x["liveData"]["matchClock"], x["liveData"]["score"]
            dec, dif = c["minute"] + c["second"] / 60, abs(int(p["home"]) - int(p["away"]))
        except (KeyError, TypeError, ValueError):
            continue
        if 6 <= dec <= tot - 2 and not (dec >= tot * .75 and dif >= 20):
            jogos.append((x["event"]["id"], bool(dentro(cfg, "nba_time_over", "nba", dec))))
    return novas.vez_nba(jogos)


def _nossa(cfg, e, of, dec, pc, pf, QM, TOT):
    """Preço justo no formato da Pinnacle: meio a meio a nossa conta e a odd da casa sem a margem (odd_propria.mista), medida em 742 jogos com odd real.
    Vencedor fica fora: a nossa conta dele não foi medida. Handicap só com a linha de antes do jogo."""
    P, resta = {"h2h": {}, "spreads": {}, "totals": {}, "times": {"home": {}, "away": {}}}, TOT - dec
    quartos = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
    def perfil(nome, adv, lado):
        try:
            return sum(f * nba_perfil.esperado_time(nome, adv, lado, f"q{i + 1}", liga="nba") for i, f in quartos if f > 0)
        except Exception:
            return None
    pontos = proj_sombra.nova(cfg, pc, pf, resta, TOT, perfil(e["homeName"], e["awayName"], "casa"), perfil(e["awayName"], e["homeName"], "fora"), PRE_TOTAL.get(e["id"]))
    pre = LINHA_PRE.get(e["id"])
    if pre is None:
        pre = LINHA_PRE[e["id"]] = linha_pre.pinnacle(e["id"])
    if not pontos:
        return P
    justo = lambda p, a, b: {a: 1 / p, b: 1 / (1 - p)}
    for l, o in of["totals"].items():
        if len(o) == 2:
            P["totals"][l] = justo(odd_propria.mista(odd_propria.chance_basquete("total", sum(pontos), l, 4 * dec / TOT), o["Over"], o["Under"]), "over", "under")
    res = proj_sombra.resultado(cfg, pc, pf, resta, TOT, pre, pontos)
    for l, o in of["spreads"].items():
        if res and len(o) == 2:
            P["spreads"][l] = justo(odd_propria.mista(odd_propria.chance_basquete("hcp", res[0] - res[1], l, 4 * dec / TOT), o["home"], o["away"]), "home", "away")
    return P


def _time_sem_preco(cfg, e, nome_liga, sk, of, dec, pc, pf, pontos, tot, momento_txt, enviar=None, casas=None, fresca=None):
    """Pontos de um time, só Over, na janela nba_time_over: dos 36 aos 44 min desde 31/12/2026 (era 24; nas 742 simulações, a linha dita acertou 56% antes dos 36 e 70% depois). Nenhuma fonte traz essa odd: a linha da casa sai do total e do handicap dela, e o alerta diz a
    odd mínima: uma linha e uma odd só (usuário, 31/12/2026: "só quero uma odd no alerta"). Um por jogo, no time com mais valor. Um erro aqui não derruba os outros alertas.
    Desde 29/12/2026 SÓ ANOTA (nba_sem_odd: false; o usuário não quer alerta sem a odd da casa).
    casas = (pontos do mandante, do visitante) já sabidos, no lugar da estimativa; fresca() = os mesmos, da Pinnacle agora: havendo candidato, a conta é refeita com eles (pinnodds.time_agora);
    None = sem resposta, vale o que havia; False = não mandar agora."""
    try:
        if not pontos or not dentro(cfg, "nba_time_over", "nba", dec) or sem_preco.ja(f"k{e['id']}", "pontos_time"):
            return False
        meio = lambda ls, a, b: min((l for l, o in ls.items() if len(o) == 2), key=lambda l: abs(ls[l][a] - ls[l][b]), default=None)
        if not casas:
            t, h = meio(of["totals"], "Over", "Under"), meio(of["spreads"], "home", "away")
            if t is None or h is None:
                return False
            casas = (t - h) / 2, (t + h) / 2
        def minima(centro, casa, linha):
            u = odd_propria.chance_basquete("time", casa, linha, 4 * dec / tot)
            p = odd_propria.mista(odd_propria.chance_basquete("time", centro, linha, 4 * dec / tot), 1 / u, 1 / (1 - u))
            return FOLGA_SEM_PRECO / p, p
        def escolher(casas):
            op = []
            for nome, centro, casa in ((e["homeName"], pontos[0], casas[0]), (e["awayName"], pontos[1], casas[1])):
                linha = casa // 1 + .5
                m, p = minima(centro, casa, linha)
                if m <= ODD_COMUM and centro > linha:
                    op.append((m, p, nome, linha, centro, casa))
            return op
        op = escolher(casas)
        novas = fresca() if op and fresca else None
        if novas is False:
            return False
        op = escolher(novas) if novas else op
        if not op:
            return False
        m, p, nome, linha, centro, casa = min(op)
        reg = {"inicio": e["start"], "esporte": "Basquete", "liga": nome_liga, "sport_key": sk, "evento_id": f"k{e['id']}", "jogo": f"{e['homeName']} x {e['awayName']}", "casa_time": e["homeName"],
               "fora_time": e["awayName"], "tipo": "Pontos do time", "mercado": "pontos_time", "selecao": f"{nome} Over {linha:g}", "prob": round(p, 3), "odd_minima": round(max(1.5, m), 2),
               "minuto": round(dec, 1), "placar_alerta": f"{pc} x {pf}", "projecao": round(centro, 1)}
        return (enviar or partial(sem_preco.enviar, manda=cfg.get("nba_sem_odd", False)))(cfg, reg, [("", False), (f"🔴 🏀 Pontos do time · {bot.com_bandeira(nome_liga, sk)}", True), (f"{e['homeName']} {pc}x{pf} {e['awayName']} · {momento_txt}", False),
                                           (f"➡️ {nome} Over {linha:g} pontos: entre só com odd {max(1.5, m):.2f} ou maior", True),
                                           (f"📌 projeção {nome} {centro:.0f} pontos; chance {p:.0%}", False)])
    except Exception as ex:
        print(f"pontos do time sem preço: {type(ex).__name__} {ex}", flush=True)
        return False


def checar(cfg, avisados, por_jogo, liga="nba", sombra_de=None):
    """sombra_de = fontes.py: roda a regra do modelo novo sem alertar nem mexer no ritmo, na economia ou nas anotações do monitor (sombra_nba.py)."""
    pin_id, kambi_url, QM, NOME, SK = LIGAS_AV[liga]
    if liga == "nba":
        pin_id, kambi_url = LIGA_PIN, KAMBI_NBA  # permite trocar nos testes
    TOT = 4 * QM
    novas = sombra_de or coletor._novas(basquete=True)  # modelo de 30/12: preço justo pela nossa conta, sem Pinnacle
    if novas and liga != "nba":
        return el_vivo.checar(cfg, avisados) or []      # com os créditos grátis, alerta com a odd da casa; sem eles, com a odd mínima
    if novas and novas.NBA_CREDITOS[0] and not sombra_de:   # sem odds pagas: total aos 42 minutos, com 1 crédito grátis
        import nba_creditos
        try:
            return nba_creditos.checar(cfg, avisados, por_jogo)
        except coletor.SemLeitura:
            coletor.RITMO["falha"] = True
            return []
    if sombra_de:
        evs = sombra_de.responder(kambi_url)["events"]
    else:
        if sincronia.lista_vazia(kambi_url) or agenda.pular_basquete(cfg, f"basketball/{liga}"):
            return []
        if economia.pula_basquete(cfg, liga):
            _sem_ler(liga, TOT)
            return []
        economia.antes(cfg, liga)  # modo sombra: só anota se esta leitura seria dispensável
        try:
            evs = coletor._json(kambi_url).get("events", [])
            economia.depois(liga, evs)
            economia.leu_basquete(liga, evs)
            _ULTIMA[liga] = evs
            sincronia.anotar_lista(kambi_url, bool(evs))
            agenda.anotar(f"basketball/{liga}", bool(evs))
        except Exception:
            coletor.RITMO["falha"] = True
            return []
    if not evs:
        return []
    try:
        pin = {} if novas else pinnacle_nba(pin_id)
    except Exception as ex:
        print(f"pinnacle nba: {ex}", flush=True)
        coletor.RITMO["falha"] = True
        return []
    alertas, ev_min, ev_max = [], cfg.get("aovivo_ev_minimo", 0.03), cfg.get("ev_maximo", 0.15)
    reais, sombra = (avisados, por_jogo, alertas), (barradas.AVISADOS, barradas.POR_JOGO, [])
    acompanhado, ofertas = False, {}
    limite = cfg.get("aovivo_idade_max_seg", 60)
    if pin and (IDADE_PIN.get("s") if IDADE_PIN.get("s") is not None else 1e9) <= limite:  # preço recém-renovado: lê todos os jogos da Unibet agora
        sincronia.adiantar([sincronia.url_jogo(x["event"]["id"]) for x in evs if ((x.get("liveData") or {}).get("matchClock") or {}).get("minute", 0) >= 6])
    vez = _vez(cfg, novas, evs, TOT) if novas else None
    for x, reto in ((x, r) for x in evs for r in (True, False)):
        if reto:
            acompanhado = False
        e, ld = x["event"], x.get("liveData") or {}
        clock, placar = ld.get("matchClock") or {}, ld.get("score") or {}
        try:
            pc, pf = int(placar["home"]), int(placar["away"])
            dec = float(clock.get("minute", 0)) + float(clock.get("second", 0)) / 60
        except Exception:
            continue
        if str(clock.get("periodId", "")).upper().startswith("OVERTIME") or dec > TOT:
            continue
        if dec > 0 and reto:
            if not sombra_de:
                coletor.RITMO["jogos"] += 1
                turno.basquete(e["id"], dec, clock.get("running"), TOT)
            PLACARES.setdefault(e["id"], []).append((dec, pc - pf))
            PONTOS.setdefault(e["id"], []).append((dec, pc, pf))
        restante, q = TOT - dec, min(int(dec // QM) + 1, 4)
        # PAUSA = relógio parado (fim de quarto, intervalo, tempo técnico): odd estável, dá tempo de entrar -> prioridade.
        # Bola rolando: odds mudam muito rápido, só passa valor grande (nba_ev_rolando)
        parado = clock.get("running") is False
        fim_q = parado and dec >= QM - 0.02 and abs(dec - round(dec / QM) * QM) < 0.02
        if fim_q:
            momento_txt = "⏸️ intervalo" if round(dec / QM) == 2 else f"⏸️ fim do Q{round(dec / QM)}"
        elif parado:
            momento_txt = f"⏸️ falta/tempo técnico · Q{q} {int((q * QM - dec))}:{int(((q * QM - dec) % 1) * 60):02d}"
        else:
            momento_txt = f"Q{q} {int((q * QM - dec))}:{int(((q * QM - dec) % 1) * 60):02d} no quarto"
        ev_rol = cfg.get("nba_ev_rolando", 0.06) if liga == "nba" or not novas else 0.06  # os 4% do modelo de 30/12 são só da NBA
        chave_pin = NOSSA if novas else next((k for k in pin if analista.casar(e["homeName"], [k[0]], 0.6) and analista.casar(e["awayName"], [k[1]], 0.6)), None)
        if dec < 6 or restante < 2:
            continue
        perto = acompanhar.basquete(cfg, SK, e, fim_q, parado, IDADE_PIN.get("s") if chave_pin else None) if reto and not novas and not (q == 4 and abs(pc - pf) >= 20) else None  # The Odds API: linha principal com preço atual
        if reto:
            acompanhado = perto is not None
        if not (perto if reto else chave_pin):
            continue
        idade_p = perto["idade"] if reto else IDADE_PIN.get("s")
        pl_pin = None if reto else PLACAR_PIN.get(chave_pin)
        placar_ok = not pl_pin or None in pl_pin or abs(pl_pin[0] - pc) + abs(pl_pin[1] - pf) <= 3
        # o placar da Pinnacle vem de outra cópia, com idade própria: só serve para barrar se ele mesmo for recente.
        # Placar velho não diz nada sobre o preço, que tem a trava de idade logo abaixo (e a divergência máxima com a Kambi)
        id_pl = IDADE_PIN.get("placar")
        if not placar_ok and (id_pl is None or id_pl <= cfg.get("aovivo_idade_max_seg", 60)):
            continue  # Pinnacle em outro momento do jogo (ou outro jogo): preço não comparável
        if q == 4 and abs(pc - pf) >= 20:
            continue  # garbage time
        if novas:
            if e["id"] not in vez:
                continue
            pin[NOSSA] = VAZIO
        # cópia velha da Pinnacle = EV falso: segue as mesmas regras, mas só anota em silêncio (barradas.py)
        if (reais if idade_p is not None and idade_p <= limite else sombra)[1].get(e["id"], 0) >= 2:
            linhas_nba.anotar(cfg, e, NOME, dec, parado, (pc, pf), perto if reto else pin[chave_pin], None, idade_p, "perto" if reto else "copia")
            continue  # teto de entradas por jogo
        try:
            if e["id"] not in ofertas:  # uma consulta por jogo, mesmo com as duas passadas
                ofertas[e["id"]] = coletor.kambi_ofertas(e, sincronia.url_jogo(e["id"]))
            of = ofertas[e["id"]]
        except Exception:
            coletor.RITMO["falha"] |= not sombra_de
            continue
        if novas:
            idade_p, pin[NOSSA] = 0.0, _nossa(cfg, e, of, dec, pc, pf, QM, TOT)
        elif not reto:  # a idade que vale é a diferença entre os dois preços comparados: Pinnacle x a leitura deste jogo na Unibet
            idade_p = sincronia.diferenca("Basquete", sincronia.url_jogo(e["id"]))
        if not sombra_de:
            linhas_nba.anotar(cfg, e, NOME, dec, parado, (pc, pf), perto if reto else pin[chave_pin], of, idade_p, "perto" if reto else "copia")  # só guarda
        avisados, por_jogo, alertas = reais if sombra_de or coletor.preco_fresco(cfg, idade_p, "basquete, de perto" if reto else "basquete") else sombra
        if por_jogo.get(e["id"], 0) >= 2:
            continue
        if reto:
            P = perto_ant = perto
        elif acompanhado:
            P = dict(pin[chave_pin], **{c: acompanhar.sem_repetir(pin[chave_pin][c], perto_ant[c]) for c in ("totals", "spreads")})
        else:
            P = pin[chave_pin]
        tot_pin = min(P["totals"], key=lambda l: abs(P["totals"][l]["over"] - P["totals"][l]["under"]), default=None)
        if e["id"] not in PRE_TOTAL and tot_pin:
            PRE_TOTAL[e["id"]] = tot_pin  # linha do 1º momento visto = expectativa de pontos
        try:
            esp = None if liga != "nba" or novas or espn.desligada() else fonte_nba.ler(cfg, e, dec, pc, pf) if fonte_nba.ligado(cfg) else _espn(e)
        except Exception:
            esp = None
        if esp and esp.get("linha_pre"):
            LINHA_PRE[e["id"]] = esp["linha_pre"]
        if liga == "nba" and not novas and espn.desligada() and LINHA_PRE.get(e["id"]) is None:
            LINHA_PRE[e["id"]] = linha_pre.pinnacle(e["id"])  # sem a ESPN: o handicap da Pinnacle guardado nas buscas do pré-jogo
        if not esp and liga == "nba":
            esp = _pelo_placar(e["id"], dec)
        fn_nec = contexto.necessidade_nba if liga == "nba" else contexto.necessidade_euroleague
        nec = {"home": fn_nec(e["homeName"]), "away": fn_nec(e["awayName"])}
        cands = []  # (mercado, tipo, rotulo, odd, p_justa, p_kambi, lado)
        for linha, lados in P["totals"].items():
            k = of["totals"].get(linha)
            if not k or len(k) != 2:
                continue
            pj = coletor._shin({"Over": lados["over"], "Under": lados["under"]})
            pk = coletor._shin(k)
            for lado, odd in k.items():
                cands.append(("totals", "Total de pontos", f"{lado} {linha:g}", odd, pj[lado], pk[lado], lado))
        for linha, lados in P["spreads"].items():
            k = of["spreads"].get(linha)
            if not k or len(k) != 2:
                continue
            pj, pk = coletor._shin(lados), coletor._shin(k)
            nomes = {"home": f"{e['homeName']} {linha:+g}", "away": f"{e['awayName']} {-linha:+g}"}
            for lado, odd in k.items():
                cands.append(("spreads", "Handicap", nomes[lado], odd, pj[lado], pk[lado], lado))
        for lado_t in ("home", "away"):
            for linha, lados in P["times"][lado_t].items():
                k = of["parciais"].get((0, lado_t), {}).get(linha)
                if not k or len(k) != 2:
                    continue
                pj = coletor._shin({"Over": lados["over"], "Under": lados["under"]})
                pk = coletor._shin(k)
                nome_t = e["homeName"] if lado_t == "home" else e["awayName"]
                for lado, odd in k.items():
                    cands.append(("pontos_time", "Pontos do time", f"{nome_t} {lado} {linha:g}", odd, pj[lado], pk[lado], (lado, lado_t)))
        if len(P["h2h"]) == 2 and len(of["h2h"]) == 2:
            pj = coletor._shin(P["h2h"])
            kk = {"home": of["h2h"].get(e["homeName"]), "away": of["h2h"].get(e["awayName"])}
            if None not in kk.values():
                pk = coletor._shin(kk)
                for lado, odd in kk.items():
                    cands.append(("h2h", "Vencedor", e["homeName"] if lado == "home" else e["awayName"], odd, pj[lado], pk[lado], lado))
        # projeção: 50% ritmo real do jogo + 50% perfil da temporada nos quartos que faltam (casa/fora);
        # sem perfil, usa a linha do 1º momento visto como expectativa
        esperado = PRE_TOTAL.get(e["id"]) or tot_pin
        ritmo_jogo = (pc + pf) / dec
        resta_q = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
        def perfil_resto(nome, adv, lado):
            try:
                return sum(f * nba_perfil.esperado_time(nome, adv, lado, f"q{i + 1}", liga=liga) for i, f in resta_q if f > 0)
            except Exception:
                return None
        rh, ra = perfil_resto(e["homeName"], e["awayName"], "casa"), perfil_resto(e["awayName"], e["homeName"], "fora")
        if rh is not None and ra is not None:
            proj_h = pc + 0.5 * (pc / dec) * restante + 0.5 * rh
            proj_a = pf + 0.5 * (pf / dec) * restante + 0.5 * ra
            base_perfil = "ritmo do jogo + perfil por quarto"
        else:
            ritmo = 0.5 * ritmo_jogo + 0.5 * (esperado / TOT if esperado else ritmo_jogo)
            proj_h = pc + ritmo * restante * (pc / max(pc + pf, 1))
            proj_a = pf + ritmo * restante * (pf / max(pc + pf, 1))
            base_perfil = "ritmo do jogo + linha pré-jogo"
        proj_nova = proj_sombra.nova(cfg, pc, pf, restante, TOT, rh, ra, esperado)  # vale nas apostas de pontos
        pre, fonte = ((esp or {}).get("linha_pre"), linha_pre.PINNACLE) if liga == "nba" else linha_pre.euroleague(e["id"], e["homeName"], e["awayName"])
        pre = LINHA_PRE.get(e["id"]) if liga == "nba" and (novas or espn.desligada()) else pre
        proj_res = proj_sombra.resultado(cfg, pc, pf, restante, TOT, pre, proj_nova or (proj_h, proj_a))  # vencedor e handicap
        if not sombra_de:
            odd_propria.basquete(cfg, e, NOME, dec, (pc, pf), TOT, P, of, idade_p, proj_nova, proj_res)  # sombra: só anota
        fortes = []
        for nome, lado in ((e["homeName"], "casa"), (e["awayName"], "fora")):
            try:
                qs = [(i, nba_perfil.esperado_time(nome, e["awayName"] if lado == "casa" else e["homeName"], lado, f"q{i + 1}", liga=liga)) for i, f in resta_q if f > 0]
                i, v = max(qs, key=lambda x: x[1])
                fortes.append(f"{nome} costuma fazer {v:.0f} no Q{i + 1}")
            except Exception:
                pass
        # ---- REMONTADA: handicap (ou vencedor), sem o filtro da projeção (ela sempre fica contra quem está atrás); stake mínimo
        rem = remontada(cfg, e["id"], dec, pc - pf, TOT, esp)
        if novas:
            _time_sem_preco(cfg, e, NOME, SK, of, dec, pc, pf, proj_nova, TOT, momento_txt, cfg.get("_so_anota"))
        elif liga == "nba" and not fonte_nba.ligado(cfg) and not espn.desligada():
            _sombra(cfg, e["id"], dec, pc - pf, TOT, esp, rem, cands)
        n_rem = nec.get(rem[0]) if rem else None
        chave_rem = f"nba|{e['id']}|remontada"
        if rem and chave_rem not in avisados and not (n_rem and n_rem["sem_objetivo"]):
            for merc, _, rot, odd, pj, _, _ in opcoes_remontada(cfg, cands, rem[0], abs(pc - pf), ev_min if parado else ev_rol, ev_max):
                evp = pj * odd - 1
                avisados.append(chave_rem)
                por_jogo[e["id"]] = por_jogo.get(e["id"], 0) + 1
                stake = 0.5 * cfg.get("unidade", 100)
                alertas.append(({"esporte": "Basquete", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": e["start"], "liga": NOME,
                                 "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{e['homeName']} x {e['awayName']}",
                                 "casa_time": e["homeName"], "fora_time": e["awayName"], "tipo": "Remontada", "mercado": merc, "selecao": rot,
                                 "casa": coletor.casa_ao_vivo(True), "odd": round(odd, 3), "odd_justa": round(1 / pj, 3), "ev": round(evp, 4),
                                 "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": momento_txt.replace("⏸️ ", "").replace(" no quarto", ""),
                                 "placar_alerta": f"{pc} x {pf}", "idade_justa": None if idade_p is None else round(idade_p), "placar_pin": "igual" if placar_ok else "atrasado",
                                 "momento": rem[1], "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0},
                                [("", False), (f"🔴 🏀 Remontada · {bot.com_bandeira(NOME, SK)}", True),
                                 (f"{e['homeName']} {pc}x{pf} {e['awayName']} · {momento_txt}", False),
                                 (f"➡️ {rot}{' vence' if merc == 'h2h' else ''} @ {odd:.2f} · mín {1 / pj * (1 + ev_min):.2f}", True),
                                 (f"EV {evp * 100:.1f}% · 0.5 un = R$ {stake:.0f}", False),
                                 (f"📌 {rem[1]}", False)]))
        # ---- Q4 FORTE: fim do 3º / começo do 4º quarto, time perdendo por pouco (até 8) que no mando de hoje costuma
        #      vencer o 4º quarto -> aposta nele (handicap ou vencedor) se houver valor contra a Pinnacle
        q4_lado = None
        if cfg.get("nba_q4_forte", True) and 2.75 * QM <= dec <= 3.35 * QM and 1 <= abs(pc - pf) <= 8:
            lado_atras = "home" if pc < pf else "away"
            nome_a = e["homeName"] if lado_atras == "home" else e["awayName"]
            info_q4 = nba_perfil.q4_info(nome_a, "casa" if lado_atras == "home" else "fora", liga)
            n_atras = nec.get(lado_atras)
            # clutch exige amostra (6+ jogos apertados), 65%+ de vitórias neles e Q4 que não seja negativo
            clutch = bool(info_q4 and info_q4["clutch_j"] >= 6 and info_q4["clutch_v"] / info_q4["clutch_j"] >= cfg.get("nba_clutch_min", 0.65)
                          and info_q4["saldo_q4"] >= 0)
            q4_bom = bool(info_q4 and info_q4["saldo_q4"] >= cfg.get("nba_q4_saldo_min", 2.5) and info_q4["pct_q4"] >= cfg.get("nba_q4_pct_min", 0.6))
            if info_q4 and (q4_bom or clutch) and not (n_atras and n_atras["sem_objetivo"]):
                q4_lado = lado_atras
                q4_txt = (f"{info_q4['time']} {'em casa' if lado_atras == 'home' else 'fora'}: vence o Q4 em {info_q4['pct_q4']:.0%} dos jogos "
                          f"({info_q4['saldo_q4']:+.1f} de saldo)"
                          + (f"; clutch {info_q4['clutch_v']}-{info_q4['clutch_j'] - info_q4['clutch_v']} com até 5 pts no fim do Q3" if info_q4["clutch_j"] else "")
                          + (f"; virou {info_q4['viradas']} de {info_q4['atras_q3']} vezes que perdia após o Q3" if info_q4["atras_q3"] else ""))
        if q4_lado:
            melhor = None
            for merc, tipo, rot, odd, pj, pk, lado in cands:
                if merc in ("spreads", "h2h") and lado == q4_lado:
                    evp = pj * odd - 1
                    if ((ev_min if parado else ev_rol) <= evp <= ev_max and cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)
                            and abs(pj - pk) <= cfg.get("aovivo_divergencia_max", 0.10) and (not melhor or evp > melhor[4])):
                        melhor = (merc, rot, odd, pj, evp)
            chave_q4 = f"nba|{e['id']}|q4forte"
            if melhor and chave_q4 not in avisados:
                merc, rot, odd, pj, evp = melhor
                avisados.append(chave_q4)
                por_jogo[e["id"]] = por_jogo.get(e["id"], 0) + 1
                un = _stake_un(evp)
                stake = un * cfg.get("unidade", 100)
                q_txt = momento_txt.replace("⏸️ ", "").replace(" no quarto", "")
                alertas.append(({"esporte": "Basquete", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": e["start"], "liga": NOME,
                                 "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{e['homeName']} x {e['awayName']}",
                                 "casa_time": e["homeName"], "fora_time": e["awayName"], "tipo": "Q4 forte", "mercado": merc, "selecao": rot,
                                 "casa": coletor.casa_ao_vivo(True), "odd": round(odd, 3), "odd_justa": round(1 / pj, 3), "ev": round(evp, 4),
                                 "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": q_txt,
                                 "placar_alerta": f"{pc} x {pf}", "idade_justa": None if idade_p is None else round(idade_p), "placar_pin": "igual" if placar_ok else "atrasado", "momento": q4_txt, "placar": "", "resultado": "pendente",
                                 "lucro": 0.0, "lucro_unidade": 0.0},
                                [("", False), ("🔴 🏀 " + ("Q4 forte" if q4_bom else "Clutch") + f" · {bot.com_bandeira(NOME, SK)}", True),
                                 (f"{e['homeName']} {pc}x{pf} {e['awayName']} · {momento_txt}", False),
                                 (f"➡️ {rot} @ {odd:.2f} · mín {1 / pj * (1 + ev_min):.2f}", True),
                                 (f"EV {evp * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                                 (f"📌 {q4_txt}", False)]))
        for merc, tipo, rot, odd, pj, pk, lado in cands:
            evp = pj * odd - 1
            # pontos (jogo ou time): folga da projeção a favor da aposta, em pontos
            folga = None
            ph, pa, base = proj_sombra.escolher(cfg, merc, (proj_h, proj_a), proj_nova, base_perfil, proj_res, fonte)
            if merc == "totals":
                linha = float(rot.split()[-1])
                folga = (ph + pa - linha) if lado == "Over" else (linha - ph - pa)
            elif merc == "pontos_time":
                linha, (lado, lado_t) = float(rot.split()[-1]), lado
                pt = ph if lado_t == "home" else pa
                folga = (pt - linha) if lado == "Over" else (linha - pt)
            filtro, folga_placar = None, None
            if folga is not None and folga < 0:
                filtro = "projeção de ritmo contra a aposta"  # a projeção não sustenta a entrada
            if merc in ("spreads", "h2h") and lado in ("home", "away"):
                # vencedor/handicap: a projeção do placar final tem que cobrir a aposta (time vence ou cobre o handicap)
                margem = (ph - pa) if lado == "home" else (pa - ph)
                try:
                    hcp = float(rot.split()[-1]) if merc == "spreads" else 0.0
                except ValueError:
                    hcp = 0.0
                folga_placar = round(margem + hcp, 1)
                if margem + hcp < 0:
                    filtro = f"projeção contra ({margem:+.0f} pts para o time)"
            # LINHA DESAJUSTADA: odd muito acima da Pinnacle (EV 8-25%) com a projeção a favor,
            # ou linha longe da projeção (>= 8 pts no jogo / 5 no time) com algum valor (EV >= 1%)
            desaj = folga is not None and not filtro and proj_sombra.desajustada(cfg, merc, folga, evp)
            if not desaj and not (ev_min <= evp <= ev_max):
                if not proj_sombra.so_antiga(cfg, merc, rot, lado if merc != "pontos_time" else (lado, lado_t), (proj_h, proj_a), evp):
                    continue
                filtro = filtro or proj_sombra.FILTRO_ANTIGA  # sombra da regra antiga: anota em silêncio, com resultado
            if not (cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)):
                continue
            if abs(pj - pk) > cfg.get("aovivo_divergencia_max", 0.10):
                continue  # Pinnacle e Kambi discordam demais: preço velho/suspenso, não valor
            if desaj:
                tipo = "⚡ Linha desajustada"
            if folga is not None:
                pass
            elif nec.get(lado) and nec[lado]["sem_objetivo"]:
                filtro = "time sem objetivo na tabela"  # tanking/poupando
            elif esp and esp["amostra_min"] >= 3:
                contra = (esp["ult3_fora"] - esp["ult3_casa"]) if lado == "home" else (esp["ult3_casa"] - esp["ult3_fora"])
                if contra >= 10:
                    filtro = "run forte contra em andamento"
            q_txt = momento_txt.replace("⏸️ ", "").replace(" no quarto", "")
            chave = f"nba|{e['id']}|{merc}|{rot}|Q{q}"
            if chave in avisados:
                continue
            un = _stake_un(evp)
            stake = un * cfg.get("unidade", 100)
            leitura = (f"Ritmo: {ritmo_jogo * TOT:.0f} pts/{TOT}min no jogo | projeção final {e['homeName']} {ph:.0f} x {pa:.0f} {e['awayName']} = {ph + pa:.0f} ({base})"
                       + (f" | {'; '.join(fortes)}" if fortes else "")
                       + (f" | últimos 3 min: {e['homeName']} {esp['ult3_casa']} x {esp['ult3_fora']} {e['awayName']}" if esp else "")
                       + (f" | faltas: {', '.join(esp['faltas'][:3])}" if esp and esp["faltas"] else ""))
            linha_plan = {"esporte": "Basquete", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": e["start"], "liga": NOME,
                          "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{e['homeName']} x {e['awayName']}",
                          "casa_time": e["homeName"], "fora_time": e["awayName"], "tipo": tipo, "mercado": merc, "selecao": rot,
                          "casa": coletor.casa_ao_vivo(True), "odd": round(odd, 3), "odd_justa": round(1 / pj, 3), "ev": round(evp, 4),
                          "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": q_txt,
                          "placar_alerta": f"{pc} x {pf}", "idade_justa": None if idade_p is None else round(idade_p), "placar_pin": "igual" if placar_ok else "atrasado", "momento": leitura, "placar": "", "resultado": "pendente",
                          "lucro": 0.0, "lucro_unidade": 0.0}
            if folga is not None:  # bot.contra_pontos_pre: folga da projeção e quanto do jogo já foi (em quartos)
                linha_plan.update(folga=round(folga, 1), quartos=round(dec / QM, 2))
            elif folga_placar is not None:
                linha_plan.update(folga_placar=folga_placar, quartos=round(dec / QM, 2))
            proj_sombra.anotar(cfg, linha_plan, lado if merc != "pontos_time" else (lado, lado_t), (proj_h, proj_a), proj_nova, parado or evp >= ev_rol, evp, proj_res, pre, fonte)
            if not filtro and not parado and evp < ev_rol:
                filtro = f"bola rolando: EV {evp * 100:.1f}% abaixo de {ev_rol * 100:.0f}% (odd muda rápido; esperar pausa)"
            if not filtro and odd_alta.barrada(cfg, linha_plan):
                filtro = odd_alta.FILTRO
            if not filtro and fora_da_janela(cfg, liga, dec, merc, lado):
                filtro = FILTRO_JANELA  # segue anotada, com resultado
            if not filtro and liga == "euroleague" and merc == "pontos_time" and not cfg.get("el_pontos_time", True):
                filtro = FILTRO_EL_TIME
            if not filtro and novas and fora_do_filtro(cfg, liga, dec, merc, lado, hcp if merc == "spreads" else 0, pc - pf, pre):
                filtro = FILTRO_NBA
            if filtro:
                quase(avisados, chave, linha_plan, filtro)
                continue
            if novas and liga == "nba" and merc in ("totals", "spreads"):
                linha_plan["filtro_nba"] = True
            estrela = destaque(cfg, liga, dec, merc, lado, hcp if merc == "spreads" else 0)
            avisados.append(chave)
            por_jogo[e["id"]] = por_jogo.get(e["id"], 0) + 1
            alertas.append((linha_plan, [("", False), (f"🔴 🏀 {tipo} · {bot.com_bandeira(NOME, SK)}", True),
                                         (f"{e['homeName']} {pc}x{pf} {e['awayName']} · {momento_txt}", False),
                                         (f"➡️ {rot} @ {odd:.2f} · mín {1 / pj * (1 + ev_min):.2f}", True),
                                         (f"EV {evp * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                                         (f"📌 projeção {e['homeName']} {ph:.0f} x {pa:.0f} {e['awayName']} = {ph + pa:.0f}"
                                          + (f" (folga de {folga:.0f} pts sobre a linha)" if folga is not None else "")
                                          + (f"; {fortes[0]}" if fortes else ""), False)]
                            + ([(estrela, False)] if estrela else [])))
    barradas.FILA += [x[0] for x in sombra[2]]
    barradas.CANDS += sombra[2]
    if novas:
        for reg, _ in reais[2]:
            reg["conta_propria"] = True  # para comparar com os alertas de antes, confirmados pela Pinnacle
        com = [reg for reg, _ in reais[2] if reg.get("filtro_nba")]
        k = com and not sombra_de and revisao.rever(_ao_vivo(), "filtro_nba", "NBA ao vivo", cfg.get("nba_filtro_rever", 100))
        if k:
            com[0]["filtro_nba_revisto"] = k
    return reais[2]
