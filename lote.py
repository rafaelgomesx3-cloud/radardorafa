"""The Odds API: preço de agora da Pinnacle para a LIGA INTEIRA numa consulta (pedido do usuário, 24/12/2026:
"mecanismo eficiente de usar os 20 mil créditos até o fim do mês").

A consulta por liga custa 1 crédito por mercado, com 1 ou 10 jogos ao vivo; a consulta por jogo custa 1 por jogo. Traz só a linha
principal: as alternativas (acompanhar.py) entram com o que sobrar, e a confirmação avulsa (confirmar.py) tem reserva própria.
O ritmo vem da agenda: os créditos do dia são espalhados pelos jogos que ainda faltam até as 6h, com mais consultas onde há mais jogos juntos.

Plano grátis (pedido do usuário, 26/12/2026: "gaste de forma inteligente, não deixe sobrar nada pro dia 1"): a confirmação avulsa vem
primeiro (lote_gratis_reserva por dia); o resto da parte do dia lê a liga só no intervalo ou fim de quarto, quando a cópia grátis está
velha. É quando a odd para e dá tempo de entrar. Desligar: "lote_gratis": false."""
import json
import time
from datetime import datetime, timedelta, timezone

import bot
import confirmar

MERCADOS = {"Futebol": ("totals",), "Basquete": ("totals", "spreads")}  # os que deram lucro ao vivo com preço recente (até 24/12/2026)
DURA = {"Futebol": 2.0, "Basquete": 2.6}  # horas de jogo, com intervalos
# plano grátis: as principais e as que têm jogo entre o Natal e o Ano-Novo
LIGAS_GRATIS = ["basketball_nba", "basketball_euroleague", "soccer_epl", "soccer_efl_champ", "soccer_spl", "soccer_belgium_first_div",
                "soccer_portugal_primeira_liga", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga",
                "soccer_france_ligue_one", "soccer_uefa_champs_league"]
PARADO = 0.25  # plano grátis: só cerca de 1/4 do tempo é intervalo ou fim de quarto, então o ritmo nessas horas é maior
LOTES = {}   # sport_key -> {"ult", "buscado", "jogos", "vazias", "pausa"}
_RITMO = {"ate": -1e9, "v": None}
z = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ligas(cfg):
    """{sport_key: esporte}: as principais; nos últimos dias antes de zerar, todas as do monitor."""
    import acompanhar
    import coletor
    todas = {l[3]: "Futebol" for l in coletor.LIGAS} | {"basketball_nba": "Basquete", "basketball_euroleague": "Basquete"}
    fim = (confirmar._COTA.get("pago") or {}).get("fim")
    quais = cfg.get("lote_gratis_ligas", LIGAS_GRATIS) if not confirmar._COTA.get("pago") else todas if fim else cfg.get("acompanhar_ligas", acompanhar.LIGAS)
    return {k: todas[k] for k in quais if k in todas and k not in coletor.SEM_ODDS_API}


def ultimo_dia(agora):
    """Dia da cota (06:00 às 06:00) em que ela zera, antes de zerar (00:00 UTC do dia 1º)."""
    a = agora.astimezone(timezone.utc)
    return (a + timedelta(days=1)).day == 1 and a.hour >= 9


def reserva(cfg, uso, agora):
    """Créditos do dia que a consulta por liga não toca. Grátis: o que falta da parte das confirmações; no último dia não guarda."""
    if confirmar._COTA["pago"]:
        return int(cfg.get("acompanhar_reserva", 100))
    if ultimo_dia(agora):
        return 0
    return max(0, int(cfg.get("lote_gratis_reserva", 12)) - (uso["usadas"] - sum((uso.get("lote") or {}).values())))


def calcular(cfg, uso, teto, agenda, agora):
    """{"seg": {liga: intervalo agora}, "sobra": créditos livres para as consultas por jogo}. agenda: {liga: (esporte, inícios)}.

    Cada consulta cobre todos os jogos da liga, então a frequência cresce com a raiz de (jogos ao mesmo tempo / custo): a liga com 8
    jogos é lida mais vezes que a de 1, sem deixar a de 1 de fora. A soma do dia inteiro fecha com a verba, e a conta é refeita a cada minuto."""
    vira = datetime.fromisoformat(uso["dia"]).replace(tzinfo=bot.TZ_BR) + timedelta(days=1, hours=6)  # o dia da cota vira às 6h
    if not confirmar._COTA["pago"] and ultimo_dia(agora):
        vira = min(vira, (agora.astimezone(timezone.utc) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0))
    verba = teto - uso["usadas"] - reserva(cfg, uso, agora)
    minimo, passo = int(cfg.get("lote_seg_min", 45) if confirmar._COTA["pago"] else cfg.get("lote_gratis_seg_min", 120)), 300  # ao vivo a The Odds API atualiza a cada 40 s
    peso = lambda n, custo: (max(1, n) / custo) ** 0.5
    demanda = maximo = 0.0
    t = agora
    while t < vira:
        for esp, inis in agenda.values():
            n, custo = sum(i <= t < i + timedelta(hours=DURA[esp]) for i in inis), len(MERCADOS[esp])
            if n:
                demanda += custo * peso(n, custo) * passo
                maximo += custo * passo / minimo
        t += timedelta(seconds=passo)
    if verba <= 0:
        return {"seg": {}, "sobra": 0}
    seg = {}
    for sk, (esp, inis) in agenda.items():
        n = sum(i <= agora < i + timedelta(hours=DURA[esp]) for i in inis)
        seg[sk] = max(minimo, demanda / verba / peso(n, len(MERCADOS[esp])) * (1 if confirmar._COTA["pago"] else PARADO))
    return {"seg": seg, "sobra": max(0, verba - maximo)}


def ritmo(cfg, uso):
    """Ritmo atual, recalculado a cada minuto; None no plano grátis com lote_gratis desligado."""
    t = time.monotonic()
    teto = confirmar.tetos(cfg, uso)[0]
    if not (confirmar._COTA["pago"] or (cfg.get("lote_gratis", False) and confirmar._COTA["gratis"])) or not cfg.get("lote_ativo", True):
        return None
    if t >= _RITMO["ate"] or _RITMO["v"] is None:
        agenda = {}
        for sk, esp in ligas(cfg).items():
            if sk not in confirmar._EVENTOS or t - confirmar._EVENTOS[sk][0] > 1800:
                try:
                    confirmar._EVENTOS[sk] = (t, bot._get(f"/sports/{sk}/events", {"apiKey": cfg["api_key"]})[0])  # não gasta crédito
                    time.sleep(0.2)
                except Exception:
                    confirmar._EVENTOS[sk] = (t - 1500, confirmar._EVENTOS.get(sk, (0, []))[1])  # tenta de novo em 5 min
            agenda[sk] = (esp, [datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) for e in confirmar._EVENTOS[sk][1]])
        _RITMO.update(ate=t + 60, v=calcular(cfg, uso, teto, agenda, datetime.now(timezone.utc)))
    return _RITMO["v"]


def ler(d, esporte):
    """Resposta de /odds -> [{casa, fora, inicio, totals, spreads, gerado}] só com a Pinnacle."""
    out = []
    for e in d:
        j = {"casa": e["home_team"], "fora": e["away_team"], "inicio": e["commence_time"], "totals": {}, "spreads": {}, "gerado": None}
        for mk in next((b.get("markets", []) for b in e.get("bookmakers", []) if b.get("key") == "pinnacle"), []):
            g = datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00"))
            linhas = {}
            for o in mk.get("outcomes", []):
                if mk["key"] == "totals":
                    linhas.setdefault(float(o["point"]), {})[o["name"].lower()] = o["price"]
                elif mk["key"] == "spreads" and o["name"] in (j["casa"], j["fora"]):  # chave = pontos do mandante
                    casa = o["name"] == j["casa"]
                    linhas.setdefault(float(o["point"]) * (1 if casa else -1) + 0.0, {})["home" if casa else "away"] = o["price"]
            linhas = {l: x for l, x in linhas.items() if len(x) == 2}
            if linhas and mk["key"] in ("totals", "spreads"):
                j[mk["key"]] = linhas
                j["gerado"] = min(g, j["gerado"] or g)
        if j["gerado"]:
            out.append(j)
    return out


def hora_boa(calmo, parado, idade_copia):
    """Plano grátis: vale gastar agora? Só com o jogo parado e a cópia grátis velha. No último dia, qualquer relógio parado serve."""
    if idade_copia is not None and idade_copia <= 60:
        return False
    return bool(calmo or (parado and ultimo_dia(datetime.now(timezone.utc))))


def jogo(cfg, esporte, sport_key, casa, fora, inicio, calmo=False, parado=False, idade_copia=None):
    """{"totals", "spreads", "gerado", "idade"} do jogo com o preço de agora, ou None. Consulta a liga quando vence o ritmo."""
    from analista import casar
    if not cfg.get("api_key") or not cfg.get("lote_ativo", True) or not cfg.get("acompanhar_ativo", True):
        return None
    t = time.monotonic()
    L = LOTES.setdefault(sport_key, {"ult": None, "buscado": None, "jogos": [], "vazias": 0, "pausa": 0.0})
    if t >= confirmar._PAUSA["ate"] and t >= L["pausa"]:
        uso = confirmar._uso()
        try:
            r = ritmo(cfg, uso)
        except Exception as e:  # nunca imprime a URL: ela leva a chave
            print(f"lote, cota: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            r = None
        seg = r and r["seg"].get(sport_key)
        if seg and not confirmar._COTA["pago"] and (not hora_boa(calmo, parado, idade_copia)
                                                    or confirmar.tetos(cfg, uso)[0] - uso["usadas"] - reserva(cfg, uso, datetime.now(timezone.utc)) < len(MERCADOS[esporte])):
            seg = None
        if seg and (L["ult"] is None or t - L["ult"] >= seg - 5):
            L["ult"] = t
            _consultar(cfg, uso, L, sport_key, esporte, seg)
    ini = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    j = next((j for j in L["jogos"] if abs((datetime.fromisoformat(j["inicio"].replace("Z", "+00:00")) - ini).total_seconds()) <= 3 * 3600
              and casar(casa, [j["casa"]], 0.6) and casar(fora, [j["fora"]], 0.6)), None)
    if not j:
        return None
    agora = datetime.now(timezone.utc)
    # mesma conta de acompanhar.precos: desde a consulta (+10 s de atraso da The Odds API), nunca acima da última atualização
    idade = max(0.0, min((agora - j["gerado"]).total_seconds(), (agora - L["buscado"]).total_seconds() + 10))
    return dict(j, idade=idade) if idade <= cfg.get("aovivo_idade_max_seg", 60) else None


def _consultar(cfg, uso, L, sport_key, esporte, seg):
    mercs = MERCADOS[esporte]
    try:
        d, resta, _ = bot._get(f"/sports/{sport_key}/odds", {"apiKey": cfg["api_key"], "bookmakers": "pinnacle", "markets": ",".join(mercs),
                               "oddsFormat": "decimal", "commenceTimeTo": z(datetime.now(timezone.utc))})  # só os jogos já começados
    except Exception as e:
        cod = getattr(e, "code", "")
        print(f"lote {sport_key}: {type(e).__name__} {cod}", flush=True)
        if cod in (401, 429):
            confirmar._PAUSA["ate"] = time.monotonic() + (3600 if cod == 401 else 60)
        return
    L["jogos"], L["buscado"] = ler(d, esporte), datetime.now(timezone.utc)
    if d:  # resposta vazia não é cobrada
        uso["usadas"] += len(mercs)
        n = uso.setdefault("lote", {})
        if sport_key not in n:
            print(f"lote {sport_key}: {len(L['jogos'])} de {len(d)} jogo(s) com preço da Pinnacle, consulta a cada {seg:.0f} s; créditos {resta}", flush=True)
        n[sport_key] = n.get(sport_key, 0) + len(mercs)
        confirmar.ARQ.write_text(json.dumps(uso, ensure_ascii=False, indent=1), encoding="utf-8")
    L["vazias"] = 0 if L["jogos"] else L["vazias"] + 1
    if L["vazias"] >= 10:
        L["vazias"], L["pausa"] = 0, time.monotonic() + 1800
        print(f"lote {sport_key}: 10 consultas sem preço seguidas, pausa de 30 min", flush=True)
