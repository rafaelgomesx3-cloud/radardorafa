"""Confirmação ao vivo pela The Odds API: a aposta barrada por preço velho da Pinnacle ganha uma segunda chance com o preço
da própria Pinnacle gerado há segundos. Cada confirmação gasta 1 crédito; o máximo por dia fica em aovivo_confirma_dia."""
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bot
import coletor
from analista import casar

ARQ = Path(__file__).resolve().parent / "dados" / "confirmacoes_aovivo.json"
MERC = {("Futebol", "totals"): "alternate_totals", ("Futebol", "gols_1t"): "alternate_totals_h1", ("Futebol", "h2h"): "h2h",
        ("Futebol", "escanteios"): "alternate_totals_corners", ("Basquete", "totals"): "alternate_totals", ("Basquete", "h2h"): "h2h",
        ("Basquete", "spreads"): "alternate_spreads"}
# Pontos do time saiu em 22/12/2026 (pedido do usuário): em 21/12 a Pinnacle da The Odds API não trouxe a linha em quase
# todas as consultas desse mercado (crédito gasto sem resposta). Sem confirmação, a aposta com preço velho fica nas barradas.
# Com a chave paga ele volta (pedido do usuário): sobra crédito para tentar.
MERC_PAGO = {**MERC, ("Basquete", "pontos_time"): "alternate_team_totals"}


def merc_de(p):
    """Mercado da The Odds API para confirmar a aposta p, ou None se o mercado não é confirmado no plano atual."""
    return (MERC_PAGO if _COTA["pago"] else MERC).get((p["esporte"], p["mercado"]))
# vantagem falsa que cada minuto de atraso cria no Over do futebol (medido em 21/12/2026 com jogos ao vivo)
FALSO_MIN = {"totals": 0.016, "escanteios": 0.016, "gols_1t": 0.036}
_EVENTOS = {}  # sport_key -> (hora, lista de jogos); essa lista não gasta crédito
_PAUSA = {"ate": 0.0}
_COTA = {"ate": 0.0, "pago": None, "gratis": None}


def _uso():
    # o "dia" vira às 6h de Brasília: a noite da NBA conta inteira no mesmo dia
    dia = (datetime.now(bot.TZ_BR) - timedelta(hours=6)).date().isoformat()
    try:
        u = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        u = {}
    if u.get("dia") != dia:
        if u.get("dia"):  # fecha o dia anterior: sobra de segunda a quinta vai para o fim de semana e para os outros dias
            try:
                import semana
                semana.fechar(u["dia"], u.get("usadas", 0), bot.renovacao(bot.carregar_config(), datetime.fromisoformat(u["dia"]).date(), True))
            except Exception as e:
                print(f"sobra da semana: {type(e).__name__} {e}", flush=True)
        u = {"dia": dia, "usadas": 0, "futebol": 0, "jogos": {}, "log": u.get("log", [])}
    return u


def tetos(cfg, uso):
    """(consultas por dia, máximo do futebol, máximo por jogo). Com plano pago os limites crescem sozinhos."""
    agora = time.monotonic()
    if agora >= _COTA["ate"]:
        utc = datetime.now(timezone.utc)
        _COTA["ate"] = agora + min(1800, 86400 - (utc - utc.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() + 60)  # relê logo após 00:00 UTC
        _, resta, usada = bot._get("/sports", {"apiKey": cfg["api_key"]})  # não gasta crédito: só lê a cota
        hoje = datetime.fromisoformat(uso["dia"]).date()
        if int(float(resta)) + int(float(usada)) >= 5000:  # chave paga: aprende o dia em que a assinatura renova
            import semana
            semana.observar(int(float(usada)), hoje)
        _COTA["pago"] = bot.plano_pago(cfg, int(float(resta)), int(float(usada)), uso["usadas"], hoje)
        _COTA["gratis"] = bot.creditos_vivo(cfg, int(float(resta)), uso["usadas"], hoje, int(float(usada))) if cfg.get("odds_api_prioridade_vivo", True) else None
        if _COTA["pago"]:  # regra da sobra da semana: só com a chave paga (pedido do usuário)
            import semana
            semana.anotar(uso["dia"], _COTA["pago"]["vivo"])
        print(f"cota da The Odds API: {resta} restantes; ao vivo hoje: {uso['usadas']}/{_COTA['pago']['vivo'] if _COTA['pago'] else _COTA['gratis']}", flush=True)
    if _COTA["pago"]:
        n = _COTA["pago"]["vivo"]
        return n, int(n * 0.6), int(cfg.get("aovivo_confirma_jogo_pago", 12))
    if _COTA["gratis"] is not None:  # futebol até 60%: guarda parte para a noite da NBA
        return _COTA["gratis"], int(_COTA["gratis"] * 0.6), int(cfg.get("aovivo_confirma_jogo", 4))
    return int(cfg.get("aovivo_confirma_dia", 7)), int(cfg.get("aovivo_confirma_futebol", 4)), 2


def ev_descontado(p):
    """EV menos a vantagem falsa estimada do atraso (só o Over do futebol infla sempre para o mesmo lado)."""
    if p["esporte"] == "Futebol" and p["selecao"].startswith("Over "):
        return p["ev"] - FALSO_MIN.get(p["mercado"], 0) * (p.get("idade_justa") or 0) / 60
    return p["ev"]


def evento_api(cfg, p, agora):
    """O jogo da aposta na lista da The Odds API (não gasta crédito), ou None."""
    sk = p["sport_key"]
    import coletor
    if sk in coletor.SEM_ODDS_API:
        return None
    if sk not in _EVENTOS or agora - _EVENTOS[sk][0] > 1800:
        _EVENTOS[sk] = (agora, bot._get(f"/sports/{sk}/events", {"apiKey": cfg["api_key"]})[0])
    ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
    return next((e for e in _EVENTOS[sk][1] if casar(p["casa_time"], [e["home_team"]], 0.6) and casar(p["fora_time"], [e["away_team"]], 0.6)
                 and abs((datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) - ini).total_seconds()) <= 3 * 3600), None)


def vale_gastar(cfg, p):
    """O desconto é uma média: com crédito sobrando, consulta também quem ficou um pouco abaixo de zero. Isso não solta
    alerta sozinho: quem decide é o preço atual da Pinnacle."""
    if _COTA["pago"]:
        return p.get("idade_justa") is not None  # com a chave paga não há filtro antes do crédito
    return p.get("idade_justa") is not None and ev_descontado(p) > -cfg.get("aovivo_confirma_folga", 0.05)


def chance_justa(p, d, agora):
    """(chance justa, idade em segundos) da aposta p na resposta da The Odds API, ou None."""
    sel, m = p["selecao"], p["mercado"]
    alvo = merc_de(p)
    mk = next((k for b in d.get("bookmakers", []) if b.get("key") == "pinnacle" for k in b.get("markets", []) if k.get("key") == alvo), None)
    if not mk:
        return None
    idade = max(0.0, (agora - datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00"))).total_seconds())
    lado_de = lambda nome: "Draw" if nome == "Draw" else casar(nome, [p["casa_time"], p["fora_time"]], 0.6)
    odds, meu = {}, None
    if m == "h2h":
        odds, meu = {lado_de(o["name"]): o["price"] for o in mk["outcomes"]}, sel
        if len(odds) != (3 if p["esporte"] == "Futebol" else 2):
            return None
    elif m == "spreads":
        nome, linha = sel.rsplit(" ", 1)
        meu = nome
        for o in mk["outcomes"]:
            t = lado_de(o["name"])
            if t and abs(float(o["point"]) - (float(linha) if t == nome else -float(linha))) < 1e-6:
                odds[t] = o["price"]
    else:
        resto, linha = sel.rsplit(" ", 1)
        time_, meu = resto.rsplit(" ", 1) if m == "pontos_time" else (None, resto)
        for o in mk["outcomes"]:
            if abs(float(o["point"]) - float(linha)) < 1e-6 and (not time_ or lado_de(o.get("description") or "") == time_):
                odds[o["name"]] = o["price"]
    if meu not in odds or None in odds or len(odds) != (3 if m == "h2h" and p["esporte"] == "Futebol" else 2):
        return None
    return coletor._shin(odds)[meu], idade


def _atualizar(cfg, p, msg, pj, idade):
    """Aposta e mensagem com o preço justo novo."""
    ev = pj * p["odd"] - 1
    if p["esporte"] == "Futebol":
        frac = min(ev / (p["odd"] - 1) * cfg["fracao_kelly"], cfg.get("aovivo_aposta_maxima_pct", 0.02))
        stake, txt = cfg["banca"] * frac, f"{frac * 100:.1f}% da banca = R$ {cfg['banca'] * frac:.0f}"
    else:
        un = 0.5 if ev < 0.06 or p.get("tipo") == "Remontada" else 1.0 if ev < 0.10 else 1.5
        stake = un * cfg.get("unidade", 100)
        frac, txt = stake / cfg["banca"], f"{un:g} un = R$ {stake:.0f}"
    novo = dict(p, odd_justa=round(1 / pj, 3), ev=round(ev, 4), stake=round(stake, 2), stake_pct=round(frac, 4),
                idade_justa=round(idade), idade_velha=p.get("idade_justa"), confirmada=True)
    minima = 1 / pj * (1 + cfg.get("aovivo_ev_minimo", 0.03))
    linhas = [(f"EV {ev * 100:.1f}% · {txt}", b) if t.startswith("EV ") else (re.sub(r"mín [\d.]+", f"mín {minima:.2f}", t), b)
              for t, b in msg if not t.startswith("➕")]  # as outras linhas não foram confirmadas
    return novo, linhas


def cabe(cfg, p, pre, vivo):
    """Ainda há espaço nos tetos de exposição? Sem espaço o alerta não sairia: não gasta crédito."""
    return bot.livre_aovivo(cfg, p, pre, vivo)[0] >= cfg.get("unidade", 100) * 0.2


def tentar(cfg, cands, plan, pre=()):
    """Confirma as melhores candidatas [(aposta, mensagem)] dentro da cota do dia. Devolve as que viram alerta de verdade."""
    lote, agora = [c for c in cands if c[1]], time.monotonic()
    cands.clear()
    if not lote or not cfg.get("aovivo_confirma_dia", 7) or not cfg.get("api_key") or agora < _PAUSA["ate"]:
        return []
    uso, out = _uso(), []
    try:
        teto, teto_fut, teto_jogo = tetos(cfg, uso)
    except Exception as e:  # nunca imprime a URL: ela leva a chave
        print(f"cota da The Odds API: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        teto, teto_fut, teto_jogo = int(cfg.get("aovivo_confirma_dia", 7)), int(cfg.get("aovivo_confirma_futebol", 4)), 2
    for p, msg in sorted(lote, key=lambda c: -ev_descontado(c[0])):
        jogo, fut = p["evento_id"], p["esporte"] == "Futebol"
        if uso["usadas"] >= teto or (fut and uso["futebol"] >= teto_fut) or uso["jogos"].get(jogo, 0) >= teto_jogo:
            continue
        if not merc_de(p) or not vale_gastar(cfg, p) or repetida(p, plan) or bot.over15_antes(p, list(pre) + plan) or bot.contra_aberta(p, list(pre) + plan + [o[0] for o in out]):
            continue
        if fut and (p.get("tipo") == "Over à frente" or p.get("tipo") == "Intervalo" and p["selecao"] != "Over 1.5"):
            p["confirmacao"] = "intervalo: crédito só para Over 1.5"  # pedido do usuário, 26/12/2026
            continue
        if not bot.contra_pontos_pre(cfg, p, pre)[1]:
            continue  # pontos contra o pré-jogo com pouca folga na projeção: não alertaria, não gasta crédito
        if bot.cheio_basquete(cfg, p, plan + [o[0] for o in out]) or bot.mesmo_tipo_basquete(p, plan + [o[0] for o in out]):
            continue  # vagas do jogo no basquete, só do ao vivo (o pré-jogo conta à parte): cheio, ou o tipo (pontos / resultado) já tem aposta
        if not cabe(cfg, p, list(pre), plan + [o[0] for o in out]):
            p["confirmacao"] = "sem espaço no teto de exposição"
            continue
        try:
            sk = p["sport_key"]
            ev = evento_api(cfg, p, agora)
            if not ev:
                p["confirmacao"] = "jogo fora da The Odds API"
                continue
            d, resta, _ = bot._get(f"/sports/{sk}/events/{ev['id']}/odds", {"apiKey": cfg["api_key"], "bookmakers": "pinnacle",
                                   "markets": merc_de(p), "oddsFormat": "decimal"})
        except Exception as e:  # nunca imprime a URL: ela leva a chave
            cod = getattr(e, "code", "")
            print(f"confirmação ao vivo: {type(e).__name__} {cod}", flush=True)
            if cod in (401, 429):
                _PAUSA["ate"] = agora + 3600  # cota acabou ou chave recusada: não insiste
                break
            continue
        uso["usadas"] += 1
        uso["futebol"] += fut
        uso["jogos"][jogo] = uso["jogos"].get(jogo, 0) + 1
        r = chance_justa(p, d, datetime.now(timezone.utc))
        parado = any(x in str(p["minuto"]) for x in ("intervalo", "fim do", "técnico"))
        minimo = cfg.get("aovivo_ev_minimo", 0.03) if fut or parado else cfg.get("nba_ev_rolando", 0.06)
        maximo = cfg.get("desajuste_ev_maximo", 0.25) if "desajustada" in p["tipo"] else cfg.get("ev_maximo", 0.15)
        ev_novo = r and r[0] * p["odd"] - 1
        ok = bool(r and r[1] <= cfg.get("aovivo_idade_max_seg", 60) and minimo <= ev_novo <= maximo)
        p["confirmacao"] = "linha sem preço" if not r else f"EV {ev_novo * 100:.1f}% com preço de {r[1]:.0f} s"
        uso["log"] = (uso["log"] + [{"hora": datetime.now(timezone.utc).isoformat()[:19], "esporte": p["esporte"], "jogo": p["jogo"], "mercado": p["mercado"],
                      "selecao": p["selecao"], "odd": p["odd"], "ev_velho": p["ev"], "idade_velha": p.get("idade_justa"),
                      "ev_novo": None if not r else round(ev_novo, 4), "idade_nova": None if not r else round(r[1]), "alertou": ok}])[-300:]
        print(f"confirmação {uso['usadas']}/{teto}: {p['jogo']} {p['selecao']} @ {p['odd']} | EV {p['ev'] * 100:.1f}% -> {p['confirmacao']}"
              f" | {'ALERTA' if ok else 'segue barrada'} | créditos {resta}", flush=True)
        ARQ.write_text(json.dumps(uso, ensure_ascii=False, indent=1), encoding="utf-8")
        if ok:
            out.append(_atualizar(cfg, p, msg, *r))
    return out


def repetida(p, plan):
    """A mesma aposta já foi alertada (mesma linha, ou outra linha com o mesmo placar)?"""
    return any(x["evento_id"] == p["evento_id"] and bot.posicao(x) == bot.posicao(p)
               and (x["selecao"] == p["selecao"] or x.get("placar_alerta") == p.get("placar_alerta")) for x in plan)
