"""Bot de value bets: busca odds na The Odds API e aponta apostas com valor esperado positivo.

Uso direto:  python bot.py          (busca e imprime o ranking)
             python bot.py --demo   (usa dados fictícios, sem gastar requisições)
"""
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).parent
CONFIG = RAIZ / "config.json"
CACHE = RAIZ / "dados" / "ultima_busca.json"
API = "https://api.the-odds-api.com/v4"

NOMES_GRUPO = {
    "Soccer": "Futebol", "Basketball": "Basquete", "Tennis": "Tênis",
    "Mixed Martial Arts": "MMA", "Ice Hockey": "Hóquei", "American Football": "Futebol americano",
    "Baseball": "Beisebol", "Volleyball": "Vôlei", "Esports": "E-sports",
}


# país de cada campeonato (mesmos códigos dos arquivos em web/bandeiras; o site tem a lista igual em web/index.html)
PAIS_LIGA = {"soccer_epl": "gb-eng", "soccer_efl_champ": "gb-eng", "soccer_spl": "gb-sct", "soccer_spain_la_liga": "es",
             "soccer_italy_serie_a": "it", "soccer_germany_bundesliga": "de", "soccer_france_ligue_one": "fr",
             "soccer_netherlands_eredivisie": "nl", "soccer_portugal_primeira_liga": "pt", "soccer_belgium_first_div": "be",
             "soccer_turkey_super_league": "tr", "soccer_brazil_campeonato": "br", "soccer_brazil_serie_b": "br",
             "soccer_argentina_primera_division": "ar", "soccer_usa_mls": "us", "soccer_mexico_ligamx": "mx", "basketball_nba": "us",
             "soccer_uefa_champs_league": "eu", "soccer_uefa_europa_league": "eu", "soccer_uefa_europa_conference_league": "eu",
             "basketball_euroleague": "eu", "soccer_germany_bundesliga2": "de", "soccer_fa_cup": "gb-eng", "soccer_england_efl_cup": "gb-eng",
             "soccer_spain_copa_del_rey": "es", "soccer_italy_coppa_italia": "it", "soccer_germany_dfb_pokal": "de",
             "soccer_france_coupe_de_france": "fr", "soccer_portugal_taca": "pt", "soccer_netherlands_knvb_beker": "nl",
             "soccer_brazil_copa_do_brasil": "br", "soccer_belgium_cup": "be", "soccer_turkey_cup": "tr",
             "soccer_saudi_arabia_pro_league": "sa"}


def com_bandeira(liga, sport_key):
    """Nome do campeonato com o emoji da bandeira na frente (Telegram e push)."""
    if sport_key == "soccer_conmebol_copa_libertadores":
        return f"🌎 {liga}"
    c = PAIS_LIGA.get(sport_key)
    if not c:
        return liga
    if c.startswith("gb-"):  # Inglaterra e Escócia: bandeira preta + letras invisíveis
        return "\U0001F3F4" + "".join(chr(0xE0000 + ord(x)) for x in c.replace("-", "")) + f"\U000E007F {liga}"
    return "".join(chr(0x1F1E6 + ord(x) - 97) for x in c) + f" {liga}"


SEGREDOS_ENV = {"api_key": "ODDS_API_KEY", "whatsapp_numero": "WHATSAPP_NUMERO", "whatsapp_apikey": "WHATSAPP_APIKEY",
                "telegram_token": "TELEGRAM_TOKEN", "telegram_chat_id": "TELEGRAM_CHAT_ID", "ntfy_topico": "NTFY_TOPICO"}


def jogos_pedidos(args):
    """--jogos k123:basketball_nba,... (revisão imediata) -> ({evento_id}, {sport_key}); vazio ou estranho = todos os jogos."""
    itens = args[args.index("--jogos") + 1].split(",") if "--jogos" in args[:-1] else []
    if not itens or not all(re.fullmatch(r"k\d+:[a-z0-9_]+", x) for x in itens):
        return set(), set()
    return {x.split(":")[0] for x in itens}, {x.split(":")[1] for x in itens}


def carregar_config():
    """Lê config.json; variáveis de ambiente (segredos do GitHub) têm prioridade sobre as chaves."""
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    for campo, env in SEGREDOS_ENV.items():
        if os.environ.get(env):
            cfg[campo] = os.environ[env].strip()
    import fontes
    fontes.ligar(cfg)  # modelo de 30/12: "fontes_diretas": false desliga Unibet e Pinnacle em todos os programas
    return cfg


def publicar(res, cfg, pasta):
    """Grava os arquivos do site estático (GitHub Pages): resultado e critérios sem segredos."""
    pasta = Path(pasta)
    (pasta / "apostas.json").write_text(json.dumps(res, ensure_ascii=False), encoding="utf-8")
    publico = {k: v for k, v in cfg.items() if k not in SEGREDOS_ENV}
    publico.update(tem_chave=bool(cfg.get("api_key")), tem_whatsapp=bool(cfg.get("whatsapp_apikey")), tem_telegram=bool(cfg.get("telegram_token")))
    (pasta / "criterios.json").write_text(json.dumps(publico, ensure_ascii=False), encoding="utf-8")
    (pasta / "planilha.json").write_text(json.dumps(ler_planilha(), ensure_ascii=False), encoding="utf-8")
    if PLANILHA_CSV.exists():
        (pasta / "planilha.csv").write_bytes(PLANILHA_CSV.read_bytes())
    for nome in ("planilha_aovivo.json", "planilha_aovivo.csv", "planilha_tenis.json", "planilha_tenis_aovivo.json", "planilha_so_telegram.json", "planilha_sem_preco.json"):  # ao vivo (aovivo.py) e tênis (tenis.py)
        src = RAIZ / "dados" / nome
        (pasta / nome).write_bytes(src.read_bytes() if src.exists() else (b"[]" if nome.endswith(".json") else b""))


def _get(caminho, params):
    url = f"{API}{caminho}?{urllib.parse.urlencode(params)}"
    import fontes
    fontes.cortar(url)
    with urllib.request.urlopen(url, timeout=30) as r:
        restantes = r.headers.get("x-requests-remaining")
        usadas = r.headers.get("x-requests-used")
        return json.loads(r.read().decode("utf-8")), restantes, usadas


def escolher_esportes(cfg):
    """Lista de esportes ativos (essa chamada não gasta cota) cruzada com a config."""
    esportes, _, _ = _get("/sports", {"apiKey": cfg["api_key"]})
    ativos = {e["key"]: e for e in esportes if e.get("active") and not e.get("has_outrights")}
    escolhidos = [k for k in cfg["esportes_fixos"] if k in ativos]
    if cfg.get("incluir_tenis_ativo"):
        escolhidos += [k for k in ativos if k.startswith("tennis_") and k not in escolhidos]
    # ligas de reserva ocupam as vagas das principais que estão de férias; saem sozinhas quando elas voltam
    vagas = cfg["max_esportes_por_busca"] - len(escolhidos)
    escolhidos += [k for k in cfg.get("esportes_reserva", []) if k in ativos and k not in escolhidos][: max(vagas, 0)]
    return escolhidos[: cfg["max_esportes_por_busca"]], ativos


def prob_justa(outcomes):
    """Remove a margem da casa (normalização proporcional). outcomes: {nome: odd}."""
    inv = {n: 1 / o for n, o in outcomes.items() if o and o > 1}
    total = sum(inv.values())
    return {n: v / total for n, v in inv.items()} if total else {}


def analisar_evento(ev, cfg, grupo):
    """Devolve as value bets de um evento."""
    ref_key = cfg["casa_referencia"]
    minhas = set(cfg.get("minhas_casas") or [])
    apostas = []
    por_mercado = {}
    excluidas = set(cfg.get("casas_excluidas") or [])
    for bk in ev.get("bookmakers", []):
        if bk["key"] in excluidas or any(x in bk["key"] for x in excluidas):
            continue  # casa retirada pelo usuário (nem aposta nem entra no consenso)
        for m in bk.get("markets", []):
            odds = {}
            for o in m.get("outcomes", []):
                nome = o["name"] + (f" {o['point']:+g}" if "point" in o and m["key"] == "spreads"
                                    else f" {o['point']:g}" if "point" in o else "")
                odds[nome] = o["price"]
            por_mercado.setdefault(m["key"], {})[bk["key"]] = {"titulo": bk["title"], "odds": odds}

    for mercado, casas in por_mercado.items():
        if len(casas) < cfg["min_casas"]:
            continue
        # probabilidade justa: Pinnacle sem margem, ou consenso de todas as casas sem margem
        if ref_key in casas and len(casas[ref_key]["odds"]) >= 2:
            justa = prob_justa(casas[ref_key]["odds"])
            fonte = casas[ref_key]["titulo"]
        else:
            soma, cont = {}, {}
            for c in casas.values():
                for n, p in prob_justa(c["odds"]).items():
                    soma[n] = soma.get(n, 0) + p
                    cont[n] = cont.get(n, 0) + 1
            justa = {n: soma[n] / cont[n] for n in soma if cont[n] >= cfg["min_casas"]}
            tot = sum(justa.values())
            justa = {n: p / tot for n, p in justa.items()} if tot else {}
            fonte = "Consenso"
        if not justa:
            continue
        # resumo do mercado inteiro (todos os lados), usado no botão "Analisar com IA" do site
        melhores = {}
        for c in casas.values():
            for n, o in c["odds"].items():
                if o > melhores.get(n, {}).get("odd", 0):
                    melhores[n] = {"odd": o, "casa": c["titulo"]}
        info = {"referencia": fonte, "n_casas": len(casas),
                "odds_referencia": casas[ref_key]["odds"] if ref_key in casas else None,
                "prob_justa": {n: round(p, 4) for n, p in justa.items()},
                "melhores": melhores}
        for ck, c in casas.items():
            if ck == ref_key or (minhas and ck not in minhas):
                continue
            for nome, odd in c["odds"].items():
                p = justa.get(nome)
                if not p:
                    continue
                ev_pct = p * odd - 1
                na_faixa = cfg["odd_minima"] <= odd <= cfg["odd_maxima"]
                # odd desajustada: casa pagando bem acima do preço justo (erro de preço), mesmo fora da faixa
                desaj = (ev_pct >= cfg.get("desajuste_ev_minimo", 0.08)
                         and cfg.get("desajuste_odd_minima", 1.2) <= odd <= cfg.get("desajuste_odd_maxima", 10))
                if desaj and ev_pct > cfg.get("desajuste_ev_maximo", 0.25):
                    desaj = False  # EV irreal: quase sempre erro de dado (linha/jogo diferente), não oportunidade
                if not ((na_faixa and cfg["ev_minimo"] <= ev_pct <= cfg.get("ev_maximo", 0.15)) or desaj):
                    continue
                kelly = ev_pct / (odd - 1)
                teto = cfg["aposta_maxima_pct"] if na_faixa else cfg.get("desajuste_aposta_maxima_pct", 0.02)
                frac = min(kelly * cfg["fracao_kelly"], teto)
                melhor_outras = max((x["odds"].get(nome, 0) for x in casas.values()), default=odd)
                apostas.append({
                    "esporte": grupo, "liga": ev.get("sport_title", ""),
                    "jogo": f"{ev['home_team']} x {ev['away_team']}",
                    "inicio": ev["commence_time"], "mercado": mercado, "selecao": nome,
                    "casa": c["titulo"], "odd": odd, "odd_justa": round(1 / p, 3),
                    "prob": round(p, 4), "ev": round(ev_pct, 4),
                    "stake": round(cfg["banca"] * frac, 2), "stake_pct": round(frac, 4),
                    "unidades": round(cfg["banca"] * frac / cfg.get("unidade", cfg["banca"] / 100), 2),
                    "referencia": fonte, "n_casas": len(casas),
                    "e_melhor_odd": odd >= melhor_outras,
                    "evento_id": ev.get("id", ""), "sport_key": ev.get("sport_key", ""),
                    "casa_time": ev["home_team"], "fora_time": ev["away_team"],
                    "mercado_info": info, "desajustada": desaj,
                })
    return apostas


def fim_do_dia(cfg, agora=None):
    """Até quando um jogo ainda é "do dia" no pré-jogo: as 2h da madrugada seguinte (pedido do usuário, 25/12/2026: os jogos da
    NBA da meia-noite ficavam sem análise). Tetos em R$ e vagas do basquete seguem pela data do jogo (dia_br)."""
    br = (agora or datetime.now(timezone.utc)).astimezone(TZ_BR)
    fim = br.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1, hours=cfg.get("dia_vai_ate_hora", 0))
    return (fim - timedelta(seconds=1)).astimezone(timezone.utc)


def buscar(cfg):
    import fontes
    if fontes.SO_PAGAS[0]:  # sem a The Odds API: tudo vem do coletor
        return montar_resultado([], 0, [], None, None, [], demo=False)
    if not cfg.get("api_key"):
        raise RuntimeError("Coloque sua chave da The Odds API em config.json (campo api_key).")
    if not cfg.get("busca_paga_1x2", False):
        # o 1x2 vem de graça da Unibet/Pinnacle (coletor); a cota vai para consultas dirigidas (odds_api_melhor_preco)
        try:
            _, restantes, usadas = _get("/sports", {"apiKey": cfg["api_key"]})  # não gasta cota: só lê quanto resta
        except Exception as e:
            return montar_resultado([], 0, [], None, None, [f"cota: {type(e).__name__}"], demo=False)
        return montar_resultado([], 0, [], restantes, usadas, [], demo=False)
    chaves, ativos = escolher_esportes(cfg)
    apostas, eventos, restantes, usadas, erros = [], 0, None, None, []
    params = {"apiKey": cfg["api_key"], "regions": cfg["regioes"], "markets": cfg["mercados"],
              "oddsFormat": "decimal", "dateFormat": "iso"}
    if cfg.get("somente_jogos_do_dia", True):  # só jogos que começam hoje (horário de Brasília)
        agora = datetime.now(timezone.utc)
        fim = fim_do_dia(cfg)
        params["commenceTimeFrom"] = agora.strftime("%Y-%m-%dT%H:%M:%SZ")
        params["commenceTimeTo"] = fim.strftime("%Y-%m-%dT%H:%M:%SZ")
    for k in chaves:
        try:
            dados, restantes, usadas = _get(f"/sports/{k}/odds", params)
        except Exception as e:  # um esporte com erro não derruba a busca
            erros.append(f"{k}: {e}")
            continue
        grupo = NOMES_GRUPO.get(ativos[k].get("group", ""), ativos[k].get("group", ""))
        for ev in dados:
            eventos += 1
            apostas += analisar_evento(ev, cfg, grupo)
    return montar_resultado(apostas, eventos, chaves, restantes, usadas, erros, demo=False)


def montar_resultado(apostas, eventos, chaves, restantes, usadas, erros, demo):
    apostas.sort(key=lambda a: a["ev"], reverse=True)
    res = {
        "atualizado": datetime.now(timezone.utc).isoformat(), "demo": demo,
        "eventos_analisados": eventos, "esportes": chaves, "apostas": apostas,
        "cota_restante": restantes, "cota_usada": usadas, "erros": erros,
    }
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


ALERTADOS = RAIZ / "dados" / "alertados.json"
PLANILHA = RAIZ / "dados" / "planilha.json"
PLANILHA_CSV = RAIZ / "dados" / "planilha.csv"
PRE_CORTADAS = RAIZ / "dados" / "pre_cortadas.json"


def ler_planilha():
    return json.loads(PLANILHA.read_text(encoding="utf-8")) if PLANILHA.exists() else []


GRUPO_CONFLITO = {"h2h": "resultado", "spreads": "resultado", "totals": "gols", "btts": "gols",
                  "h2h_1t": "resultado_1t", "spreads_1t": "resultado_1t"}
_GEN_TIME = {"fc", "cf", "sc", "ac", "afc", "cd", "ud", "sd", "rc", "rcd", "ss", "as", "us", "fk", "sk", "bk", "bc", "kk",
             "club", "de", "del", "the", "1.", "real", "athletic", "sporting", "city", "united"}


def chave_jogo(a):
    """Identifica o jogo independente da fonte (The Odds API, Kambi): dia + 1º nome forte de cada time."""
    import unicodedata
    def forte(nome):
        t = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode().lower().replace("-", " ").split()
        t = [x for x in t if x not in _GEN_TIME and len(x) >= 3] or t
        return t[0][:3] if t else ""  # 3 letras: "Man Utd" e "Manchester United" viram o mesmo time
    return (_dia_chave(a.get("inicio")), forte(a.get("casa_time")), forte(a.get("fora_time")))


def _dia_chave(inicio):
    """Dia do jogo para a chave: data de (início - 10h UTC). As fontes divergem alguns minutos no horário (20:06, 20:11,
    20:14 no mesmo jogo); com a data UTC pura, um jogo das 00:00 UTC (NBA, Brasileirão) virava dois quando uma fonte
    dava 23:58. Às 10:00 UTC quase não começa jogo, então o corte do dia fica ali."""
    if not inicio:
        return ""
    try:
        return (datetime.fromisoformat(inicio.replace("Z", "+00:00")) - timedelta(hours=10)).date().isoformat()
    except ValueError:
        return inicio[:10]


def posicao(p):
    """Mesma aposta em linhas diferentes = mesma posição (Over 108.5 e Over 110.5; Nets -1.5 e -2.5)."""
    return (chave_jogo(p), p["mercado"], re.sub(r"\s*[+-]?\d+(\.\d+)?$", "", p["selecao"]))


def marcar_extras(plan):
    """Linha principal x linhas extras: em cada posição, a de maior EV é a principal; as outras ganham extra=True.
    Linhas extras do mesmo jogo andam juntas (ganham ou perdem juntas), então as estatísticas contam só a principal."""
    grupos = {}
    for p in plan:
        grupos.setdefault(posicao(p), []).append(p)
    for ps in grupos.values():
        princ = max(ps, key=lambda x: (x.get("ev") or 0, -ps.index(x)))
        for p in ps:
            p["extra"] = p is not princ
    return plan


def sem_duplicatas(plan, chave=lambda p: (p.get("evento_id"), p["mercado"], p["selecao"])):
    """Tira linhas repetidas (a mesma aposta duas vezes). Elas aparecem quando duas rodadas gravam a planilha ao mesmo
    tempo e o git junta os dois blocos do JSON. Fica a que já tem resultado; empate = a primeira."""
    melhor = {}
    for i, p in enumerate(plan):
        k = chave(p)
        if k not in melhor or (plan[melhor[k]]["resultado"] == "pendente" and p["resultado"] != "pendente"):
            melhor[k] = i
    manter = set(melhor.values())
    out = [p for i, p in enumerate(plan) if i in manter]
    if len(out) != len(plan):
        print(f"Planilha: {len(plan) - len(out)} linha(s) duplicada(s) removida(s)")
    return out


def cheio_basquete(cfg, p, plan):
    """Regra do usuário (22/12/2026): no máximo 2 apostas por jogo de basquete (basquete_max_jogo),
    pré-jogo e ao vivo contados separados desde 23/12/2026 (quem chama passa só a planilha do seu lado),
    contando cada linha, no mesmo mercado ou em mercados diferentes."""
    if p.get("esporte") != "Basquete":
        return False
    ch = chave_jogo(p)
    return sum(x.get("esporte") == "Basquete" and chave_jogo(x) == ch for x in plan) >= int(cfg.get("basquete_max_jogo", 2))


def tipo_basquete(p):
    """"pontos" (over/under do jogo, do time ou do tempo) ou "resultado" (vencedor e handicap)."""
    return "pontos" if {"Over", "Under"} & set(p["selecao"].split()) else "resultado"


def mesmo_tipo_basquete(p, plan):
    """O jogo já tem aposta de basquete do mesmo tipo? (o valor daquele tipo já foi usado)"""
    if p.get("esporte") != "Basquete":
        return False
    ch, t = chave_jogo(p), tipo_basquete(p)
    return any(x.get("esporte") == "Basquete" and chave_jogo(x) == ch and tipo_basquete(x) == t for x in plan)


def escolher_basquete(cfg, cands, plan, ev=lambda p: p.get("ev") or 0, pode=lambda p, aceitas: True):
    """Regra do usuário (22/12/2026) para as vagas de cada jogo de basquete. cands = apostas novas aprovadas; plan = as que
    já saíram. 1ª vaga: maior EV. Seguinte: o outro tipo; repete o tipo só sem outra opção ou com EV basquete_mesmo_tipo_ev
    acima dela, e nunca se o tipo já tinha aposta antes (o valor já foi usado). Devolve as escolhidas, por EV.
    Desde 23/12/2026 (basquete_um_por_tipo): no máximo 1 de pontos + 1 de resultado, nunca repete o tipo. É teto, não meta:
    só entra o que já passou no método; vaga sem candidata aprovada fica vazia."""
    n, folga = int(cfg.get("basquete_max_jogo", 2)), cfg.get("basquete_mesmo_tipo_ev", 0.02)
    jogos, out = {}, []
    for p in sorted(cands, key=lambda p: -ev(p)):
        jogos.setdefault(chave_jogo(p), []).append(p)
    for ch, fila in jogos.items():
        antes = [x for x in plan if x.get("esporte") == "Basquete" and chave_jogo(x) == ch]
        usados, aceitas = {tipo_basquete(x) for x in antes}, []
        while len(antes) + len(aceitas) < n:
            livres = [p for p in fila if not any(p is x for x in aceitas) and tipo_basquete(p) not in usados and pode(p, aceitas)]
            if not livres:
                break
            tem = {tipo_basquete(x) for x in aceitas}
            outro = next((p for p in livres if tipo_basquete(p) not in tem), None)
            mesmo = next((p for p in livres if tipo_basquete(p) in tem), None)
            if cfg.get("basquete_um_por_tipo", True):
                mesmo = None
                if outro is None:
                    break
            aceitas.append(mesmo if outro is None or (mesmo and ev(mesmo) - ev(outro) >= folga - 1e-9) else outro)
        out += aceitas
    return sorted(out, key=lambda p: -ev(p))


def dividir_basquete(cfg, novas):
    """Apostas novas do mesmo tipo no mesmo jogo dividem o valor de uma só (o da 1ª, de maior EV)."""
    grupos = {}
    for p in novas:
        grupos.setdefault((chave_jogo(p), tipo_basquete(p)), []).append(p)
    for ps in grupos.values():
        if len(ps) > 1:
            parte = ps[0]["stake"] / len(ps)
            for p in ps:
                p["stake_inteiro"], p["stake"] = p["stake"], round(min(p["stake"], parte), 2)
                p["stake_pct"] = round(p["stake"] / cfg["banca"], 4)


def anotar_cortadas(ps, motivo="vagas do jogo"):
    """Basquete pré-jogo cortado pelas vagas do jogo ou do dia: só anota (sem resultado), para comparar com a regra antiga."""
    try:
        d = json.loads(PRE_CORTADAS.read_text(encoding="utf-8")) if PRE_CORTADAS.exists() else []
        vistas = {chave_fech(p) for p in d}
        novas = [dict(p, cortada_por=motivo) for p in ps if chave_fech(p) not in vistas]
        if novas:
            PRE_CORTADAS.write_text(json.dumps(d + novas, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"cortadas do basquete: {e}")


def limite_linhas(cfg, p):
    """Regra do projeto: a mesma aposta (posição) entra em no máximo N linhas (padrão 2) nos esportes da lista e nos
    mercados novos do futebol (handicap, gols por time, 1º tempo), que têm muitas linhas quase iguais."""
    if (p.get("esporte", "Futebol") not in cfg.get("linhas_max_esportes", ["Basquete"])
            and p["mercado"] not in cfg.get("linhas_max_mercados", ["spreads", "gols_time", "gols_1t", "spreads_1t"])):
        return None
    return int(cfg.get("linhas_max_por_aposta", 2))


def limitar_linhas(plan, cfg, agora=None):
    """Corta as linhas além do limite em cada posição. Só tira pendentes de jogos que ainda não começaram (as de maior
    EV ficam); histórico não mexe. Devolve (plano, chaves cortadas)."""
    agora = agora or datetime.now(timezone.utc)
    futura = lambda p: p["resultado"] == "pendente" and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) > agora
    grupos = {}
    for p in plan:
        if limite_linhas(cfg, p) is not None:
            grupos.setdefault(posicao(p), []).append(p)
    cortar = []
    for ps in grupos.values():
        n = limite_linhas(cfg, ps[0])
        if len(ps) <= n:
            continue
        fixas = [p for p in ps if not futura(p)]
        livres = max(0, n - len(fixas))
        cortar += sorted([p for p in ps if futura(p)], key=lambda p: -(p.get("ev") or 0))[livres:]
    if cortar:
        print(f"Planilha: {len(cortar)} linha(s) além do limite de linhas por aposta removida(s)")
    ids = {id(p) for p in cortar}
    return [p for p in plan if id(p) not in ids], {(p["evento_id"], p["mercado"], p["selecao"]) for p in cortar}


def ev_pinnacle(a):
    """EV só com o preço justo da Pinnacle, sem o perfil da NBA: a mesma conta do selo confirmada/descartada do analista."""
    import analista
    mi = a.get("mercado_info") or {}
    p = (analista.prob_shin(mi.get("odds_referencia") or {}) or {}).get(a["selecao"]) or a["prob"]
    return round((p * a["odd"] - 1) * mi.get("fator_ev", 1), 4)


def _sem_margem(odds):
    """Probabilidades justas por três contas clássicas: multiplicativa, aditiva e potência."""
    inv = [1 / o for o in odds]
    soma, n = sum(inv), len(inv)
    a, b = 0.2, 5.0
    for _ in range(60):  # potência: acha k com soma(inv ** k) = 1
        k = (a + b) / 2
        a, b = (k, b) if sum(x ** k for x in inv) > 1 else (a, k)
    return [x / soma for x in inv], [x - (soma - 1) / n for x in inv], [x ** k for x in inv]


def ev_minimo_metodos(a):
    """Menor EV da aposta entre as contas de tirar a margem da Pinnacle (Shin e as três acima). None = sem os preços da
    Pinnacle para conferir (chutes e finalizações, que usam modelo próprio)."""
    mi = a.get("mercado_info") or {}
    ref = mi.get("odds_referencia") or {}
    if a.get("por_modelo") or a["selecao"] not in ref or len(ref) < 2 or any(not o or o <= 1 for o in ref.values()):
        return None
    i = list(ref).index(a["selecao"])
    evs = [(p[i] * a["odd"] - 1) * mi.get("fator_ev", 1) for p in _sem_margem(list(ref.values()))]
    return round(min(evs + [ev_pinnacle(a)]), 4)


def valor_em_todos_metodos(apostas, cfg):
    """Pré-jogo de futebol e basquete: só segue a aposta com o EV mínimo em todas as contas. Vale até a odd
    valor_todos_metodos_odd_max; acima dela só anota ev_min_metodos (no backtest o corte não ajudou nas zebras)."""
    if not cfg.get("valor_todos_metodos", True):
        return apostas
    out = []
    for a in apostas:
        if a.get("esporte") in ("Futebol", "Basquete"):
            ev = ev_minimo_metodos(a)
            if ev is not None:
                a["ev_min_metodos"] = ev
                if ev < cfg["ev_minimo"] and a["odd"] <= cfg.get("valor_todos_metodos_odd_max", 4.0):
                    continue
        out.append(a)
    if len(out) != len(apostas):
        print(f"Valor em todas as contas: {len(apostas) - len(out)} aposta(s) reprovada(s)")
    return out


def confirmadas_basquete(apostas, cfg):
    """Basquete pré-jogo: só segue a aposta com valor também contra a Pinnacle pura, em qualquer mercado."""
    if not cfg.get("basquete_so_fortes", True):
        return apostas
    out = []
    for a in apostas:
        if a.get("esporte") == "Basquete":
            a["ev_pinnacle"] = ev_pinnacle(a)
            if a["ev_pinnacle"] < cfg["ev_minimo"]:
                continue
        out.append(a)
    if len(out) != len(apostas):
        print(f"Basquete: {len(apostas) - len(out)} aposta(s) sem valor contra a Pinnacle fora da planilha")
    return out


def pos_escalacao(cfg, espera=time.sleep, relogio=lambda: datetime.now(timezone.utc)):
    """Indicações da NBA depois da escalação (pedido do usuário, 22/12/2026): com a lista oficial dos dois times publicada e o
    preço da Pinnacle RENOVADO (a cópia dela pode ter até 15 min e ser anterior à escalação), procura valor na Unibet com as
    mesmas regras do pré-jogo. Sem lista ou sem preço novo até 7 min antes do jogo, não indica nada. Só site."""
    import fontes
    if not cfg.get("nba_pos_escalacao", True) or fontes.SO_PAGAS[0] and not fontes.PRE_NBA[0]:  # sem preço de antes do jogo
        return 0
    import analista
    import coletor
    ini = lambda e: datetime.fromisoformat(e["start"].replace("Z", "+00:00"))
    minutos = lambda e: (ini(e) - relogio()).total_seconds() / 60
    novas = coletor._novas(basquete=True)  # modelo de 30/12: a leitura paga só sai depois da escalação (nba_pre.py)
    if novas:
        import nba_pre
        sk = "basketball_nba"
        jogos = [{"id": e["id"], "homeName": e["home_team"], "awayName": e["away_team"], "start": e["commence_time"]} for e in nba_pre.agenda(sk)]
        if not nba_pre.vez(sk, "escalacao", relogio()):
            print("pós-escalação: este horário não está entre os 3 do dia, nada gasto", flush=True)
            return 0
    else:
        jogos = coletor.kambi_eventos("basketball/nba")
    jogos = [e for e in jogos if 7 <= minutos(e) <= 35]
    if not jogos:
        return 0
    pin_id = next(l[1] for l in coletor.LIGAS_BASQ if l[0] == "NBA")
    url, maxima = f"{coletor.PIN}/leagues/{pin_id}/markets/straight", cfg.get("nba_pos_escalacao_idade_seg", 180)
    fresco = lambda: bool(novas) or coletor.IDADE.get(url) is not None and coletor.IDADE[url] <= maxima
    while True:
        if fontes.SO_PAGAS[0]:   # sem o site da NBA: valem os desfalques da balldontlie, que a análise lê
            prontos = jogos
            break
        try:
            analista._LISTA_NBA.clear()
            lista = analista.lista_nba(jogos[0]["start"])
        except Exception as e:
            print(f"pós-escalação: lista da NBA: {e}", flush=True)
            lista = {}
        tem = lambda nome: any(nome.endswith(k) and v["ativos"] for k, v in lista.items())
        prontos = [e for e in jogos if tem(e["homeName"]) and tem(e["awayName"])]
        try:
            None if novas else coletor._json(url)
        except Exception as e:
            coletor.IDADE.pop(url, None)
            print(f"pós-escalação: Pinnacle: {e}", flush=True)
        acaba = min(minutos(e) for e in jogos) < 7.8
        if prontos and fresco() and (len(prontos) == len(jogos) or acaba):
            break
        if acaba:
            print(f"pós-escalação: sem indicação ({len(prontos)}/{len(jogos)} jogo(s) com lista oficial; preço da Pinnacle com {coletor.IDADE.get(url)} s)", flush=True)
            return 0
        espera(45)
    if novas:
        nba_pre.MODO[0] = "escalacao"
        nba_pre._LEIT.pop(sk, None)
    try:
        extra, _, erros = coletor.buscar_gratis(cfg, so_hoje=False, so_ligas={"NBA"}, ate_min=35)
        if novas:
            print(f"fechamento (CLV): {nba_pre.guardar_fechamento(ler_planilha())} aposta(s) da NBA", flush=True)
    finally:
        if novas:
            nba_pre.MODO[0] = None
    for e in erros:
        print("ERRO", e)
    if not fresco():
        print("pós-escalação: o preço da Pinnacle voltou velho, sem indicação", flush=True)
        return 0
    ids = {f"k{e['id']}" for e in prontos}
    extra = [dict(a, busca="pos_escalacao") for a in extra if a["evento_id"] in ids]
    extra = valor_em_todos_metodos(confirmadas_basquete(extra, cfg), cfg)
    res = {"atualizado": relogio().isoformat(), "apostas": extra, "erros": []}
    if extra:
        analista.INICIO = time.monotonic()  # o tempo de espera não conta no limite da análise
        analista.enriquecer(res, cfg, revisao=True, escalacao=True)
        import odd_alta
        extra = res["apostas"] = resolver_conflitos(odd_alta.filtrar_pre(res["apostas"], cfg, ler_planilha()), ler_planilha())
    n = registrar_planilha(res) if extra else 0
    print(f"pós-escalação: {len(prontos)} jogo(s), {len(extra)} com valor, {n} indicada(s) no site", flush=True)
    return n


def mais_fortes_basquete(plan, cfg, agora=None, rodada=None):
    """Basquete pré-jogo: 1 linha por posição, basquete_max_jogo por jogo e basquete_max_dia por dia, pela ordem do EV contra
    a Pinnacle (as barradas pela IA com fato concreto vão para o fim); a escolha dentro do jogo é de escolher_basquete. Jogo que já começou e aposta já
    avisada no Telegram não saem e ocupam vaga. Devolve (plano, chaves cortadas)."""
    if not cfg.get("basquete_so_fortes", True):
        return plan, set()
    agora = agora or datetime.now(timezone.utc)
    try:
        avisadas = set(json.loads(ALERTADOS.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        avisadas = set()
    basq = [p for p in plan if p.get("esporte") == "Basquete"]
    # só disputa vaga a aposta registrada NESTA rodada: a de rodada anterior já está no site (o usuário pode ter apostado)
    rodada = (rodada or agora).isoformat()
    livre = lambda p: (p["resultado"] == "pendente" and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) > agora
                       and f"{p['jogo']}|{p['mercado']}|{p['selecao']}" not in avisadas and (p.get("registrada") or "") >= rodada)
    pos, dia = set(), {}

    def ocupa(p):
        pos.add(posicao(p))
        dia[dia_br(p)] = dia.get(dia_br(p), 0) + 1
    for p in basq:
        if not livre(p):
            ocupa(p)
    teto_dia, pos_esc = int(cfg.get("basquete_max_dia", 5)), lambda p: p.get("busca") == "pos_escalacao"
    # pós-escalação da NBA: vagas EXTRAS além das normais (usuário, 22/12/2026: nada fica reservado, para não perder oportunidade)
    extras = int(cfg.get("nba_pos_escalacao_vagas", 2)) if cfg.get("nba_pos_escalacao", True) else 0
    antes = {}  # dia -> apostas que não são pós-escalação
    for p in basq:
        if not livre(p) and not pos_esc(p):
            antes[dia_br(p)] = antes.get(dia_br(p), 0) + 1

    # EXCEÇÃO (usuário, 29/12/2026): em dia com EuroLeague E NBA, até basquete_max_dia_duas no TOTAL, com as da escalação dentro
    duas, teto_duas = {}, int(cfg.get("basquete_max_dia_duas", 0))

    def dia_das_duas(d):
        if d not in duas:
            import nba_pre
            duas[d] = teto_duas > 0 and len(nba_pre.ligas_do_dia(d, basq)) == len(nba_pre.LIGAS)
        return duas[d]

    def tem_vaga(p):
        d = dia_br(p)
        if dia_das_duas(d):
            return dia.get(d, 0) < teto_duas
        return dia.get(d, 0) < teto_dia + extras if pos_esc(p) else antes.get(d, 0) < teto_dia
    disputa = [p for p in basq if livre(p)]
    # apostas anteriores à regra não têm ev_pinnacle: saem, e voltam na coleta se ainda valerem
    boas = [p for p in disputa if p.get("ev_pinnacle") is not None and p["ev_pinnacle"] >= cfg["ev_minimo"] and posicao(p) not in pos]
    nota = lambda p: p["ev_pinnacle"] - (1 if p.get("ia_barrou") and p.get("ia_fato") else 0)
    escolhidas = escolher_basquete(cfg, boas, [p for p in basq if not livre(p)], nota,
                                   lambda p, ac: all(posicao(p) != posicao(x) for x in ac))
    ficam = []
    for p in escolhidas:
        if tem_vaga(p):
            ocupa(p)
            if not pos_esc(p):
                antes[dia_br(p)] = antes.get(dia_br(p), 0) + 1
            ficam.append(p)
    dividir_basquete(cfg, ficam)
    cortar = [p for p in disputa if not any(p is x for x in ficam)]
    anotar_cortadas([p for p in boas if not any(p is x for x in escolhidas)])
    anotar_cortadas([p for p in escolhidas if not any(p is x for x in ficam)], "vagas do dia")
    if cortar:
        print(f"Basquete: {len(cortar)} aposta(s) fora das mais fortes do dia")
    ids = {id(p) for p in cortar}
    return [p for p in plan if id(p) not in ids], {(p["evento_id"], p["mercado"], p["selecao"]) for p in cortar}


def jogos_futebol_dia(dia):
    """Quantos jogos das nossas ligas o robô conhece no dia (dados/favoritos.json), sem consulta."""
    try:
        return sum(bool(v.get("inicio")) and dia_br(v) == dia for v in json.loads((Path(__file__).resolve().parent / "dados" / "favoritos.json").read_text(encoding="utf-8")).values())
    except (OSError, ValueError, AttributeError):
        return 0


def vagas_futebol(cfg, dia):
    """({período: vagas}, hora em que começa a noite) do dia, ou (None, 18) = vale futebol_max_dia. Sábado e domingo: futebol_fim_semana.
    Terça e quarta CHEIAS (usuário, 01/01/2027: "5 de tarde e 3 a noite"): futebol_meio_semana. Cheia = jogos_min jogos ou mais, as rodadas de Champions (9 por dia; as comuns têm até 5).
    Elas jogam às 14h45 e às 17h de Brasília: ali a noite começa às 17h, senão as 3 vagas nunca seriam usadas. O que vier de manhã conta na tarde."""
    semana, meio = datetime.fromisoformat(dia).weekday(), cfg.get("futebol_meio_semana")
    if semana >= 5 and cfg.get("futebol_fim_semana"):
        return cfg["futebol_fim_semana"], 18
    if semana in (1, 2) and meio and jogos_futebol_dia(dia) >= meio["jogos_min"]:
        return {"tarde": meio["tarde"], "noite": meio["noite"]}, meio["noite_desde"]
    return None, 18


def mais_fortes_futebol(plan, cfg, agora):
    """Futebol pré-jogo no modelo de 30/12/2026: futebol_max_dia apostas por dia, pelo EV. Só a registrada nesta rodada disputa vaga: a que já está no
    site fica. De 20 a 28/12/2026 o dia mais cheio teve 7: o teto não teria cortado nenhuma. Devolve (plano, chaves cortadas).
    Sábado e domingo (usuário, 01/01/2027: "5 de manhã, 5 de tarde e 3 à noite"): futebol_fim_semana = máximo por período, não meta. Vaga que sobra
    fica vazia ("não passe pra tarde"). As que passam das 7 de sempre ficam marcadas (alem_das_7), para medir separado.
    Liga Saudita (usuário, 01/01/2027: "até 3 tips pre live da arábia, com as regras atuais"): vagas próprias por dia (futebol_vagas_liga), não usa as das outras."""
    import fontes
    if not fontes.LIGADO[0] or not cfg.get("futebol_max_dia"):
        return plan, set()
    nova = lambda p: p["resultado"] == "pendente" and p.get("registrada") == agora.isoformat()
    proprias = cfg.get("futebol_vagas_liga") or {}
    fut = [p for p in plan if p.get("esporte") == "Futebol"]
    comum, dia, usadas, fora = int(cfg["futebol_max_dia"]), {}, {}, []
    regra = {d: vagas_futebol(cfg, d) for d in {dia_br(p) for p in fut}}

    def periodo(p):
        h, (vagas, noite) = (datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) - timedelta(hours=3)).hour, regra[dia_br(p)]
        return "noite" if h >= noite else "manha" if h < 12 and "manha" in (vagas or ()) else "tarde"

    def entra(p):
        d = dia_br(p)
        if p.get("sport_key") in proprias:
            usadas[d, p["sport_key"]] = usadas.get((d, p["sport_key"]), 0) + 1
            return
        dia[d] = dia.get(d, 0) + 1
        usadas[d, periodo(p)] = usadas.get((d, periodo(p)), 0) + 1
        if nova(p) and dia[d] > comum:
            p["alem_das_7"] = True
    for p in sorted(fut, key=lambda p: (nova(p), -(p.get("ev_ajustado") or p["ev"]))):
        d = dia_br(p)
        vagas = regra[d][0]
        if not nova(p):
            entra(p)
        elif p.get("sport_key") in proprias:
            (fora.append if usadas.get((d, p["sport_key"]), 0) >= proprias[p["sport_key"]] else entra)(p)
        elif usadas.get((d, periodo(p)), 0) >= vagas[periodo(p)] if vagas else dia.get(d, 0) >= comum:
            fora.append(p)
        else:
            entra(p)
    if fora:
        anotar_cortadas(fora, "vagas do dia")
        print(f"Futebol: {len(fora)} aposta(s) além das vagas do dia, só anotada(s)")
    ids = {id(p) for p in fora}
    return [p for p in plan if id(p) not in ids], {(p["evento_id"], p["mercado"], p["selecao"]) for p in fora}


def unificar_inicio(plan, ref=()):
    """Um horário só por jogo: o mais citado entre as linhas do jogo (e da planilha de referência), empate = o mais cedo.
    O horário que a fonte deu fica em inicio_fonte."""
    from collections import Counter
    horas = {}
    for p in list(ref) + list(plan):
        if p.get("inicio"):
            horas.setdefault(chave_jogo(p), Counter())[p.get("inicio_fonte") or p["inicio"]] += 1
    for p in plan:
        c = horas.get(chave_jogo(p))
        if not c or not p.get("inicio"):
            continue
        certo = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        if p["inicio"] != certo:
            p.setdefault("inicio_fonte", p["inicio"])
            p["inicio"] = certo
    return plan


FECHAMENTO = RAIZ / "dados" / "fechamento.json"


DISPONIBILIDADE = RAIZ / "dados" / "disponibilidade.json"


def aplicar_disponibilidade(plan):
    """A odd ainda estava na Unibet 5 e 15 min depois do alerta? (conferida pelo monitor ao vivo). Mede se o valor
    anotado dava para pegar de verdade: boa parte do valor vem da Kambi demorar a corrigir, e isso dura pouco."""
    try:
        disp = json.loads(DISPONIBILIDADE.read_text(encoding="utf-8"))
    except Exception:
        return plan
    for p in plan:
        d = disp.get(chave_fech(p))
        if not d or d.get("registrada") != p.get("registrada"):
            continue  # sem medida, ou medida de quando a aposta entrou antes, saiu e voltou
        for k in ("5", "15"):
            if k in d:
                odd = d[k].get("odd")
                p[f"odd_{k}min"] = odd
                p[f"disp_{k}min"] = bool(odd and odd >= p["odd"] - 0.005)
                p[f"min_conf_{k}"] = d[k].get("min")
        if "firme" in d:  # teste silencioso do basquete pré-jogo: odd até 2,00 e valor de pé 15+ min depois
            ev = d["firme"].get("ev")
            p["ev_15min"] = ev
            p["valor_durou"] = bool(ev is not None and ev >= 0.02)
            p["teste_firme"] = bool(p["valor_durou"] and p["odd"] <= 2.0)
    return plan


def chave_fech(p):
    return f"{p.get('evento_id')}|{p['mercado']}|{p['selecao']}"


FECH_PRECO_MAX = 60                       # minutos antes do jogo: preço mais velho que isto não é fechamento
FECH_FONTE_NOVA = "2026-12-29T12"         # desde aqui o futebol vem da API-Football, que relê as odds a cada ~4 h


def fechamento_vale(p, f):
    """O preço guardado é mesmo de perto do jogo? No futebol desde 29/12/2026 só se a hora da fonte provar: sem ela o "fechamento" repetia o preço do alerta
    (10 de 24 iguais, contra 4 de 60 antes) e o CLV virava cópia do valor anotado."""
    if p.get("esporte") != "Futebol" or "preco_min" not in f and f.get("capturada", "") < FECH_FONTE_NOVA:
        return True
    return f.get("preco_min") is not None and f["preco_min"] <= FECH_PRECO_MAX


def aplicar_fechamento(plan):
    """CLV: compara a odd anotada com a odd justa da Pinnacle no fechamento (capturada pelo monitor ao vivo ~10 min
    antes do jogo). clv = odd anotada / odd justa de fechamento - 1. CLV positivo de forma consistente é o melhor sinal,
    em amostra pequena, de que o bot acha valor de verdade (o resultado de 10 dias depende muito de sorte)."""
    try:
        fech = json.loads(FECHAMENTO.read_text(encoding="utf-8"))
    except Exception:
        fech = {}
    try:  # basquete no modelo de 30/12: capturado pelo robô (nba_pre.py)
        fech = {**json.loads(FECHAMENTO.with_name("fechamento_pre.json").read_text(encoding="utf-8")), **fech}
    except Exception:
        pass
    for p in plan:
        f = fech.get(chave_fech(p))
        if f and not fechamento_vale(p, f):
            for k in ("odd_fech", "clv", "fech_min_antes", "clv_estimado"):
                p.pop(k, None)
            p["fech_velho"] = True
        elif f and f.get("odd_justa"):
            p.pop("fech_velho", None)
            p["odd_fech"] = f["odd_justa"]
            p["clv"] = round(p["odd"] / f["odd_justa"] - 1, 4)
            p["fech_min_antes"] = f.get("min_antes")
            p["clv_estimado"] = "linha_ref" in f  # a linha exata sumiu; odd justa estimada pela linha mais próxima
    return plan


def grupo_conflito(a):
    """Grupo de mercados em que seleções de direções opostas se contradizem.
    1x2 + handicap = resultado; gols + ambas marcam = gols; demais mercados: o próprio mercado (e o time)."""
    g = GRUPO_CONFLITO.get(a["mercado"])
    if g:
        return g
    if a["mercado"].endswith("_time"):
        return a["mercado"] + "|" + a["selecao"].rsplit(" ", 2)[0]
    return a["mercado"]


def direcao(a):
    """Para onde a aposta aponta dentro do grupo: mesmo sentido convive (Over 9.5 + Over 10.5; Over gols + ambas
    marcam Sim; vitória + handicap do mesmo time); sentidos opostos se contradizem (vitória x empate, Over x Under)."""
    m, sel = a["mercado"], a["selecao"]
    if m == "btts":
        return "mais" if sel == "Sim" else "menos"
    if m in ("h2h", "h2h_1t", "spreads", "spreads_1t") and a.get("casa_time") != a.get("fora_time"):
        time_ = sel.rsplit(" ", 1)[0] if m.startswith("spreads") else sel
        lado = {a.get("casa_time"): "casa", a.get("fora_time"): "fora"}.get(time_)
        if lado:  # pelo lado, e não pelo nome: City x United, Lakers x Clippers e Knicks x Pelicans começam igual (28/12/2026)
            return lado
        nome = lambda t: chave_jogo({"inicio": "", "casa_time": t, "fora_time": ""})[1]
        lados = {nome(a.get("casa_time")): "casa", nome(a.get("fora_time")): "fora"}
        if sel != "Draw" and len(lados) == 2 and nome(time_) in lados:  # nome escrito de outro jeito
            return lados[nome(time_)]
    if m in ("h2h", "h2h_1t"):
        if sel == "Draw":
            return "empate"
        return chave_jogo({"inicio": "", "casa_time": sel, "fora_time": ""})[1]
    if m in ("spreads", "spreads_1t"):
        return chave_jogo({"inicio": "", "casa_time": sel.rsplit(" ", 1)[0], "fora_time": ""})[1]
    lado = next((x for x in ("Over", "Under") if x in sel.split()), sel)
    return {"Over": "mais", "Under": "menos"}.get(lado, lado)


def resolver_conflitos(apostas, plan=()):
    """No mesmo jogo e grupo só convivem apostas no MESMO sentido; o sentido é o da aposta já registrada na planilha
    ou, se não houver, o da melhor pelo método (valor confirmado, sem fato concreto contra, maior EV ajustado). Linhas a mais no mesmo sentido continuam."""
    ocupados = {}
    for p in plan:
        ocupados.setdefault((chave_jogo(p), grupo_conflito(p)), direcao(p))
    def nota(a):
        an = a.get("analise") or {}
        # o método decide (valor confirmado e maior EV); a IA só pesa se apontou fato concreto contra
        aprov = 0 if an.get("selo") == "descartada" else 1 if ia_segura(a) else 2
        return (aprov, an.get("ev_ajustado", a["ev"]), a["odd"])
    escolhidas, out = dict(ocupados), []
    for a in sorted(apostas, key=nota, reverse=True):
        k = (chave_jogo(a), grupo_conflito(a))
        if k in escolhidas and escolhidas[k] != direcao(a):
            continue  # sentido oposto ao já escolhido para o jogo: contradição
        escolhidas[k] = direcao(a)
        out.append(a)
    out.sort(key=lambda a: a["ev"], reverse=True)
    return out


_FAMILIA = {"totals": "pontos", "gols_1t": "pontos", "gols_time": "pontos", "pontos_time": "pontos",
            "escanteios": "cantos", "escanteios_1t": "cantos", "escanteios_time": "cantos"}


def contra_outro_mercado(a, p):
    """Over de um x Under de outro mercado ligado, no mesmo jogo: total x total do time x total do 1º tempo (pedido do usuário, 28/12/2026).
    Times diferentes não se contradizem (Over de um e Under do outro é o mesmo que vitória). Aposta de 1º tempo deixa de contar quando ele
    acaba. Basquete contra o PRÉ-JOGO fica com contra_pontos_pre (pedido do usuário, 23/12/2026)."""
    fam = _FAMILIA.get(a["mercado"])
    if not fam or a["mercado"] == p["mercado"] or _FAMILIA.get(p["mercado"]) != fam or {direcao(a), direcao(p)} != {"mais", "menos"}:
        return False
    if a.get("esporte") == "Basquete" and p.get("minuto") is None:
        return False
    if p["mercado"].endswith("_1t") and (a.get("tipo") == "Intervalo" or str(a.get("minuto")).isdigit() and int(a["minuto"]) >= 46):
        return False
    times = {x["selecao"].rsplit(" ", 2)[0] for x in (a, p) if x["mercado"].endswith("_time")}
    return len(times) < 2


def contra_aberta(a, abertas):
    """Aposta pendente do mesmo jogo que aponta para o lado OPOSTO de a (ou None), no mesmo grupo ou em mercado ligado. Usada no ao vivo:
    o método não se contradiz no meio do jogo (vitória/handicap de um time x do outro, Over x Under)."""
    try:
        k, d = (chave_jogo(a), grupo_conflito(a)), direcao(a)
    except Exception:
        return None
    for p in abertas:
        if p.get("resultado") != "pendente" or p is a:
            continue
        try:
            if (chave_jogo(p), grupo_conflito(p)) == k and direcao(p) != d:
                return p
            if chave_jogo(p) == k[0] and contra_outro_mercado(a, p):
                return p
        except Exception:
            continue
    return None


def over15_antes(a, apostas):
    """a é over limite (só mais um gol) num jogo que já teve Over 1.5 recomendado, no pré-jogo ou ao vivo? Então não recomenda
    (pedido do usuário, 26/12/2026). Com 2 gols ou mais o Over 1.5 já ganhou e a trava não vale: a chance de mais um gol é a mesma dos outros
    jogos (58% aos 70' em 3.894 jogos, backtest/limite_depois_over15.py). Devolve a aposta de Over 1.5, ou None."""
    if a.get("esporte") != "Futebol" or a.get("mercado") != "totals" or not a["selecao"].startswith("Over "):
        return None
    try:
        gols = sum(int(x) for x in a["placar_alerta"].split(" x "))
        if gols >= 2 or float(a["selecao"].split()[-1]) != gols + 0.5:
            return None
    except (KeyError, ValueError):
        return None
    return next((p for p in apostas if p is not a and p.get("mercado") == "totals" and p.get("selecao") == "Over 1.5"
                 and (p.get("evento_id") == a["evento_id"] or chave_jogo(p) == chave_jogo(a))), None)


def contra_pontos_pre(cfg, a, pre):
    """Basquete AO VIVO (usuário, 23/12/2026): aposta de pontos no sentido contrário (mais x menos) de uma de pontos do PRÉ-JOGO
    ainda aberta no mesmo jogo, seja do jogo, do time ou do tempo. Devolve (aposta do pré, forte): forte = a projeção ao vivo tem
    folga de aovivo_contra_pre_folga pontos (o jogo mudou), então alerta com aviso; senão só anota. (None, True) = não é contrária.
    Aposta de 1º quarto ou 1º tempo deixa de contar quando o período acaba."""
    if a.get("esporte") != "Basquete" or tipo_basquete(a) != "pontos" or a.get("folga") is None:
        return None, True
    fim = lambda m: 1 if m.startswith("pontos_q1") else 2 if m.startswith("pontos_1t") else 9  # em quartos jogados
    for p in pre:
        try:
            if (p.get("resultado") == "pendente" and p.get("esporte") == "Basquete" and tipo_basquete(p) == "pontos" and chave_jogo(p) == chave_jogo(a)
                    and direcao(p) != direcao(a) and (a.get("quartos") or 0) < fim(p["mercado"])):
                # em sombra até 15/01/2027 (pedido do usuário, 28/12/2026): nem com folga alerta, só anota
                return p, a["folga"] >= cfg.get("aovivo_contra_pre_folga", 5) and not cfg.get("aovivo_contra_pre_sombra", False)
        except Exception:
            continue
    return None, True


def aviso_contra_pre(a, p):
    """Linha do alerta: "⚠️ Contra o pré-jogo (Pontos 1º tempo: mais de 114.5): o jogo mudou, projeção Miami Heat 104"."""
    pt = lambda s: s.replace("Over", "mais de").replace("Under", "menos de")
    linha = float(a["selecao"].split()[-1])
    proj = linha + a["folga"] * (1 if direcao(a) == "mais" else -1)
    quem = a["selecao"].rsplit(" ", 2)[0] if a["mercado"].endswith("_time") else "do jogo"
    nome = "Total do jogo" if p["mercado"] == "totals" else MERCADOS_PT.get(p["mercado"], p["mercado"])
    return f"⚠️ Contra o pré-jogo ({nome}: {pt(p['selecao'])}): o jogo mudou, projeção {quem} {proj:.0f}"


def dia_br(p):
    """Dia do jogo no horário de Brasília (jogo da NBA às 00:00 UTC conta no dia anterior)."""
    return (datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) - timedelta(hours=3)).date().isoformat()


def apostado_dia(apostas, dia):
    """Tudo o que foi apostado em jogos do dia, com ou sem resultado (a anulada devolve o dinheiro e não conta)."""
    return sum(x["stake"] for x in apostas if x.get("resultado") != "anulada" and dia_br(x) == dia)


def livre_aovivo(cfg, p, pre, vivo):
    """(R$ livres para a aposta ao vivo p, teto que limita): por jogo e por dia somando o pré-jogo, e dentro da parte do
    teto diário reservada ao vivo (exposicao_aovivo_dia). Só contam as pendentes, menos no teto do total apostado no dia
    (apostado_max_dia, pedido do usuário em 22/12/2026), que soma também as que já terminaram."""
    b, ch, dia = cfg["banca"], chave_jogo(p), dia_br(p)
    total = apostado_dia([*pre, *vivo], dia)
    pre, vivo = ([x for x in l if x.get("resultado") == "pendente"] for l in (pre, vivo))
    soma = lambda l, f, v: sum(x["stake"] for x in l if f(x) == v)
    por_jogo = cfg.get("exposicao_max_jogo", 0.05)
    if p.get("esporte") == "Futebol" and isinstance(p.get("minuto"), (int, float)):
        # o 1º tempo não usa a cota toda do jogo; do intervalo em diante o teto é maior (pedido do usuário, 26/12/2026)
        por_jogo = cfg.get("exposicao_max_jogo_2t" if p["minuto"] >= 45 else "exposicao_max_jogo_1t", por_jogo)
    opcoes = [(b * por_jogo - soma(pre + vivo, chave_jogo, ch), "do jogo"),
              (b * cfg.get("exposicao_max_dia", 0.30) - soma(pre + vivo, dia_br, dia), "do dia")]
    if cfg.get("exposicao_aovivo_dia"):
        opcoes.append((b * cfg["exposicao_aovivo_dia"] - soma(vivo, dia_br, dia), "do ao vivo"))
    if cfg.get("apostado_max_dia"):
        opcoes.append((b * cfg["apostado_max_dia"] - total, "do total apostado no dia"))
    livre, qual = min(opcoes)
    return round(livre, 2), qual


def teto_total_pre(cfg, vivo, dia):
    """R$ que o pré-jogo pode somar no dia, contando as apostas que já terminaram: o teto total menos o que o ao vivo já
    apostou ou, no mínimo, menos a parte reservada a ele. None = sem teto."""
    if not cfg.get("apostado_max_dia"):
        return None
    return cfg["banca"] * cfg["apostado_max_dia"] - max(cfg["banca"] * cfg.get("exposicao_aovivo_dia", 0), apostado_dia(vivo, dia))


def equilibrar_exposicao(plan, cfg, agora=None, vivo=()):
    """Equilíbrio de capital: no máximo exposicao_max_jogo da banca por jogo (linhas do mesmo jogo são correlacionadas)
    e exposicao_max_dia por dia. Quando passa, o stake é dividido proporcional ao Kelly de cada linha (que já pesa o EV).
    Só mexe em apostas pendentes de jogos que ainda não começaram; o original fica em stake_kelly."""
    from collections import defaultdict
    agora = agora or datetime.now(timezone.utc)
    banca = cfg["banca"]
    cap_j, cap_d = banca * cfg.get("exposicao_max_jogo", 0.05), banca * cfg.get("exposicao_max_dia", 0.30)
    cap_d -= banca * cfg.get("exposicao_aovivo_dia", 0)  # parte do teto diário reservada aos alertas ao vivo
    ini = lambda p: datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
    pend = [p for p in plan if p["resultado"] == "pendente"]
    fut = [p for p in pend if ini(p) > agora]
    for p in fut:
        p.setdefault("stake_kelly", p["stake"])
        p["stake"] = min(p["stake_kelly"], p.get("stake_teto", p["stake_kelly"]))
    jogos = defaultdict(list)
    for p in fut:
        jogos[chave_jogo(p)].append(p)
    for ch, ps in jogos.items():
        fixo = sum(p["stake"] for p in pend if p not in fut and chave_jogo(p) == ch)
        tot = sum(p["stake"] for p in ps)
        f = max(0.0, min(1.0, (cap_j - fixo) / tot)) if tot else 1.0
        for p in ps:
            p["stake"] = round(p["stake"] * f, 2)
    dias = defaultdict(list)
    for p in fut:
        dias[dia_br(p)].append(p)
    for d, ps in dias.items():
        fixo = sum(p["stake"] for p in pend if p not in fut and dia_br(p) == d)
        tot = sum(p["stake"] for p in ps)
        f = max(0.0, min(1.0, (cap_d - fixo) / tot)) if tot else 1.0
        for p in ps:
            p["stake"] = round(p["stake"] * f, 2)
        cap_t = teto_total_pre(cfg, vivo, d)
        if cap_t is None:
            continue
        # total apostado no dia: quem já estava na planilha (o usuário pode ter apostado) tem a vez; a nova fica com o que sobrar
        livre = cap_t - apostado_dia([p for p in plan if p not in fut], d)
        nova = lambda p: p.get("registrada") == agora.isoformat()
        for grupo in ([p for p in ps if not nova(p)], [p for p in ps if nova(p)]):
            tot = sum(p["stake"] for p in grupo)
            f = max(0.0, min(1.0, livre / tot)) if tot else 1.0
            for p in grupo:
                p["stake"] = round(p["stake"] * f, 2)
                if f < 1 and nova(p):
                    p["stake_teto"] = p["stake"]  # não volta a crescer nas próximas rodadas
            livre -= sum(p["stake"] for p in grupo)
    for p in fut:
        p["stake_pct"] = round(p["stake"] / banca, 4)
    return plan


def anotar_pareceres(apostas):
    """Leva o parecer da IA para apostas que já estavam na planilha (só antes do jogo; vale o parecer mais recente)."""
    plan, agora, n = ler_planilha(), datetime.now(timezone.utc), 0
    por = {}
    for a in apostas:
        an = a.get("analise") or {}
        if (an.get("parecer") or {}).get("veredito"):
            por[(chave_jogo(a), a["mercado"], a["selecao"])] = an
    for p in plan:
        an = por.get((chave_jogo(p), p["mercado"], p["selecao"]))
        if (not an or p["resultado"] != "pendente" or datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) <= agora
                or p.get("ia_em") == an.get("analisado_em")):
            continue
        p["veredito_ia"], p["ia_modelo"], p["ia_em"] = an["parecer"]["veredito"], an.get("ia", ""), an.get("analisado_em")
        p["ia_confianca"] = an["parecer"].get("confianca", "")
        p["ia_barrou"] = ia_segura({"analise": an})
        p["ia_fato"] = an["parecer"].get("fato_contra") or ""
        n += 1
    if n:
        salvar_planilha(plan)
    return n


def sem_parecer(agora=None):
    """Apostas da planilha que ainda esperam a IA: pendentes, antes do jogo e sem veredito."""
    agora = agora or datetime.now(timezone.utc)
    return [p for p in ler_planilha() if p["resultado"] == "pendente" and not p.get("veredito_ia") and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) > agora]


def fora_pelos_filtros(apostas, cfg):
    """[(jogo, mercado, seleção)] que não entram na planilha com ou sem IA (sem valor em todas as contas ou contra a Pinnacle). A odd alta não conta: ela depende da análise."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):       # a mesma conta sai no log mais adiante
        ficam = {id(a) for a in valor_em_todos_metodos(confirmadas_basquete(list(apostas), cfg), cfg)}
    return {(a["jogo"], a["mercado"], a["selecao"]) for a in apostas} - {(a["jogo"], a["mercado"], a["selecao"]) for a in apostas if id(a) in ficam}


def fechar_pareceres(r, cfg):
    """Depois de gravar a planilha: a aposta nova que ficou sem parecer recebe na mesma rodada, em vez de esperar a revisão de 2 em 2 h."""
    pend = sem_parecer()
    if not pend:
        return 0
    import analista
    ks = {(chave_jogo(p), p["mercado"], p["selecao"]) for p in pend}
    parte = {"apostas": [a for a in r["apostas"] if (chave_jogo(a), a["mercado"], a["selecao"]) in ks]}
    print(f"IA: {len(pend)} aposta(s) da planilha sem parecer, analisando agora", flush=True)
    analista.enriquecer(parte, cfg, revisao=True, pendentes=pend, so_estas=True)
    n = anotar_pareceres(parte["apostas"] + pend)
    try:                          # a próxima rodada parte desta cópia: sem isto a IA analisaria de novo
        feitas = {(a["jogo"], a["mercado"], a["selecao"]): a["analise"] for a in parte["apostas"] if (a.get("analise") or {}).get("parecer")}
        c = json.loads(CACHE.read_text(encoding="utf-8"))
        for a in c.get("apostas", []):
            a["analise"] = feitas.get((a["jogo"], a["mercado"], a["selecao"]), a.get("analise"))
        CACHE.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    except (OSError, ValueError, KeyError) as e:
        print(f"cópia da análise: {type(e).__name__}", flush=True)
    print(f"IA: {n} parecer(es) anotado(s), {len(sem_parecer())} aposta(s) ainda sem parecer", flush=True)
    return n


def aposta_incoerente(a, agora=None):
    """Conferência antes de gravar: motivo se falta dado ou se ele não faz sentido; None se está tudo certo. Não é critério de valor."""
    agora = agora or datetime.now(timezone.utc)
    vazios = [k for k in ("evento_id", "esporte", "jogo", "casa_time", "fora_time", "inicio", "mercado", "selecao", "casa") if not str(a.get(k) or "").strip()]
    if vazios:
        return "sem " + ", ".join(vazios)
    num = lambda k: isinstance(a.get(k), (int, float)) and not isinstance(a.get(k), bool) and a[k] == a[k]
    ruins = [k for k in ("odd", "odd_justa", "prob", "ev", "stake") if not num(k)]
    if ruins:
        return "número inválido em " + ", ".join(ruins)
    if a["casa_time"].strip().lower() == a["fora_time"].strip().lower():
        return "os dois times são iguais"
    if not 1 < a["odd"] <= 100 or a["odd_justa"] <= 1 or not 0 < a["prob"] < 1 or abs(a["ev"]) > 1 or a["stake"] < 0:
        return f"valor fora do possível (odd {a['odd']}, justa {a['odd_justa']}, prob {a['prob']}, EV {a['ev']}, R$ {a['stake']})"
    try:
        ini = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00"))
        if ini <= agora:
            return "jogo já começou"
        if ini > agora + timedelta(days=60):
            return "data do jogo distante demais"
    except (ValueError, TypeError):
        return "horário inválido"
    return None


def registrar_planilha(res):
    """Anota cada value bet nova (uma linha por jogo + mercado + seleção, com a melhor odd encontrada)."""
    if res.get("demo"):
        return 0
    plan = ler_planilha()
    # limpa conflitos pendentes de jogos que ainda não começaram (fica a melhor de cada jogo/grupo); histórico não mexe
    agora = datetime.now(timezone.utc)
    futuras = [p for p in plan if p["resultado"] == "pendente" and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) > agora]
    if futuras:
        como_aposta = [dict(p, analise={"ev_ajustado": p.get("ev_ajustado") or p["ev"], "selo": p.get("selo"),
                                        "parecer": {"veredito": "NAO APOSTAR", "barrada": True} if p.get("ia_barrou") else {}}) for p in futuras]
        manter = {(p["evento_id"], p["mercado"], p["selecao"]) for p in resolver_conflitos(como_aposta, [x for x in plan if x not in futuras])}
        fora = [p for p in futuras if (p["evento_id"], p["mercado"], p["selecao"]) not in manter]
        if fora:
            print(f"Planilha: {len(fora)} aposta(s) pendente(s) em conflito removida(s)")
            plan = [p for p in plan if p not in fora]
    excluidas = [x.lower() for x in (carregar_config().get("casas_excluidas") or [])]
    vistos = {(p["evento_id"], p["mercado"], p["selecao"]) for p in plan}
    vistos_jogo = {(chave_jogo(p), p["mercado"], p["selecao"]) for p in plan}
    novas = 0
    for a in sorted(resolver_conflitos(res["apostas"], plan), key=lambda x: (-x["odd"], -x["ev"])):
        chave = (a.get("evento_id"), a["mercado"], a["selecao"])
        if not a.get("evento_id") or chave in vistos or (chave_jogo(a), a["mercado"], a["selecao"]) in vistos_jogo:
            continue
        motivo = aposta_incoerente(a, agora)
        if motivo:
            print(f"ERRO conferência, aposta fora da planilha: {a.get('jogo')} {a.get('selecao')}: {motivo}", flush=True)
            continue
        vistos_jogo.add((chave_jogo(a), a["mercado"], a["selecao"]))
        if any(x in a["casa"].lower() for x in excluidas):
            continue  # casa retirada (ex.: Betfair, Matchbook)
        vistos.add(chave)
        plan.append({**{k: a[k] for k in ("evento_id", "sport_key", "esporte", "liga", "jogo", "casa_time", "fora_time",
                                          "inicio", "mercado", "selecao", "casa", "odd", "odd_justa", "prob", "ev", "stake")},
                     "detectada": res["atualizado"], "registrada": agora.isoformat(), "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0,
                     "selo": (a.get("analise") or {}).get("selo", ""),
                     "ev_ajustado": (a.get("analise") or {}).get("ev_ajustado"),
                     "veredito_ia": ((a.get("analise") or {}).get("parecer") or {}).get("veredito", ""),
                     **({"ia_modelo": a["analise"].get("ia", ""), "ia_em": a["analise"].get("analisado_em"),
                         "ia_confianca": a["analise"]["parecer"].get("confianca", ""),
                         "ia_barrou": ia_segura(a), "ia_fato": a["analise"]["parecer"].get("fato_contra") or ""}
                        if (a.get("analise") or {}).get("parecer") else {}),
                     "origem": a.get("origem", "odds_api"), "desajustada": bool(a.get("desajustada")),
                     **({"ev_pinnacle": a["ev_pinnacle"]} if a.get("ev_pinnacle") is not None else {}),
                     **({"ev_min_metodos": a["ev_min_metodos"]} if a.get("ev_min_metodos") is not None else {}),
                     **({"busca": a["busca"]} if a.get("busca") else {}),
                     **({"odd_alta": a["odd_alta"]} if a.get("odd_alta") else {}),
                     **({"cobertura": True} if a.get("cobertura") else {}),
                     **({"madrugada": True} if dia_br(a) > agora.astimezone(TZ_BR).date().isoformat() else {}),  # anotada na véspera
                     **{k: a[k] for k in ("preco_pin", "ev_copia") if a.get(k) is not None},
                     **({"versao_modelo": a["versao_modelo"]} if a.get("versao_modelo") else {})})
        novas += 1
    cfg = carregar_config()
    atuais = {(chave_jogo(a), a["mercado"], a["selecao"]): a["ev_pinnacle"] for a in res["apostas"] if a.get("ev_pinnacle") is not None}
    for p in plan:  # pendentes anotadas antes da regra das mais fortes
        k = (chave_jogo(p), p["mercado"], p["selecao"])
        if p["resultado"] == "pendente" and p.get("ev_pinnacle") is None and k in atuais:
            p["ev_pinnacle"] = atuais[k]
        elif p["resultado"] == "pendente" and p.get("ev_pinnacle") is None and p.get("esporte") == "Basquete" and p["mercado"] in ("h2h", "spreads"):
            p["ev_pinnacle"] = p["ev"]  # vencedor e handicap nunca usam o perfil da NBA: o EV anotado já é o da Pinnacle
    plan, fracas = mais_fortes_basquete(plan, cfg, agora, agora)
    plan, cortadas = limitar_linhas(plan, cfg, agora)
    plan, demais = mais_fortes_futebol(plan, cfg, agora)
    cortadas |= fracas | demais
    if cortadas:  # linha cortada pelo limite também não vai para o Telegram
        res["apostas"] = [a for a in res["apostas"] if (a.get("evento_id"), a["mercado"], a["selecao"]) not in cortadas]
        novas = sum(1 for p in plan if p.get("registrada") == agora.isoformat())
    try:
        vivo = json.loads((RAIZ / "dados" / "planilha_aovivo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        vivo = []
    plan = equilibrar_exposicao(plan, cfg, agora, vivo)
    while True:  # total do dia cheio: a aposta nova que ficaria com menos de 0,2 un não entra 
        cheio = lambda p: (t := teto_total_pre(cfg, vivo, dia_br(p))) is not None and apostado_dia(plan, dia_br(p)) >= t - 1
        minimas = [p for p in plan if p.get("registrada") == agora.isoformat() and p["stake"] < cfg.get("unidade", 100) * 0.2 <= p.get("stake_kelly", 0) and cheio(p)]
        if not minimas:
            break
        sai = min(minimas, key=lambda p: p["ev"])
        print(f"teto do total apostado no dia, fora da planilha: {sai['jogo']} {sai['selecao']}", flush=True)
        for p in plan:
            if p.get("registrada") == agora.isoformat():
                p.pop("stake_teto", None)  # refaz a conta das novas sem a que saiu
        plan = equilibrar_exposicao([p for p in plan if p is not sai], cfg, agora, vivo)
        res["apostas"] = [a for a in res["apostas"] if (a.get("evento_id"), a["mercado"], a["selecao"]) != (sai["evento_id"], sai["mercado"], sai["selecao"])]
        novas -= 1
    st = {(p["evento_id"], p["mercado"], p["selecao"]): p["stake"] for p in plan}
    for a in res["apostas"]:  # o alerta do Telegram sai com o stake já equilibrado
        k = (a.get("evento_id"), a["mercado"], a["selecao"])
        if k in st:
            a["stake"], a["stake_pct"] = st[k], round(st[k] / cfg["banca"], 4)
    salvar_planilha(plan)
    return novas


def _resultado(p, placar):
    """Decide ganhou/perdeu/anulada a partir do placar final {time: pontos}."""
    h, f = placar.get(p["casa_time"]), placar.get(p["fora_time"])
    if h is None or f is None:
        return None
    sel, merc = p["selecao"], p["mercado"]
    if merc == "h2h":
        venc = p["casa_time"] if h > f else p["fora_time"] if f > h else "Draw"
        return "ganhou" if sel == venc else "perdeu"
    if merc == "totals":
        lado, linha = sel.rsplit(" ", 1)
        diff = (h + f) - float(linha)
        diff = diff if lado == "Over" else -diff
    elif merc == "spreads":
        time_, linha = sel.rsplit(" ", 1)
        meu, outro = (h, f) if time_ == p["casa_time"] else (f, h)
        diff = meu + float(linha) - outro
    else:
        return None
    from analista import _res_linha
    return _res_linha(diff)


def lucro_un(odd, resultado):
    """Lucro por unidade apostada (meia vitória = metade do lucro; meia derrota = perde metade)."""
    return {"ganhou": round(odd - 1, 4), "meia vitória": round((odd - 1) / 2, 4),
            "meia derrota": -0.5, "perdeu": -1.0}.get(resultado, 0.0)


def liquidar(cfg):
    """Busca placares (endpoint /scores, 2 créditos por liga) e preenche o resultado das apostas pendentes."""
    plan = ler_planilha()
    agora = datetime.now(timezone.utc)
    pend = [p for p in plan if p["resultado"] == "pendente"
            and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) < agora - timedelta(hours=2)]
    feitas = 0
    # 1) ESPN (grátis): placar e estatísticas (escanteios, chutes) de todos os mercados
    try:
        import analista
        for p in pend:
            try:
                r = analista.resultado_espn(p)
            except Exception:
                r = None
            if not r:
                continue
            p["placar"], p["resultado"] = r
            p["lucro_unidade"] = lucro_un(p["odd"], r[1])
            p["lucro"] = round(p["stake"] * p["lucro_unidade"], 2)
            feitas += 1
        pend = [p for p in pend if p["resultado"] == "pendente"]
        salvar_planilha(plan)
    except Exception as e:
        print(f"ESPN resultados: {e}")
    # 2) The Odds API (gasta cota) só para o que a ESPN não resolveu e só se ligado na config
    if not pend or not cfg.get("api_key") or not cfg.get("placares_odds_api", False):
        import espn
        for p in pend:
            if datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) < agora - timedelta(days=3) and not espn.falhando():
                p["resultado"] = "sem placar"
        salvar_planilha(plan)
        return feitas
    # placares ficam 3 dias na API: buscar a cada N horas (padrão 48) basta e economiza cota
    marca = RAIZ / "dados" / "ultima_liquidacao.txt"
    intervalo = float(cfg.get("placares_a_cada_horas", 48))
    if marca.exists() and (agora - datetime.fromisoformat(marca.read_text().strip())).total_seconds() < intervalo * 3600:
        return 0
    marca.write_text(agora.isoformat())
    for sk in sorted({p["sport_key"] for p in pend}):
        try:
            jogos, _, _ = _get(f"/sports/{sk}/scores", {"apiKey": cfg["api_key"], "daysFrom": 3, "dateFormat": "iso"})
        except Exception as e:
            print(f"placares {sk}: {e}")
            continue
        fim = {j["id"]: {s["name"]: float(s["score"]) for s in (j.get("scores") or [])} for j in jogos if j.get("completed")}
        for p in pend:
            if p["sport_key"] != sk or p["evento_id"] not in fim:
                continue
            r = _resultado(p, fim[p["evento_id"]])
            if not r:
                continue
            pl = fim[p["evento_id"]]
            p["placar"] = f"{pl.get(p['casa_time'], 0):g} x {pl.get(p['fora_time'], 0):g}"
            p["resultado"] = r
            p["lucro_unidade"] = lucro_un(p["odd"], r)
            p["lucro"] = round(p["stake"] * p["lucro_unidade"], 2)
            feitas += 1
    # jogos muito antigos sem placar (API só guarda 3 dias): marca para não ficar pendente para sempre
    for p in pend:
        if p["resultado"] == "pendente" and datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) < agora - timedelta(days=3):
            p["resultado"] = "sem placar"
    salvar_planilha(plan)
    return feitas


def salvar_planilha(plan):
    """Grava JSON e CSV (separador ; e vírgula decimal, abre direto no Excel/Google Planilhas em PT-BR)."""
    PLANILHA.parent.mkdir(exist_ok=True)
    plan[:] = sem_duplicatas(plan)
    unificar_inicio(plan)
    marcar_extras(plan)
    aplicar_fechamento(plan)
    aplicar_disponibilidade(plan)
    PLANILHA.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    num = lambda x: f"{x:.2f}".replace(".", ",") if isinstance(x, (int, float)) else x
    cab = ["Detectada", "Início", "Esporte", "Liga", "Jogo", "Mercado", "Seleção", "Casa", "Odd", "Odd justa",
           "EV %", "Stake R$", "Placar", "Resultado", "Lucro R$", "Lucro (unid.)", "Linha", "Odd fechamento (Pinnacle justa)", "CLV %",
           "Odd 5 min depois", "Disponível 5 min", "Odd 15 min depois", "Disponível 15 min"]
    linhas = [";".join(cab)]
    for p in plan:
        dt = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(TZ_BR).strftime("%d/%m/%Y %H:%M")
        linhas.append(";".join(str(x).replace(";", ",") for x in [
            dt(p["detectada"]), dt(p["inicio"]), p["esporte"], p["liga"], p["jogo"],
            MERCADOS_PT.get(p["mercado"], p["mercado"]), "Empate" if p["selecao"] == "Draw" else p["selecao"], p["casa"],
            num(p["odd"]), num(p["odd_justa"]), num(p["ev"] * 100), num(p["stake"]), p["placar"], p["resultado"],
            num(p["lucro"]), num(p["lucro_unidade"]), "extra" if p.get("extra") else "principal",
            num(p.get("odd_fech", "")), num(p["clv"] * 100) if p.get("clv") is not None else "",
            num(p.get("odd_5min", "")), {True: "sim", False: "não"}.get(p.get("disp_5min"), ""),
            num(p.get("odd_15min", "")), {True: "sim", False: "não"}.get(p.get("disp_15min"), "")]))
    PLANILHA_CSV.write_text("\ufeff" + "\n".join(linhas), encoding="utf-8")
MERCADOS_PT = {"escanteios_1t": "Escanteios no 1º tempo", "gols_time": "Gols do time", "h2h_1t": "Resultado do 1º tempo", "gols_1t": "Gols no 1º tempo", "spreads_1t": "Handicap do 1º tempo", "btts": "Ambas marcam", "h2h": "Vencedor (1x2)", "totals": "Total (gols/pontos)", "spreads": "Handicap", "escanteios": "Escanteios (total)", "escanteios_time": "Escanteios do time", "chutes_gol": "Chutes ao gol (total)", "chutes_gol_time": "Chutes ao gol do time", "finalizacoes": "Finalizações (total)", "finalizacoes_time": "Finalizações do time", "pontos_time": "Pontos do time", "pontos_1t": "Pontos 1º tempo", "pontos_1t_time": "Pontos do time 1º tempo", "pontos_q1": "Pontos 1º quarto", "pontos_q1_time": "Pontos do time 1º quarto", "pontos_q2": "Pontos 2º quarto", "pontos_q3": "Pontos 3º quarto", "pontos_q4": "Pontos 4º quarto"}
TZ_BR = timezone(timedelta(hours=-3))  # horário de Brasília (também no GitHub, que roda em UTC)


def pule(minima):
    """Regra de entrada, logo abaixo da aposta (usuário, 01/01/2027: "se a casa já paga menos, pular"). Nos 8 alertas da bet365 medidos ao vivo, 4 já não pagavam a mínima 5 s depois do envio."""
    return f"🚫 Abaixo de {minima:.2f}, linha pior ou placar diferente: pule"


def enviar_whatsapp(cfg, texto):
    """Envia mensagem para o seu próprio WhatsApp via CallMeBot (grátis, uso pessoal)."""
    num, chave = cfg.get("whatsapp_numero", "").strip(), cfg.get("whatsapp_apikey", "").strip()
    if not num or not chave:
        raise RuntimeError("Preencha whatsapp_numero e whatsapp_apikey na aba Critérios.")
    url = "https://api.callmebot.com/whatsapp.php?" + urllib.parse.urlencode(
        {"phone": num, "text": texto, "apikey": chave})
    with urllib.request.urlopen(url, timeout=30) as r:
        resp = r.read().decode("utf-8", "replace")
    if r.status != 200 or "error" in resp.lower()[:300]:
        raise RuntimeError("CallMeBot recusou: " + resp[:200])


def enviar_telegram(cfg, texto_html):
    """Envia mensagem pelo seu bot do Telegram (API oficial, grátis).
    telegram_chat_id aceita vários números separados por vírgula: cada um recebe no chat pessoal.
    Se um destinatário falhar, os outros recebem mesmo assim; só dá erro se nenhum receber."""
    token = cfg.get("telegram_token", "").strip()
    chats = [c for c in re.split(r"[,;\s]+", str(cfg.get("telegram_chat_id", ""))) if c]
    if not token or not chats:
        raise RuntimeError("Preencha telegram_token e telegram_chat_id.")
    erros = []
    for n, chat in enumerate(chats, 1):
        dados = urllib.parse.urlencode({"chat_id": chat, "text": texto_html, "parse_mode": "HTML",
                                        "disable_web_page_preview": "true"}).encode()
        try:
            with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", dados, timeout=30) as r:
                resp = json.loads(r.read().decode("utf-8"))
            if not resp.get("ok"):
                raise RuntimeError(str(resp.get("description")))
        except Exception as e:  # sem expor o número do chat nem o token no log
            msg = str(e).replace(token, "***")
            try:
                msg = json.loads(e.read().decode("utf-8")).get("description") or msg  # ex.: "chat not found", "bot was blocked"
            except Exception:
                pass
            erros.append(f"destinatário {n}: {msg}")
    if erros:
        print("Telegram: " + "; ".join(erros))
        if len(erros) == len(chats):
            raise RuntimeError("Telegram recusou: " + "; ".join(erros))


def enviar_ntfy(cfg, linhas, prioridade=3):
    """Push no celular pelo app ntfy (https://github.com/binwiederhier/ntfy, grátis): título = 1ª linha, corpo = o resto.
    prioridade: 3 normal, 4 alta (ao vivo). O tópico funciona como senha: fica só no segredo NTFY_TOPICO."""
    textos = [t for t, _ in linhas]
    while textos and not textos[0].strip():
        textos.pop(0)
    if not textos:
        return
    corpo = "\n".join(textos[1:]).strip() or textos[0]
    if len(corpo.encode("utf-8")) > 3800:  # acima de 4096 bytes o ntfy transforma a mensagem em anexo
        corpo = corpo.encode("utf-8")[:3750].decode("utf-8", "ignore").rsplit("\n", 1)[0] + "\n(continua no Telegram)"
    dados = {"topic": cfg["ntfy_topico"].strip(), "title": textos[0][:200], "message": corpo, "priority": prioridade,
             "click": cfg.get("site", "https://radardorafa.pages.dev/")}
    req = urllib.request.Request("https://ntfy.sh/", json.dumps(dados).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        r.read()


def canais(cfg):
    c = []
    if cfg.get("telegram_token") and cfg.get("telegram_chat_id"):
        c.append("telegram")
    if cfg.get("whatsapp_numero") and cfg.get("whatsapp_apikey"):
        c.append("whatsapp")
    if (cfg.get("ntfy_topico") or "").strip():
        c.append("ntfy")
    return c


def em_partes(linhas, limite=3800):
    """Junta as linhas em mensagens de até `limite` caracteres (o Telegram recusa acima de 4096), sem cortar linha no meio."""
    partes, atual = [], ""
    for t in linhas:
        if atual and len(atual) + 1 + len(t) > limite:
            partes.append(atual)
            atual = t
        else:
            atual = f"{atual}\n{t}" if atual else t
    return [p for p in partes + [atual] if p.strip()]


def enviar(cfg, linhas, push=None):
    """linhas: lista de (texto, negrito?). Manda em todos os canais configurados.
    push: prioridade do push no celular (3 normal, 4 alta); None = sem push. Só as apostas ao vivo usam push (pedido do usuário)."""
    import html
    erros = []
    lista = canais(cfg)
    for canal in lista:
        try:
            if canal == "telegram":
                for parte in em_partes([f"<b>{html.escape(t)}</b>" if b and t else html.escape(t) for t, b in linhas]):
                    enviar_telegram(cfg, parte)
            elif canal == "ntfy":
                if push:
                    enviar_ntfy(cfg, linhas, push)
            else:
                enviar_whatsapp(cfg, "\n".join(f"*{t}*" if b else t for t, b in linhas))
        except Exception as e:
            if canal == "ntfy" and len(lista) > 1:  # push é um extra: se falhar, não atrapalha o alerta nem a planilha
                print(f"push ntfy falhou: {e}", flush=True)
                continue
            erros.append(f"{canal}: {e}")
    if erros:
        raise RuntimeError("; ".join(erros))


# o que conta como fato concreto: notícia de escalação, lesão, suspensão, poupados, clima ou jogo adiado
FATO_CONCRETO = re.compile(r"\b(les(ao|oes|ionad)|machucad|contundid|desfalque|desfalcad|suspens|poupad|poupar|time (reserva|misto)|"
                           r"(com|de) reservas|ausencia|ausente|fora\b|cortad|vetad|nao (joga|vai jogar|atua)|escalac|adiad|cancelad|"
                           r"demitid|minutos (limitad|restrit)|restricao de minutos|chuva forte|vento forte|temporal|neve\b|gramado)")
# trechos que usam as mesmas palavras sem ser notícia ("joga fora de casa", "sem desfalques")
FATO_FALSO = re.compile(r"\bfora de casa\b|\b(casa|mandante)\s*(/|e|ou|x)\s*fora\b|\b(joga|jogando|jogar|jogos?|atua|atuando|desempenho|media) fora\b(?! d[oa] (jogo|partida))|"
                        r"\bfora d[oa] (preco|valor|linha|faixa|curva|padrao)\b|"
                        r"\b(sem|nenhum|nenhuma|nao ha)( \w+)? (les(ao|oes)|desfalques?|suspens\w+|ausencias?|poupados)\b")
FATO_DUVIDA = re.compile(r"\bduvida|\bquestionavel|\bpode (ficar|ser|desfalcar)|\bpossivel")


# regra do usuário (22/12/2026): 1 jogador fora nunca dispensa a aposta; só time reserva, 4+ desfalques ou 2+ líderes de estatísticas do time, e se a odd não compensar
FATO_OUTRO = re.compile(r"\b(adiad|cancelad|jogo suspenso|partida suspensa|demitid|chuva forte|vento forte|temporal|neve\b|gramado)")
FATO_RESERVA = re.compile(r"\btime (de |todo )?(reserva|misto|alternativo)|\bescalacao (reserva|mista|alternativa)|\b(com|de|so|so com) (os |varios )?reservas\b|"
                          r"\bpoupa\w*( \w+){0,2} titulares\b|\btitulares( \w+){0,2} poupados\b")
DESFALQUES_MIN = 4
PRINCIPAIS_MIN = 2
FORA_ESPN = re.compile(r"out|susp|injured reserve", re.I)  # situação na lista de lesões da ESPN


def odd_compensa(p):
    """Peso da odd: com a chance da IA, já descontados os desfalques, a odd ainda dá o EV mínimo? Sem os números, não."""
    try:
        prob = float(str(p.get("prob_final")).replace("%", "").replace(",", "."))
        prob = prob / 100 if prob > 1 else prob
        return prob * float(p["odd_analisada"]) - 1 >= carregar_config()["ev_minimo"] - 1e-9
    except (KeyError, TypeError, ValueError):
        return False


def desfalque_basta(p):
    """O fato contra a aposta é maior que poucos jogadores fora, e a odd não compensa? Vale time reserva/misto, DESFALQUES_MIN desfalques
    importantes (ou PRINCIPAIS_MIN líderes de estatísticas) confirmados no mesmo time (lista conferida em analista.conferir_desfalques) ou fato que não é de elenco."""
    t = unicodedata.normalize("NFKD", str(p.get("fato_contra") or "")).encode("ascii", "ignore").decode().lower()
    t = " ".join(t.split())
    if FATO_OUTRO.search(t):
        return True
    if odd_compensa(p) or (p.get("peso_elenco") or {}).get("desfalques") in ("nenhum", "leve"):
        return False  # a odd paga o risco, ou quem falta pesa pouco pela diferença técnica e pela importância do jogo
    maior = lambda campo: max((len(v) for v in (p.get(campo) or {}).values()), default=0)
    return bool(FATO_RESERVA.search(t)) or maior("desfalques") >= DESFALQUES_MIN or maior("desfalques_principais") >= PRINCIPAIS_MIN


def fato_concreto(txt):
    """True se o texto da IA traz uma notícia que derruba a aposta. EV, probabilidade, preço ou dúvida não servem:
    disso o método já cuida."""
    t = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode().lower()
    t = FATO_FALSO.sub(" ", " ".join(t.split()))
    return bool(FATO_CONCRETO.search(t)) and (not FATO_DUVIDA.search(t) or "confirmad" in t)


def ia_segura(a):
    """True se a IA barra o aviso: só quando reprova E aponta um fato concreto contra. Dúvida ou confiança baixa não barram:
    o método (preço justo) vem primeiro, e a ressalva vai escrita no aviso. Um jogador fora também não barra (desfalque_basta)."""
    p = (a.get("analise") or {}).get("parecer") or {}
    if p.get("barrada"):  # já barrada numa rodada anterior (veio da planilha)
        return True
    return "NAO" in (p.get("veredito") or "").upper().replace("Ã", "A") and fato_concreto(p.get("fato_contra")) and desfalque_basta(p)


def alertar(cfg, res):
    """Manda no Telegram/WhatsApp as value bets novas acima do EV de alerta (uma por seleção, melhor odd)."""
    if not canais(cfg):
        return 0
    if not cfg.get("alerta_pre_jogo", True):  # escolha do usuário: Telegram só para o ao vivo; o pré-jogo fica no site
        print("Aviso pré-jogo desligado (alerta_pre_jogo): apostas só no site")
        return 0
    teste = "--reenviar" in sys.argv  # teste: manda mesmo as já avisadas e não marca como avisadas
    ja = set() if teste else (set(json.loads(ALERTADOS.read_text(encoding="utf-8"))) if ALERTADOS.exists() else set())
    melhores, seguras = {}, {}
    for a in res["apostas"]:
        k = f"{a['jogo']}|{a['mercado']}|{a['selecao']}"
        an = a.get("analise") or {}
        if an.get("selo") == "descartada":
            continue  # o analista (Shin + modelo) não confirmou valor
        if ia_segura(a):  # fica na planilha para conferir se a IA acerta ao barrar
            seguras[k] = an["parecer"]["fato_contra"]
            continue
        ev_ref = an.get("ev_ajustado", a["ev"])
        if ev_ref >= cfg.get("alerta_ev_minimo", 0.04) and k not in ja:
            melhores.setdefault(k, []).append(a)
    for k, fato in seguras.items():
        print(f"Sem aviso (IA apontou fato contra): {k} | {fato[:160]}")
    novas = []
    for k, lst in melhores.items():
        lst.sort(key=lambda x: -x["odd"])
        novas.append((k, lst[0], [x["casa"] for x in lst[1:]]))
    mudancas = [a for a in res["apostas"] if (a.get("analise") or {}).get("mudou_de")
                and f"{a['jogo']}|{a['mercado']}|{a['selecao']}" in ja]
    vistos_m = set()
    mudancas = [a for a in mudancas if not ((a["jogo"], a["selecao"]) in vistos_m or vistos_m.add((a["jogo"], a["selecao"])))]
    novas.sort(key=lambda t: -(t[1].get("analise") or {}).get("ev_ajustado", t[1]["ev"]))
    novas = novas[: cfg.get("max_alertas", 5)]
    if mudancas:
        lm = [("Atualização do analista (escalação/notícias)", True)]
        for a in mudancas:
            an = a["analise"]; p = an.get("parecer") or {}
            sel = "Empate" if a["selecao"] == "Draw" else a["selecao"]
            lm += [("", False), (f"{a['jogo']}: {sel} @ {a['odd']:.2f}", False),
                   (f"Antes: {an['mudou_de']}  ->  Agora: {p.get('veredito', '?')}", True)]
            if p.get("resumo"):
                lm.append((p["resumo"], False))
        enviar(cfg, lm)
    if not novas:
        return len(mudancas)
    linhas = [("Radar do Rafa" + (" (DEMO)" if res.get("demo") else "") + (" (TESTE)" if teste else ""), True)]
    emoji = {"Futebol": "⚽", "Basquete": "🏀", "Tênis": "🎾"}
    for k, a, outras in novas:
        ini = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00")).astimezone(TZ_BR)
        sel = "Empate" if a["selecao"] == "Draw" else a["selecao"]
        an = a.get("analise") or {}
        p = an.get("parecer") or {}
        ev = an.get("ev_ajustado", a["ev"])
        linhas += [("", False), (f"{emoji.get(a['esporte'], '🏅')} {com_bandeira(a['liga'], a.get('sport_key'))} · {ini:%d/%m %H:%M}" + (" · ⚡ desajustada" if a.get("desajustada") else ""), False),
                   (a["jogo"], False),
                   (f"➡️ {MERCADOS_PT.get(a['mercado'], a['mercado'])}: {sel} @ {a['odd']:.2f}" + ("" if "unibet" in a['casa'].lower() else f" ({a['casa']})"), True),
                   (f"EV {ev * 100:.1f}% · {a['stake_pct'] * 100:.1f}% da banca = R$ {a['stake']:.0f}", False)]
        if p:
            conf = {"alta": "alta", "media": "média", "baixa": "baixa"}.get(p.get("confianca"))
            contra = "NAO" in (p.get("veredito") or "").upper().replace("Ã", "A")
            linhas.append(("🤖 " + ("IA com ressalva, sem fato concreto contra" if contra else p.get("veredito", "?")) + (f" · confiança {conf}" if conf else "") + (f": {p['resumo']}" if p.get("resumo") else ""), False))
        else:
            linhas.append(("🤖 sem parecer da IA", False))
        ja.add(k)
    enviar(cfg, linhas)
    if not res.get("demo") and not teste:
        ALERTADOS.write_text(json.dumps(sorted(ja)[-3000:], ensure_ascii=False), encoding="utf-8")
    return len(novas)

BTTS_USO = RAIZ / "dados" / "btts_odds_api.json"  # uso diário das consultas extras na The Odds API
GRUPOS_COTA = ("btts", "basquete", "futebol", "escanteios")  # ordem de prioridade da cota
MERC_API = {"pontos_time": "team_totals", "gols_time": "team_totals", "pontos_1t": "totals_h1", "h2h": "h2h", "totals": "totals", "spreads": "spreads", "btts": "btts",
            "escanteios": "alternate_totals_corners"}


def _preco_api(d, it, casar, excl):
    """Melhor odd (casa, odd) da seleção `it` na resposta de odds de um evento da The Odds API."""
    b, merc, sel = it["base"], it["mercado"], it["selecao"]
    alvo_nome, alvo_ponto, alvo_time = None, None, None
    if merc == "btts":
        alvo_nome = "Yes" if sel == "Sim" else "No"
    elif merc == "h2h":
        alvo_nome = "Draw" if sel == "Draw" else sel
    elif merc in ("pontos_time", "gols_time"):
        alvo_time, alvo_nome, pt = sel.rsplit(" ", 2)
        alvo_ponto = float(pt)
    elif merc in ("totals", "escanteios", "pontos_1t"):
        alvo_nome, alvo_ponto = sel.split()[0], float(sel.split()[1])
    elif merc == "spreads":
        nome, pt = sel.rsplit(" ", 1)
        alvo_nome, alvo_ponto = nome, float(pt)
    melhor = None
    for bk in d.get("bookmakers", []):
        if any(x in (bk.get("key", "") + bk.get("title", "")).lower() for x in excl):
            continue
        for mk in bk.get("markets", []):
            if mk.get("key") != MERC_API[merc]:
                continue
            for o in mk.get("outcomes", []):
                nome_ok = (o.get("name") == alvo_nome if merc not in ("h2h", "spreads") or alvo_nome == "Draw"
                           else casar(alvo_nome, [o.get("name", "")], 0.6) is not None)
                if alvo_time and not (o.get("description") and casar(o["description"], [b["casa_time"], b["fora_time"]], 0.6)
                                      == (b["casa_time"] if alvo_time == b["casa_time"] else b["fora_time"])):
                    continue
                if nome_ok and (alvo_ponto is None or abs(float(o.get("point", 1e9)) - alvo_ponto) < 1e-6):
                    if not melhor or o["price"] > melhor[1]:
                        melhor = (bk.get("title", bk.get("key")), o["price"])
    return melhor


def plano_pago(cfg, cota, usada_mes, usadas_hoje, hoje_br, agora=None):
    """The Odds API paga: {"pre": créditos do pré-jogo hoje, "vivo": créditos do ao vivo hoje}, ou None no plano grátis.
    O total do dia é o que resta dividido pelos dias até renovar, com um máximo: assim a cota dura o mês inteiro."""
    import calendar
    if cota is None or usada_mes is None or cota + usada_mes < 5000:
        return None
    import semana
    renova = int(cfg.get("odds_api_renova_dia", 0)) or semana.renova_dia() or 0
    # os créditos zeram às 00:00 UTC (21h de Brasília do último dia do mês), no meio do nosso dia, que vira às 6h: dali em diante
    # a cota já é a do mês novo e não pode ser tratada como a do último dia do mês velho
    utc = (agora or datetime.now(timezone.utc)).date()
    virou = renova == 1 and utc.day == 1 and hoje_br == utc - timedelta(days=1)
    if virou:
        hoje_br = utc
    if renova:
        ult = lambda a, m: min(renova, calendar.monthrange(a, m)[1])
        a, m = hoje_br.year, hoje_br.month
        if hoje_br.day >= ult(a, m):
            a, m = (a + 1, 1) if m == 12 else (a, m + 1)
        dias = max(1, (hoje_br.replace(year=a, month=m, day=ult(a, m)) - hoje_br).days)
    else:
        dias = 31  # dia da renovação ainda não confirmado: conta o mês cheio, para nunca faltar
    acesso = semana.dias_acesso(hoje_br)
    if acesso and not cfg.get("odds_api_vai_renovar", False):  # a assinatura acaba antes de os créditos zerarem: gasta até lá
        dias = min(dias, acesso)
    # sobra de segunda a quinta guardada para outros dias (fim de semana) não entra na conta comum
    base = (cota + (usada_mes if virou else usadas_hoje) - semana.reservado(hoje_br)) // dias
    # modo "gastar tudo": nos últimos dias antes de renovar, ou antes disso se no ritmo atual (média dos últimos dias,
    # com folga de 15%) vai sobrar crédito na renovação
    media = semana.media_uso()
    fim = bool(renova) and (dias <= int(cfg.get("odds_api_fim_ciclo_dias", 3))
                            or (media is not None and cota - semana.reservado(hoje_br) > dias * media * 1.15))
    if not fim:  # nos últimos dias antes de renovar não há teto: crédito não passa para o mês seguinte
        base = min(int(cfg.get("odds_api_pago_dia_max", 2000)), base)
    total = max(0, base + semana.bonus(hoje_br))
    if virou:
        total += max(0, usadas_hoje - usada_mes)  # o que saiu da cota velha nesta noite não conta na nova
    vivo = int(total * cfg.get("odds_api_pago_parte_vivo", 0.75))
    if cfg.get("odds_api_prioridade_vivo", True) and not fim:  # fim do ciclo: o pré-jogo volta a consultar tudo
        vivo = max(vivo, total - int(cfg.get("odds_api_pre_dia", 3)))
    return {"pre": total - vivo, "vivo": vivo, "fim": fim, "dias": dias}


def creditos_vivo(cfg, cota, usadas, hoje_br, usada_mes=None, agora=None):
    """Plano grátis: créditos do ao vivo hoje = cota que resta / dias até renovar (dia 1º), menos a parte do pré-jogo."""
    import calendar
    import cobertura
    velhas = 0
    if usada_mes is not None and cobertura.dia_da_cota(agora or datetime.now(timezone.utc)).day == 1 and hoje_br.day != 1:
        # 21h do último dia: a cota já é a do mês novo; o que esta noite gastou da velha não conta nela
        hoje_br, velhas, usadas = hoje_br + timedelta(days=1), max(0, usadas - usada_mes), min(usadas, usada_mes)
    dias = calendar.monthrange(hoje_br.year, hoje_br.month)[1] - hoje_br.day + 1
    maximo = int(cfg.get("odds_api_vivo_dia_max", 40))
    verba_pre = cobertura.resta_verba(cfg, cobertura.ler_uso(BTTS_USO, hoje_br), hoje_br)
    if verba_pre is not None:  # mês com verba própria do pré-jogo: todo o resto da cota é do ao vivo
        if dias <= int(cfg.get("odds_api_fim_mes_dias", 3)):  # fim do mês: o pré-jogo guarda só uma liga por dia que falta e o teto cai, para não sobrar
            verba_pre, maximo = min(verba_pre, cobertura.RESERVA * (dias - 1)), cota + usadas
        return velhas + max(0, min(maximo, (cota + usadas - verba_pre) // dias))
    if dias <= int(cfg.get("odds_api_fim_mes_dias", 3)):
        maximo = cota + usadas
    return velhas + max(0, min(maximo, (cota + usadas) // dias - (int(cfg.get("odds_api_pre_dia", 3)) if dias > 1 else 0)))


def renovacao(cfg, hoje_br, pago):
    """Data em que a cota da The Odds API renova (None = desconhecida): grátis no dia 1º; paga no odds_api_renova_dia."""
    import calendar
    import semana
    dia = (int(cfg.get("odds_api_renova_dia", 0)) or semana.renova_dia() or 0) if pago else 0
    if not dia:
        return None
    a, m = hoje_br.year, hoje_br.month
    ult = lambda a, m: min(dia, calendar.monthrange(a, m)[1])
    if hoje_br.day >= ult(a, m):
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return hoje_br.replace(year=a, month=m, day=ult(a, m))


def limite_creditos(cfg, cota, usadas, hoje_br, usada_mes=None):
    """Créditos para gastar hoje: a cota que resta dividida pelos dias até a renovação (dia 1º), com um máximo por dia."""
    import calendar
    pago = plano_pago(cfg, cota, usada_mes, usadas, hoje_br)
    if pago:
        return pago["pre"]
    import cobertura
    parte = cobertura.parte_do_dia(cfg, cobertura.ler_uso(BTTS_USO, hoje_br), hoje_br)
    if parte is not None:  # guarda o bastante para cobrir uma liga se a Pinnacle recusar; o que sobrar passa aos outros dias
        return max(0, min(parte - cobertura.RESERVA, cota + usadas if cota is not None else parte))
    maximo = int(cfg.get("odds_api_creditos_dia_max", 28))
    if cfg.get("odds_api_prioridade_vivo", True):
        maximo = int(cfg.get("odds_api_pre_dia", 3))
    if cota is None:
        return min(maximo, 8)
    dias = calendar.monthrange(hoje_br.year, hoje_br.month)[1] - hoje_br.day + 1
    ao_vivo = int(cfg.get("aovivo_confirma_dia", 0))  # reservado para as confirmações do monitor ao vivo (confirmar.py)
    return max(0, min(maximo, (cota + usadas) // dias - ao_vivo))


def usa_cota(cfg, sem_odds, args, agora=None):
    """As buscas (06:00 e 12:00) e as revisões de 2 em 2 h podem gastar a cota da The Odds API; push e "só publicar" não.
    De madrugada não gasta: o limite do dia é o mesmo, e com o dia andando há mais jogos e mercados abertos."""
    if not sem_odds:
        return True
    hora = (agora or datetime.now(timezone.utc)).astimezone(TZ_BR).hour
    return bool("--analisar" in args and cfg.get("odds_api_nas_revisoes", True) and hora >= int(cfg.get("odds_api_hora_inicio", 8)))


def atualizar_cota(cfg, r):
    """Lê a cota de agora (a consulta /sports é grátis): na revisão, a que está no cache é a da busca anterior."""
    try:
        _, resta, usada = _get("/sports", {"apiKey": cfg["api_key"]})
        if resta is not None:
            r["cota_restante"], r["cota_usada"] = resta, usada
    except Exception as e:
        print(f"cota da The Odds API: {type(e).__name__}")


def dividir_btts(cfg, metodo_btts, uso, agora, limite, agenda=None):
    """Escolhe os melhores jogos de Ambas Marcam do dia (maior chance de "Sim" na Pinnacle, até btts_jogos_dia) e divide
    pelas buscas das 06:00 e 12:00: cada jogo é consultado na busca do horário dele, então o horário com os melhores
    jogos leva mais. Devolve (jogos agora, jogos que ficam para as 12:00, teto de créditos até esta busca, corte)."""
    ini = lambda m: datetime.fromisoformat(m["base"]["inicio"].replace("Z", "+00:00"))
    br = agora.astimezone(TZ_BR)
    vagas = max(0, int(cfg.get("btts_jogos_dia", 5)) - uso.get("btts", 0))
    cand = [m for m in metodo_btts if m["base"]["jogo"] not in uso["jogos"] and ini(m) > agora
            and ini(m).astimezone(TZ_BR).date() == br.date()]
    melhores = sorted(cand, key=lambda m: -m["p_sim"])[:vagas]
    if br.hour >= 11:  # já é a 2ª busca do dia (12:00) ou depois dela
        return melhores, [], limite, None
    h, mi = map(int, cfg.get("btts_corte_noite", "13:30").split(":"))  # folga: o GitHub atrasa a busca das 12:00 até ~1h
    corte = br.replace(hour=h, minute=mi, second=0, microsecond=0)
    cedo, noite = [m for m in melhores if ini(m) <= corte], [m for m in melhores if ini(m) > corte]
    # guarda para a noite até metade do que sobra do Ambas Marcam, conforme os jogos que existem à noite;
    # sem jogo à noite, libera tudo de manhã. Agenda desconhecida (falha na coleta): guarda metade, por segurança
    livre = max(0, limite - len(melhores))
    guardar = livre - livre // 2
    if agenda is not None:
        n = sum(1 for i in agenda if (d := datetime.fromisoformat(i.replace("Z", "+00:00"))) > corte
                and d.astimezone(TZ_BR).date() == br.date())
        guardar = min(guardar, n * int(cfg.get("odds_api_mercados_por_jogo", 3)))
    return cedo, noite, min(limite, len(cedo) + livre - guardar), corte


def odds_api_melhor_preco(cfg, r, metodo_btts, quase_valor, escanteios=(), agenda=None):
    """Consultas dirigidas na The Odds API: procura a melhor odd entre as casas só onde a Pinnacle dá o preço justo e a
    Unibet (grátis) não deu valor. Uma consulta por jogo, só com os mercados necessários (1 crédito por mercado).
    Prioridade: Ambas Marcam > basquete > futebol > escanteios. Cada grupo tem uma cota; o que ele não usa passa adiante."""
    try:
        pago = plano_pago(cfg, int(float(r.get("cota_restante"))), int(float(r.get("cota_usada"))), 0, datetime.now(TZ_BR).date())
    except (TypeError, ValueError):
        pago = None
    if cfg.get("odds_api_prioridade_vivo", True) and not (pago and pago["fim"]):
        # Pinnacle e Unibet já cobrem de graça: não gasta. Sobra o escanteio com preço na Pinnacle e sem odd na Unibet
        metodo_btts, quase_valor = [], []
        escanteios = [e for e in escanteios if e["ev_kambi"] <= -0.5]
    if not cfg.get("api_key") or not (metodo_btts or quase_valor or escanteios):
        return "nada a consultar"
    agora = datetime.now(timezone.utc)
    import cobertura
    hoje_br = cobertura.dia_da_cota(agora)
    uso = cobertura.ler_uso(BTTS_USO, hoje_br)
    # medição por esporte|mercado: [consultas, consultas em que alguma casa tinha preço]; recomeça a cada mês
    med = uso.setdefault("medicao", {})
    try:
        cota = int(float(r.get("cota_restante")))
    except (TypeError, ValueError):
        cota = None
    try:
        usada_mes = int(float(r.get("cota_usada")))
    except (TypeError, ValueError):
        usada_mes = None
    limite = limite_creditos(cfg, cota, uso["usadas"], hoje_br, usada_mes)
    if uso["usadas"] >= limite:
        return f"limite do dia já usado ({uso['usadas']}/{limite} créditos)"
    btts_agora, btts_noite, teto, corte = dividir_btts(cfg, metodo_btts, uso, agora, limite, agenda)
    excl = [x.lower() for x in (cfg.get("casas_excluidas") or [])] + ["pinnacle"]  # Pinnacle é a referência, não a casa
    from analista import casar
    print(f"Ambas Marcam: {len(btts_agora)} jogo(s) nesta busca, {len(btts_noite)} para as 12:00 ({len(metodo_btts)} no método)")
    filas = {g: {} for g in GRUPOS_COTA}
    for m in btts_agora:
        filas["btts"][m["base"]["jogo"]] = {"base": m["base"], "prio": m["p_sim"], "itens": [
            {"base": m["base"], "mercado": "btts", "selecao": "Sim", "p": m["p_sim"], "info": m["info"], "ev_kambi": 0}]}
    com_btts = {m["base"]["jogo"] for m in btts_agora + btts_noite}
    for q in quase_valor:
        if q["base"]["jogo"] in com_btts or q["mercado"] not in MERC_API:
            continue  # jogo do Ambas Marcam: a consulta custa 1 crédito e garante a vaga dos outros
        fila = filas["basquete" if q["base"].get("esporte") == "Basquete" else "futebol"]
        g = fila.setdefault(q["base"]["jogo"], {"base": q["base"], "itens": [], "prio": -1.0})
        g["itens"].append(q)
        g["prio"] = max(g["prio"], q["ev_kambi"])
    for e in escanteios:  # consulta própria
        filas["escanteios"][e["base"]["jogo"] + " (escanteios)"] = {"base": e["base"], "itens": e["itens"], "prio": e["ev_kambi"]}
    ja = {(a["jogo"], a["mercado"], a["selecao"]) for a in r["apostas"] if a.get("origem") == "odds_api"}
    est = {"cota": cota, "novas": 0, "consultas": 0}
    eventos_api = {}

    def consultar(jogo, g, ate):
        b = g["base"]
        ini = datetime.fromisoformat(b["inicio"].replace("Z", "+00:00"))
        if jogo in uso["jogos"] or ini <= agora or ini.astimezone(TZ_BR).date() != hoje_br or (corte and ini > corte):
            return  # de manhã, o que começa depois do corte fica para a busca das 12:00
        import coletor
        if b["sport_key"] in coletor.SEM_ODDS_API:
            return  # copa que a The Odds API não tem
        esp = b.get("esporte", "Futebol")
        melhor_ev = {}  # mercado da API -> quão perto do valor a Unibet chegou
        for it in g["itens"]:
            mk = MERC_API[it["mercado"]]
            n, com = med.get(f"{esp}|{mk}", [0, 0])
            if n >= 4 and not com:
                continue  # 4 consultas e nenhuma casa com esse mercado: para de gastar com ele neste mês
            melhor_ev[mk] = max(melhor_ev.get(mk, -9), it.get("ev_kambi", 0))
        mercs = sorted(melhor_ev, key=lambda m: -melhor_ev[m])[:int(cfg.get("odds_api_mercados_por_jogo", 3))]
        mercs = mercs[:max(0, ate - uso["usadas"])]
        if not mercs or (est["cota"] is not None and est["cota"] < len(mercs)):
            return
        try:
            if b["sport_key"] not in eventos_api:  # lista de eventos: não gasta cota
                eventos_api[b["sport_key"]], _, _ = _get(f"/sports/{b['sport_key']}/events", {"apiKey": cfg["api_key"]})
            ev = next((e for e in eventos_api[b["sport_key"]]
                       if abs((datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) - ini).total_seconds()) <= 3 * 3600
                       and casar(b["casa_time"], [e["home_team"]], 0.6) and casar(b["fora_time"], [e["away_team"]], 0.6)), None)
            if not ev:
                return
            d, rest, _ = _get(f"/sports/{b['sport_key']}/events/{ev['id']}/odds",
                              {"apiKey": cfg["api_key"], "regions": "eu", "markets": ",".join(mercs), "oddsFormat": "decimal"})
        except Exception as e:
            print(f"  odds api {jogo}: {type(e).__name__} {getattr(e, 'code', '')}")
            return
        custo = len(mercs)
        try:
            novo = int(float(rest))
            if est["cota"] is not None and 0 <= est["cota"] - novo <= len(mercs):
                custo = est["cota"] - novo  # custo real informado pela API
            est["cota"] = novo
            r["cota_restante"] = rest
        except (TypeError, ValueError):
            pass
        cobertura.gastar(uso, custo)
        uso["jogos"].append(jogo)
        uso["btts"] = uso.get("btts", 0) + ("btts" in mercs)
        est["consultas"] += 1
        tem = {mk.get("key") for bk in d.get("bookmakers", []) for mk in bk.get("markets", [])
               if not any(x in (bk.get("key", "") + bk.get("title", "")).lower() for x in excl)}
        for m in mercs:
            v = med.setdefault(f"{esp}|{m}", [0, 0])
            v[0] += 1
            v[1] += m in tem
        melhor_item = None
        for it in g["itens"]:
            if MERC_API[it["mercado"]] not in mercs or (b["jogo"], it["mercado"], it["selecao"]) in ja:
                continue
            m = _preco_api(d, it, casar, excl)
            if not m:
                continue
            casa, odd = m
            p = it["p"]
            ev_ = (p * odd - 1) * it["info"].get("fator_ev", 1)
            na_faixa = cfg["odd_minima"] <= odd <= cfg["odd_maxima"]
            desaj = cfg.get("desajuste_ev_minimo", 0.08) <= ev_ <= cfg.get("desajuste_ev_maximo", 0.25)
            print(f"  {jogo} {it['mercado']} {it['selecao']}: melhor {odd} ({casa}) x justa {1 / p:.2f} -> EV {ev_ * 100:.1f}%")
            if ((na_faixa and cfg["ev_minimo"] <= ev_ <= cfg.get("ev_maximo", 0.15)) or desaj) and (not melhor_item or ev_ > melhor_item[0]):
                melhor_item = (ev_, it, casa, odd, na_faixa, desaj)
        if melhor_item:  # uma aposta por consulta: a de maior EV, na casa de melhor odd
            ev_, it, casa, odd, na_faixa, desaj = melhor_item
            p = it["p"]
            frac = min(ev_ / (odd - 1) * cfg["fracao_kelly"], cfg["aposta_maxima_pct"] if na_faixa else cfg.get("desajuste_aposta_maxima_pct", 0.02))
            r["apostas"].append({**it["base"], "casa": casa, "origem": "odds_api", "mercado": it["mercado"], "selecao": it["selecao"],
                                 "odd": odd, "odd_justa": round(1 / p, 3), "prob": round(p, 4), "ev": round(ev_, 4),
                                 "stake": round(cfg["banca"] * frac, 2), "stake_pct": round(frac, 4),
                                 "unidades": round(cfg["banca"] * frac / cfg.get("unidade", 100), 2),
                                 "referencia": "Pinnacle", "mercado_info": it["info"], "desajustada": desaj and not na_faixa,
                                 "por_modelo": False, "busca": "dirigida"})
            est["novas"] += 1

    ordem = {g: sorted(f.items(), key=lambda kv: -kv[1]["prio"]) for g, f in filas.items()}
    for jogo, g in ordem["btts"]:
        consultar(jogo, g, teto)
    # cotas do dia inteiro (manhã + tarde), depois de separar o Ambas Marcam; o que um grupo não usar passa ao próximo
    cotas = cfg.get("odds_api_divisao", {"basquete": 0.52, "futebol": 0.30, "escanteios": 0.18})
    livre = max(0, limite - uso.get("btts", 0) - len(btts_noite))
    sobra = 0
    for nome in GRUPOS_COTA[1:]:
        antes = uso["usadas"]
        direito = max(0, round(livre * cotas.get(nome, 0)) - uso.setdefault("grupos", {}).get(nome, 0)) + sobra
        for jogo, g in ordem[nome]:
            consultar(jogo, g, min(teto, antes + direito))
        gasto = uso["usadas"] - antes
        uso["grupos"][nome] = uso["grupos"].get(nome, 0) + gasto
        sobra = direito - gasto  # de manhã, o que é da noite já está protegido pelo teto
    for nome in GRUPOS_COTA[1:]:  # ainda sobrou: volta pela ordem de prioridade
        for jogo, g in ordem[nome]:
            consultar(jogo, g, teto)
    novas, consultas = est["novas"], est["consultas"]
    BTTS_USO.write_text(json.dumps(uso, ensure_ascii=False), encoding="utf-8")
    r["apostas"].sort(key=lambda a: a["ev"], reverse=True)
    return f"{consultas} jogo(s) consultado(s), {uso['usadas']}/{limite} créditos hoje, {novas} aposta(s) nova(s)"


def demo(cfg):
    """Gera eventos fictícios no mesmo formato da API, para testar o site."""
    rnd = random.Random()
    casas = ["pinnacle", "betfair_ex_eu", "williamhill", "unibet_eu", "marathonbet",
             "onexbet", "betsson", "nordicbet", "sport888", "betonlineag"]
    jogos = [("Futebol", "Brasileirão", "Flamengo", "Palmeiras", 3), ("Futebol", "Premier League", "Arsenal", "Chelsea", 3),
             ("Futebol", "La Liga", "Sevilla", "Betis", 3), ("Futebol", "Serie A", "Roma", "Lazio", 3),
             ("Basquete", "NBA", "Celtics", "Knicks", 2), ("Basquete", "NBA", "Lakers", "Suns", 2),
             ("Tênis", "ATP", "Sinner", "Alcaraz", 2), ("Tênis", "WTA", "Swiatek", "Gauff", 2),
             ("MMA", "UFC", "Lutador A", "Lutador B", 2)]
    apostas = []
    agora = datetime.now(timezone.utc)
    for i, (grupo, liga, casa_t, fora_t, n) in enumerate(jogos):
        nomes = [casa_t, fora_t] + (["Draw"] if n == 3 else [])
        bruto = [rnd.uniform(0.2, 1) for _ in nomes]
        probs = [b / sum(bruto) for b in bruto]
        bks = []
        for ck in casas:
            margem = 1.025 if ck == "pinnacle" else rnd.uniform(1.04, 1.08)
            bks.append({"key": ck, "title": ck.replace("_", " ").title(), "markets": [{"key": "h2h", "outcomes": [
                {"name": nm, "price": round(1 / (p * margem) * rnd.uniform(0.95, 1.07), 2)} for nm, p in zip(nomes, probs)]}]})
        ev = {"home_team": casa_t, "away_team": fora_t, "sport_title": liga,
              "commence_time": (agora + timedelta(hours=3 + i * 5)).isoformat(), "bookmakers": bks}
        apostas += analisar_evento(ev, cfg, grupo)
    return montar_resultado(apostas, len(jogos), ["demo"], None, None, [], demo=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import fontes
    cfg = carregar_config()
    if "--so-publicar" not in sys.argv:  # HTTP 410 da Unibet: o pré-jogo pode esperar; a revisão da escalação, não
        import coletor
        coletor.PRE[0] = True
        coletor.ESPERAS_410[:], coletor.DESCANSO_410[0] = [20, 40, 60], 1800
    usar_demo = "--demo" in sys.argv or ("--auto" in sys.argv and not cfg.get("api_key") and not fontes.SO_PAGAS[0])
    if "--busca-extra" in sys.argv and CACHE.exists() and cfg.get("busca_paga_1x2", False):
        # 2ª busca do dia (12:00): só se a cota do mês sobrar; guarda ~12 consultas por dia restante do mês
        import calendar
        hoje = datetime.now(timezone.utc)
        dias_rest = calendar.monthrange(hoje.year, hoje.month)[1] - hoje.day + 1
        cota = json.loads(CACHE.read_text(encoding="utf-8")).get("cota_restante")
        try:
            cota = int(float(cota))
        except (TypeError, ValueError):
            cota = None
        reserva = dias_rest * int(cfg.get("cota_reserva_por_dia", 12))
        if cota is None or cota < reserva + 15:
            print(f"2ª busca pulada: cota {cota} < reserva {reserva} (+15). Usando as odds da manhã.")
            sys.argv.append("--sem-odds")
        else:
            print(f"2ª busca liberada: cota {cota}, reserva {reserva}.")
    sem_odds = ("--sem-odds" in sys.argv and CACHE.exists() and not usar_demo
                and not json.loads(CACHE.read_text(encoding="utf-8")).get("demo"))  # nunca reaproveita dados de demonstração
    if sem_odds:  # revisão ao longo do dia: reaproveita as odds da manhã (não gasta cota)
        r = json.loads(CACHE.read_text(encoding="utf-8"))
        agora = datetime.now(timezone.utc)
        fim = fim_do_dia(cfg)
        excl = [x.lower() for x in (cfg.get("casas_excluidas") or [])]
        r["apostas"] = [a for a in r["apostas"] if not any(x in a["casa"].lower() for x in excl)]
        r["apostas"] = [a for a in r["apostas"] if datetime.fromisoformat(a["inicio"].replace("Z", "+00:00")) > agora
                        and (not cfg.get("somente_jogos_do_dia", True)
                             or datetime.fromisoformat(a["inicio"].replace("Z", "+00:00")) <= fim)]
        for a in r["apostas"]:
            (a.get("analise") or {}).pop("mudou_de", None)
    else:
        r = demo(cfg) if usar_demo else buscar(cfg)
    print(f"{r['eventos_analisados']} eventos, {len(r['apostas'])} value bets. Cota restante: {r['cota_restante']}")
    for a in r["apostas"][:20]:
        print(f"{a['ev']*100:5.1f}%  {a['odd']:>5}  (justa {a['odd_justa']})  {a['selecao']:<20} {a['jogo']:<35} {a['casa']}  R$ {a['stake']}")
    if sem_odds:
        r["erros"] = []  # erros da busca guardada são antigos; os desta rodada aparecem depois da coleta
    for e in r["erros"]:
        print("ERRO", e)
    # rodada pedida pelo monitor: só confere resultados e publica o site (não consulta Pinnacle/Unibet nem registra apostas)
    so_publicar = "--so-publicar" in sys.argv and sem_odds
    if so_publicar:
        print("Modo só publicar: sem coleta de odds")
    so_jogos, so_chaves = jogos_pedidos(sys.argv) if sem_odds else (set(), set())
    if cfg.get("coletor_gratis") and not r["demo"] and not so_publicar:  # nossa API grátis: Pinnacle + Kambi, 20 ligas, sem cota
        try:
            import coletor
            import cobertura
            fresco = None
            if "--analisar" in sys.argv:  # preço de agora da Pinnacle no lugar da cópia de até 15 min
                try:
                    import oddspapi
                    fresco = oddspapi.Fresco(cfg, completa=not sem_odds)
                except Exception as e:
                    print(f"ERRO preço de agora: {type(e).__name__} {e}", flush=True)
            if fontes.LIGADO[0] and not fontes.BASQ_ATUAL[0]:
                import nba_pre
                nba_pre.MODO[0] = "busca" if "--analisar" in sys.argv and not so_jogos else None
            if so_jogos:
                print(f"Revisão só de {len(so_jogos)} jogo(s): {', '.join(sorted(so_jogos))}", flush=True)
            extra, n_ev, errs = coletor.buscar_gratis(cfg, so_hoje=cfg.get("somente_jogos_do_dia", True), fresco=fresco, poupar=sem_odds, so_jogos=so_jogos,
                                                      so_ligas={l[0] for l in coletor.LIGAS + coletor.LIGAS_BASQ if l[3] in so_chaves} or None,
                                                      cobrir=cobertura.criar(cfg, r) if "--analisar" in sys.argv and not fontes.LIGADO[0] else None)
            antigas = {(a["jogo"], a["mercado"], a["selecao"]): a.get("analise") for a in r["apostas"] if a.get("origem") == "coletor"}
            for a in extra:  # guarda a análise já feita do mesmo palpite
                if antigas.get((a["jogo"], a["mercado"], a["selecao"])):
                    a["analise"] = antigas[(a["jogo"], a["mercado"], a["selecao"])]
            # liga que a Pinnacle recusou, ou jogo que esta revisão não olhou: as apostas já publicadas dela continuam na lista, com a odd e o horário originais
            parada = coletor.pausa_unibet() and not coletor.pausa_unibet().get("so_pacote")  # Unibet pausada: nada foi olhado
            na_plan = {(p["evento_id"], p["mercado"], p["selecao"]) for p in ler_planilha()} if coletor.SEM_REFERENCIA or so_jogos or parada else set()
            novas_ = {(a["evento_id"], a["mercado"], a["selecao"]) for a in extra}
            guardadas = [a for a in r["apostas"] if a.get("origem") == "coletor"
                         and (a.get("liga") in coletor.SEM_REFERENCIA or parada or so_jogos and a.get("evento_id") not in so_jogos)
                         and (k := (a.get("evento_id"), a["mercado"], a["selecao"])) in na_plan and k not in novas_
                         and datetime.fromisoformat(a["inicio"].replace("Z", "+00:00")) > datetime.now(timezone.utc)]
            if guardadas:
                print(f"Pinnacle recusou {', '.join(sorted(coletor.SEM_REFERENCIA)) or 'nada'}; {len(guardadas)} aposta(s) publicada(s) mantida(s) na lista")
            r["apostas"] = [a for a in r["apostas"] if a.get("origem") != "coletor"] + extra + guardadas
            r["apostas"].sort(key=lambda a: a["ev"], reverse=True)
            r["eventos_analisados"] = r.get("eventos_analisados", 0) + n_ev
            r["erros"] = r.get("erros", []) + errs
            print(f"API grátis (Pinnacle + Kambi): {n_ev} jogos, {len(extra)} apostas")
            if fresco:
                try:
                    print(f"Preço de agora da Pinnacle (OddsPapi): {fresco.fechar()}", flush=True)
                except Exception as e:
                    print(f"ERRO preço de agora: {type(e).__name__} {e}", flush=True)
            for e in errs:
                print("ERRO", e)
            if usa_cota(cfg, sem_odds, sys.argv) and not fontes.LIGADO[0]:  # modelo novo: os créditos são do pré-jogo do basquete
                if sem_odds:
                    atualizar_cota(cfg, r)
                print(f"Melhor odd (The Odds API): {odds_api_melhor_preco(cfg, r, coletor.METODO_BTTS, coletor.QUASE_VALOR, coletor.ESCANTEIOS_PIN, coletor.AGENDA if coletor.AGENDA_COMPLETA else None)}")
        except Exception as e:
            print(f"API grátis falhou: {e}")
    if "--escalacao" in sys.argv and sem_odds and not r["demo"]:
        # pedida pelo monitor 20 min antes do jogo: a IA revê as apostas pendentes com a escalação; sem coleta e sem créditos
        import analista
        agora_ = datetime.now(timezone.utc)
        perto = [p for p in ler_planilha() if p["resultado"] == "pendente"
                 and timedelta(0) < datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) - agora_ <= timedelta(minutes=45)]
        try:
            print(f"Lista oficial da NBA: {len(analista.lista_nba(agora_.isoformat()))} times", flush=True)
        except Exception as e:
            print(f"Lista oficial da NBA indisponível: {e}", flush=True)
        ks = {(chave_jogo(p), p["mercado"], p["selecao"]) for p in perto}
        parte = {"apostas": [a for a in r["apostas"] if (chave_jogo(a), a["mercado"], a["selecao"]) in ks]}
        if perto:
            analista.enriquecer(parte, cfg, revisao=True, pendentes=perto, escalacao=True)
            print(f"Pareceres da IA anotados na planilha: {anotar_pareceres(parte['apostas'] + perto)}")
        print(f"Revisão da escalação: {len(perto)} aposta(s) em jogos que vão começar", flush=True)
        try:
            pos_escalacao(cfg)
        except Exception as e:
            print(f"ERRO pós-escalação: {type(e).__name__} {e}", flush=True)
    elif "--analisar" in sys.argv and not r["demo"] and r["apostas"]:
        import analista
        pend = sem_parecer()
        analista.enriquecer(r, cfg, revisao=sem_odds, pendentes=pend, cortadas=fora_pelos_filtros(r["apostas"], cfg))
        print(f"Pareceres da IA anotados na planilha: {anotar_pareceres(r['apostas'] + pend)}")
        CACHE.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Analista: {r['analista']}")
    if so_publicar:
        print(f"Planilha: {liquidar(cfg)} resultado(s) preenchido(s).")
        if not r["demo"]:  # o site não pode mostrar aposta que os filtros cortaram (o cache é de antes deles)
            import odd_alta
            r["apostas"] = odd_alta.filtrar_pre(valor_em_todos_metodos(confirmadas_basquete(r["apostas"], cfg), cfg), cfg, ler_planilha(), anotar=False)
            na_planilha = {(p["evento_id"], p["mercado"], p["selecao"]) for p in ler_planilha()}
            r["apostas"] = [a for a in r["apostas"] if a.get("esporte") != "Basquete" or (a.get("evento_id"), a["mercado"], a["selecao"]) in na_planilha]
    elif not r["demo"]:
        import odd_alta
        r["apostas"] = odd_alta.filtrar_pre(valor_em_todos_metodos(confirmadas_basquete(r["apostas"], cfg), cfg), cfg, ler_planilha())
        antes = len(r["apostas"])
        r["apostas"] = resolver_conflitos(r["apostas"], ler_planilha())
        print(f"Conflitos: {antes - len(r['apostas'])} aposta(s) contraditória(s) removida(s) (sentidos opostos no mesmo jogo)")
        print(f"Planilha: {registrar_planilha(r)} nova(s), {liquidar(cfg)} resultado(s) preenchido(s).")
        if "--analisar" in sys.argv:
            try:
                fechar_pareceres(r, cfg)
            except Exception as e:
                print(f"ERRO pareceres da planilha: {type(e).__name__} {e}", flush=True)
        try:
            print(f"Odds altas fora: {odd_alta.liquidar()} resultado(s)")
        except Exception as e:
            print(f"ERRO odds altas: {type(e).__name__} {e}", flush=True)
        if "--analisar" in sys.argv:  # preço de agora da Pinnacle nas apostas novas: só anota, não muda aposta nem alerta
            try:
                import coletor
                import oddspapi
                print(f"Preço reconferido (OddsPapi): {oddspapi.conferir(cfg, ler_planilha(), coletor.PIN_ID)}", flush=True)
                print(f"Trocas de preço: {oddspapi.liquidar_trocas()} resultado(s)", flush=True)
            except Exception as e:
                print(f"ERRO preço reconferido: {type(e).__name__} {e}", flush=True)
    if not r["demo"]:
        try:
            import historico_ia
            print(f"Histórico da IA: {historico_ia.conferir()} resultado(s) de apostas fora da planilha")
        except Exception as e:
            print(f"histórico da IA: {e}")
    if not r["demo"] and cfg.get("coletor_gratis") and not so_publicar and not so_jogos:
        try:  # odds pré-jogo da Pinnacle para o monitor ao vivo saber quem é o favorito
            import aovivo
            aovivo.atualizar_favoritos(aovivo._ler(aovivo.FAVORITOS, {}), cfg, robo=True)
        except Exception as e:
            print(f"favoritos: {e}")
    if not r["demo"]:
        try:
            import coletor
            coletor.guardar_saude(coletor.SAUDE_BOT)
            if fontes.LIGADO[0]:
                import aviso_dono
                aviso_dono.fontes_paradas(RAIZ / "dados" / "aviso_fontes.json")
            coletor.PRE[0] = True  # também nas rodadas de só publicar: o aviso que falhou é tentado de novo
            coletor.avisar_pausa()
        except Exception as e:
            print(f"saúde das fontes: {e}")
    if "--publicar" in sys.argv:
        publicar(r, cfg, sys.argv[sys.argv.index("--publicar") + 1])
    if ("--alertar" in sys.argv or "--whatsapp" in sys.argv) and not r["demo"]:
        print(f"Alertas ({', '.join(canais(cfg)) or 'nenhum canal'}): {alertar(cfg, r)} enviado(s).")
