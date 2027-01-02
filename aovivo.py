"""Monitor ao vivo (grátis): gols, escanteios e favorito/super favorito perdendo, com EV+ real.

Roda em turnos de ~5h50 no GitHub Actions (4 por dia = 24h). A cada minuto:
  1. odds PRÉ-JOGO da Pinnacle (20 ligas, atualizadas a cada 15 min) definem quem é o favorito
     - super favorito: odd pré-jogo <= 1,50 | favorito: <= 2,00 perdendo, <= 1,80 empatando
  2. jogos AO VIVO na Kambi (placar, minuto, odds) e na Pinnacle (odds ao vivo = preço justo)
  3. alerta se o favorito está perdendo, entre os minutos 10 e 75, e a odd ao vivo da Kambi
     tem EV entre o mínimo e o máximo realista contra a Pinnacle ao vivo
Uso: python aovivo.py [minutos]
"""
import html
import json
import math
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import acompanhar
import aviso_dono
import balldontlie
import barradas
import caca
import canto_confere
import canto_limite
import cantos_movi
import confirmar
import bot
import agenda
import aovivo_nba
import tenis
import coletor
import contexto
import cs2
import economia
import el_gatilho
import espn
import escanteio_time
import ferias
import prioridade
import fotos_cantos
import odd_propria
import linha_baixa
import movi
import odd_alta
import relogio
import pausa as pausa_robos
import pinnodds
import pinnradar
import placa
import posse
import sincronia
import revisao
import segunda
import sem_preco
import sombra_espn
import sombra_nba
import fonte_stats
import gol_odd
import gols_fontes
import turno
import futebol_perfil
import gatilho
from analista import casar

RAIZ = Path(__file__).resolve().parent
FAVORITOS = RAIZ / "dados" / "favoritos.json"
AVISADOS = RAIZ / "dados" / "aovivo_avisados.json"
PLAN_AV = RAIZ / "dados" / "planilha_aovivo.json"
PLAN_AV_CSV = RAIZ / "dados" / "planilha_aovivo.csv"
PLAN_QUASE = aovivo_nba.PLAN_QUASE
quase = aovivo_nba.quase
KAMBI_LIVE = f"{coletor.KAMBI}/listView/football/all/all/all/in-play.json?lang=en_GB&market=GB"
CAMINHOS = {l[2]: l[0] for l in coletor.LIGAS}


def _ler(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return padrao


def _over25(j):
    """Chance de Over 2.5 pela Pinnacle antes do jogo, ou None. É o que melhor prevê os gols do 2º tempo (backtest/over_a_frente.py)."""
    t = (j.get("totals") or {}).get(2.5) or {}
    try:
        return round(coletor._shin({"Over": t["over"], "Under": t["under"]})["Over"], 4)
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def atualizar_favoritos(fav, cfg=None, robo=False):
    """Guarda a odd pré-jogo da Pinnacle de cada jogo das 20 ligas (antes de começar)."""
    agora = datetime.now(timezone.utc)
    for nome, pin_id, kpath, sk, _ in coletor.LIGAS:
        # só liga com jogo em 48 h; se a Unibet falhar, as ligas principais são consultadas assim mesmo (nenhum favorito se perde)
        if not coletor.jogo_perto(kpath, na_duvida=sk not in coletor.SO_COM_JOGO):
            continue
        if coletor.liga_vazia(pin_id):
            continue  # liga parada: volta a ser consultada em 3 h
        if economia.pula_liga(cfg or {}, kpath, robo):
            continue  # sem jogo nas próximas 2 h: basta 1 leitura a cada 3 h
        try:
            jogos = (economia.lida_agora(cfg or {}, pin_id) if robo else None) or coletor.pinnacle(pin_id)
        except Exception as e:
            if getattr(e, "code", None) == 401 or "401" in str(e):  # liga parada sem cópia em cache: não insiste por 3 h
                coletor.marcar_vazia(pin_id)
            continue
        coletor.marcar_vazia(pin_id, not jogos)
        for j in jogos.values():
            try:
                ini = datetime.fromisoformat(j["inicio"].replace("Z", "+00:00"))
            except Exception:
                continue
            if ini <= agora or not j["h2h"].get("home") or not j["h2h"].get("away"):
                continue  # só odds de antes do jogo começar
            fav[f"{j['casa']}|{j['fora']}"] = {"liga": nome, "inicio": j["inicio"], "casa": j["casa"], "fora": j["fora"],
                                               "odd_casa": j["h2h"]["home"], "odd_fora": j["h2h"]["away"], "over25": _over25(j)}
    # limpa jogos com mais de 1 dia
    for k in [k for k, v in fav.items() if (agora - datetime.fromisoformat(v["inicio"].replace("Z", "+00:00"))).days >= 1]:
        fav.pop(k)
    FAVORITOS.parent.mkdir(exist_ok=True)
    FAVORITOS.write_text(json.dumps(fav, ensure_ascii=False), encoding="utf-8")


def pinnacle_ao_vivo():
    """{(casa, fora): {"h2h": {...}, "gols": {linha: {over, under}}, "escanteios": {...}, "cantos": (c, f)}} ao vivo na Pinnacle."""
    ms = sincronia.pin(f"{coletor.PIN}/sports/29/matchups/live")
    reg, cantos_de, placar_de = {}, {}, {}
    for m in ms:
        if m.get("type") != "matchup":
            continue
        ps = {p.get("alignment"): p for p in m.get("participants", [])}
        if "home" not in ps or "away" not in ps:
            continue
        nome = lambda p: p.get("name", "").replace(" (Corners)", "")
        if m.get("units") == "Regular":  # ao vivo vem com parentId (o jogo pré-jogo)
            reg[m["id"]] = (nome(ps["home"]), nome(ps["away"]))
            placar_de[reg[m["id"]]] = ((ps["home"].get("state") or {}).get("score"), (ps["away"].get("state") or {}).get("score"))
        elif m.get("units") == "Corners":
            cantos_de[m["id"]] = ((nome(ps["home"]), nome(ps["away"])),
                                  ((ps["home"].get("state") or {}).get("score"), (ps["away"].get("state") or {}).get("score")))
    out = {}
    novo = lambda: {"h2h": {}, "gols": {}, "escanteios": {}, "cantos": None, "gols_1t": {}, "idade": idade}
    url = f"{coletor.PIN}/sports/29/markets/live/straight"
    mercados = sincronia.pin(url)
    idade = coletor.IDADE.get(url)
    for mk in mercados:
        if mk.get("status") != "open":
            continue
        mid = mk.get("matchupId")
        if mk.get("period") == 1 and mk.get("type") == "total" and mid in reg:  # gols só do 1º tempo
            j = out.setdefault(reg[mid], novo())
            j["placar"] = placar_de.get(reg[mid])
            j["gols_1t"][float(mk["prices"][0]["points"])] = {p["designation"]: coletor._dec(p["price"]) for p in mk["prices"]}
        if mk.get("period") != 0:
            continue
        if mid in reg:
            j = out.setdefault(reg[mid], novo())
            j["placar"] = placar_de.get(reg[mid])
            if mk.get("type") == "moneyline" and not mk.get("isAlternate"):
                j["h2h"] = {p["designation"]: coletor._dec(p["price"]) for p in mk["prices"]}
            elif mk.get("type") == "total":
                j["gols"][float(mk["prices"][0]["points"])] = {p["designation"]: coletor._dec(p["price"]) for p in mk["prices"]}
        elif mid in cantos_de and mk.get("type") == "total":
            chave, cnt = cantos_de[mid]
            j = out.setdefault(chave, novo())
            j["cantos"] = cnt
            j["escanteios"][float(mk["prices"][0]["points"])] = {p["designation"]: coletor._dec(p["price"]) for p in mk["prices"]}
    # jogo só com o 1º tempo aberto fica de fora: as outras regras precisam das odds do jogo inteiro
    return {k: j for k, j in out.items() if j["h2h"] or j["gols"] or j["escanteios"]}


CFG_SOMBRA = {}  # a configuração do turno, para a sombra da economia
_K_VOLTA = {}  # evento -> totais da Kambi desta volta (as duas passadas do jogo acompanhado usam a mesma consulta)


def kambi_totais_ao_vivo(evento_id, foto=False):
    if evento_id in _K_VOLTA:
        return _K_VOLTA[evento_id]
    economia.odds_fut(CFG_SOMBRA, evento_id, foto)  # modo sombra: só anota se esta consulta seria dispensável
    if not foto:
        gatilho.odds(evento_id, economia._JOGOS_FUT.get(str(evento_id), True))  # idem, com a The Odds API como gatilho
    _K_VOLTA[evento_id] = _kambi_totais_ao_vivo(evento_id)
    return _K_VOLTA[evento_id]


_LIDOS_FUT = set()   # jogos de futebol com odds lidas nesta volta
_VIZINHOS = []       # os da volta anterior: provavelmente serão lidos de novo, e cabem na mesma consulta


def _virar_vizinhos(d):
    """Começo da volta: quem foi lido na anterior e segue na lista ao vivo pode dividir a consulta."""
    vivos = {e.get("event", {}).get("id") for e in d.get("events", [])}
    _VIZINHOS[:] = [i for i in sorted(_LIDOS_FUT) if i in vivos]
    _LIDOS_FUT.clear()


def _listas_juntas(cfg):
    """Futebol nosso e NBA/EuroLeague rolando ao mesmo tempo, e as duas listas seriam lidas agora: lê a lista única."""
    if coletor._novas() or not cfg.get("vivo_lista_unica", False) or not any(_liga_de(e.get("event", {})) for e in _ULT_FUT) or agenda.pular_futebol(cfg):
        return
    ligas = {l: aovivo_nba.LIGAS_AV[l][1] for l, evs in aovivo_nba._ULTIMA.items() if evs and not sincronia.lista_vazia(aovivo_nba.LIGAS_AV[l][1])
             and not agenda.pular_basquete(cfg, f"basketball/{l}") and not economia.pula_basquete(cfg, l)}
    if ligas:
        try:
            sincronia.lista_unica(KAMBI_LIVE, ligas)
        except Exception as ex:
            print(f"lista única: {type(ex).__name__} {getattr(ex, 'code', '')}", flush=True)


_ULT_FUT = []        # jogos da última lista de futebol


def _kambi_totais_ao_vivo(evento_id):
    """Linhas ao vivo da Kambi: {"gols": {linha: {Over, Under}}, "escanteios": {...}} (jogo inteiro) e "gols_1t"."""
    d = sincronia.ler_junto(sincronia.url_jogo(evento_id), [sincronia.url_jogo(i) for i in _VIZINHOS if i != evento_id])
    _LIDOS_FUT.add(evento_id)
    return _totais_da_resposta(d)


def _totais_da_resposta(d):
    out = {"gols": {}, "escanteios": {}, "gols_1t": {}, "escanteios_1t": {}, "escanteios_time": {}}
    for b in d.get("betOffers", []):
        rot = b.get("criterion", {}).get("label") or ""
        campo = {"Total Goals": "gols", "Total Corners": "escanteios", "Total Goals - 1st Half": "gols_1t",
                 "Total Corners - 1st Half": "escanteios_1t"}.get(rot)
        alvo = out[campo] if campo else out["escanteios_time"].setdefault(rot[len("Total Corners by "):], {}) if rot.startswith("Total Corners by ") else None
        if alvo is None or b.get("suspended"):
            continue
        for o in b.get("outcomes", []):
            if o.get("type") in ("OT_OVER", "OT_UNDER") and o.get("line") is not None and o.get("odds") and o.get("status", "OPEN") == "OPEN":
                alvo.setdefault(o["line"] / 1000, {})["Over" if o["type"] == "OT_OVER" else "Under"] = o["odds"] / 1000
    return out


# ---------------------------------------------------------------- momento do jogo
HIST = {}      # evento Kambi -> [(minuto, {cantos_c, cantos_f, verm_c, verm_f, chutes_c, chutes_f, gol_c, gol_f})]
ESPN_ID = {}   # evento Kambi -> (liga ESPN, id) ou None
LESAO = {}     # evento Kambi -> [(minuto, "c"/"f", jogador)] titulares substituídos por lesão (texto dos lances da ESPN)
EXTRA = {"faltas": "foulsCommitted", "defesas": "saves", "cruz": "totalCrosses", "imped": "offsides"}
SPORT = {l[0]: l[3] for l in coletor.LIGAS}


def _vale_ficha(cfg, e):
    """Por quantos segundos serve a ficha da ESPN já lida (pedido do usuário, 28/12/2026: menos consultas). 45 s no jogo todo, menos no fim de
    cada tempo com a bola rolando: ali o canto limite precisa da placa de acréscimos na hora, e fica nos 25 s de antes."""
    r = (e.get("liveData") or {}).get("matchClock") or {}
    fim = {"FIRST_HALF": 40, "SECOND_HALF": 85}.get(r.get("periodId"))
    if fim and (r.get("minute") or 0) >= fim and r.get("running") is not False:
        return 25
    return cfg.get("espn_ficha_seg", 25)


def _espn_stats(e, liga_nome):
    """Chutes e chutes ao gol ao vivo pela ESPN (None se a ESPN não cobrir o jogo)."""
    import analista
    ev = e["event"]
    k = ev["id"]
    liga, eid = espn.achar(ESPN_ID, k, lambda: analista.espn_evento({"sport_key": SPORT.get(liga_nome, ""), "inicio": ev["start"],
                                                                     "casa_time": ev["homeName"], "fora_time": ev["awayName"]}), (None, None))
    if not eid:
        return None
    d = json.loads(sincronia.espn(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}", analista._get, _vale_ficha(CFG_SOMBRA, e)))
    try:
        canto_limite.narracao(ev["id"], d.get("commentary"))
    except Exception as ex:
        print(f"narração (acréscimos): {ex}", flush=True)
    comp = d.get("header", {}).get("competitions", [{}])[0]
    id_casa = next((c["team"]["id"] for c in comp.get("competitors", []) if c.get("homeAway") == "home"), None)
    out = {}
    nomes = {}
    for t in d.get("boxscore", {}).get("teams", []):
        lado = "c" if t.get("team", {}).get("id") == id_casa else "f"
        nomes[lado] = t.get("team", {}).get("displayName", "")
        st = {x["name"]: x.get("displayValue") for x in t.get("statistics", [])}
        try:
            out[f"chutes_{lado}"] = float(st.get("totalShots"))
            out[f"gol_{lado}"] = float(st.get("shotsOnTarget"))
        except (TypeError, ValueError):
            return None
        for k, nome in EXTRA.items():  # posse, faltas, defesas, cruzamentos, impedimentos (quando a ESPN traz)
            try:
                out[f"{k}_{lado}"] = float(st.get(nome))
            except (TypeError, ValueError):
                pass
        try:
            out[f"posse_{lado}"] = float(st.get("possessionPct"))
        except (TypeError, ValueError):
            pass
    # titulares que saíram por lesão ("X replaces Y because of an injury")
    titulares = set()
    for r in d.get("rosters", []):
        for p in r.get("roster", []):
            if p.get("starter"):
                titulares.add((p.get("athlete") or {}).get("displayName", ""))
    les = []
    for c in d.get("commentary", []):
        tx = c.get("text") or ""
        mm = re.match(r"Substitution, (.+?)\. .+ replaces (.+?) because of an injury", tx)
        if mm:
            time_, jog = mm.group(1), mm.group(2)
            lado = "c" if casar(time_, [nomes.get("c", ""), nomes.get("f", "")], 0.5) == nomes.get("c") else "f"
            mi = re.match(r"(\d+)", (c.get("time") or {}).get("displayValue") or "")
            if jog in titulares or not titulares:
                les.append((int(mi.group(1)) if mi else 0, lado, jog))
    LESAO[ev["id"]] = les
    return out if all(f"{k}_{l}" in out for k in ("chutes", "gol") for l in "cf") else None


def registrar_momento(e, liga_nome, minuto):
    st = ((e.get("liveData") or {}).get("statistics") or {}).get("football") or {}
    h, a = st.get("home") or {}, st.get("away") or {}
    snap = {"cantos_c": h.get("corners"), "cantos_f": a.get("corners"), "verm_c": h.get("redCards", 0), "verm_f": a.get("redCards", 0)}
    try:
        if coletor._novas():  # modelo de 30/12: estatísticas e lances já vieram na lista (API-Football); nada da ESPN
            snap.update({k: v for k, v in (e.get("_stats") or {}).items() if k.split("_")[0] not in ("cantos", "verm", "amar")})
            canto_limite.lances_api(e["event"]["id"], e.get("_lances") or [])
            esp = None
        elif fonte_stats.ligado(CFG_SOMBRA):  # SportsAPI primeiro, stats da Unibet para conferir, ESPN em último caso
            sc = (e.get("liveData") or {}).get("score") or {}
            gols = [int(sc[k]) for k in ("home", "away") if str(sc.get(k, "")).isdigit()]
            uni = {"cantos_c": snap["cantos_c"], "cantos_f": snap["cantos_f"], "gols": sum(gols) if len(gols) == 2 else None,
                   "dif": abs(gols[0] - gols[1]) if len(gols) == 2 else None, "verm": (snap["verm_c"] or 0) + (snap["verm_f"] or 0)}
            snap.update(fonte_stats.ler(CFG_SOMBRA, e, minuto, uni, lambda: _espn_stats(e, liga_nome),
                                         ((e.get("liveData") or {}).get("matchClock") or {}).get("running") is False) or {})
            esp = None
        else:
            esp = _espn_stats(e, liga_nome)
        if esp:
            snap.update(esp)
            rel, (lg, eid) = (e.get("liveData") or {}).get("matchClock") or {}, ESPN_ID.get(e["event"]["id"]) or (None, None)
            sombra_espn.futebol(CFG_SOMBRA, e["event"]["id"], rel.get("periodId"), minuto, rel.get("running"), esp, sombra_espn.quando(eid, lg))  # só anota
    except Exception:
        pass
    h = HIST.setdefault(e["event"]["id"], [])
    if h and h[-1][0] == minuto:  # uma leitura por minuto de jogo: a mais nova completa a anterior (o ritmo do robô não muda o histórico)
        h[-1] = (minuto, {**h[-1][1], **{k: v for k, v in snap.items() if v is not None}})
    else:
        h.append((minuto, snap))
    HIST[e["event"]["id"]] = h[-40:]


def corrigir_stats(evento_id, esp):
    """A ESPN desmentiu a SportsAPI: o histórico do jogo passa a valer com os números dela (os antigos nunca acima dos de agora)."""
    h = next((v for k, v in HIST.items() if str(k) == str(evento_id)), None)
    if h:
        so = {k: v for k, v in esp.items() if k.split("_")[0] in ("chutes", "gol")}
        h[:] = [(m, {**s, **{k: min(s[k], v) for k, v in so.items() if s.get(k) is not None}}) for m, s in h[:-1]] + [(h[-1][0], {**h[-1][1], **esp})]


def momento(evento_id, janela=10):
    """Diferença dos últimos ~10 minutos: {cantos_c, cantos_f, chutes_c, chutes_f, gol_c, gol_f, verm_c, verm_f}."""
    h = HIST.get(evento_id) or []
    if len(h) < 2:
        return None
    m_atual, atual = h[-1]
    antes = next(((m, s) for m, s in reversed(h[:-1]) if m_atual - m >= janela), None)
    if not antes:
        antes = h[0] if m_atual - h[0][0] >= janela / 2 else None  # aceita meia janela no começo
    if not antes:
        return None
    out = {"minutos": m_atual - antes[0], "verm_c": atual.get("verm_c") or 0, "verm_f": atual.get("verm_f") or 0}
    for k in ("cantos_c", "cantos_f", "chutes_c", "chutes_f", "gol_c", "gol_f", "faltas_c", "faltas_f",
              "defesas_c", "defesas_f", "cruz_c", "cruz_f", "imped_c", "imped_f"):
        a, b = atual.get(k), antes[1].get(k)
        out[k] = None if a is None or b is None else max(0, a - b)
    out["posse_c"], out["posse_f"] = atual.get("posse_c"), atual.get("posse_f")  # posse do jogo até agora
    return out


def lesao_recente(evento_id, lado, minuto, janela=25):
    """Titular do lado ('casa'/'fora') saiu lesionado nos últimos `janela` minutos?"""
    l = "c" if lado == "casa" else "f"
    return next((j for m, ld, j in LESAO.get(evento_id, []) if ld == l and minuto - m <= janela), None)


def _txt_momento(m, casa, fora):
    if not m:
        return ""
    partes = []
    for nome, c, f in ((casa, "c", "f"), (fora, "f", "c")):
        x = [f"{m[f'chutes_{c}']:g} chutes" if m.get(f"chutes_{c}") is not None else None,
             f"{m[f'gol_{c}']:g} no gol" if m.get(f"gol_{c}") is not None else None,
             f"{m[f'cantos_{c}']:g} escanteios" if m.get(f"cantos_{c}") is not None else None]
        partes.append(f"{nome}: " + ", ".join(v for v in x if v))
    verm = f" | vermelhos {m['verm_c']}-{m['verm_f']}" if m["verm_c"] or m["verm_f"] else ""
    return f"Momento (últimos {m['minutos']} min): " + " | ".join(partes) + verm


def _soma(m, k):
    a, b = m.get(f"{k}_c"), m.get(f"{k}_f")
    return None if a is None or b is None else a + b


def momento_ok(m, tipo, lado, lado_fav=None):
    """O momento do jogo confirma a entrada?"""
    if not m:
        return False  # sem histórico suficiente: não entra no escuro
    ch, gl, ca = _soma(m, "chutes"), _soma(m, "gol"), _soma(m, "cantos")
    if tipo in ("gols", "escanteios") and (m["verm_c"] or m["verm_f"]):
        return False  # expulsão muda o jogo: fica de fora
    de, cz, fa = _soma(m, "defesas"), _soma(m, "cruz"), _soma(m, "faltas")
    if tipo == "gols":
        if lado == "Over":
            if ch is None:  # sem chutes da ESPN: só com muita pressão em escanteios
                return (ca or 0) >= 3
            if (gl or 0) >= 2:
                return True
            # 4+ chutes só bastam se o goleiro trabalhou ou a bola está chegando pelos lados (quando a ESPN traz)
            return ch >= 4 and (de is None or de >= 1 or (cz or 0) >= 3)
        morno = (ch is not None and ch <= 2) and (gl or 0) <= 1 and (ca or 0) <= 1
        # jogo morno de verdade: picado (faltas) e sem cruzamentos (quando a ESPN traz)
        return morno and (fa is None or fa >= 2) and (cz is None or cz <= 3)
    if tipo == "escanteios":
        if lado == "Over":
            return ((ca or 0) >= 2 or (ch or 0) >= 4) and (cz is None or cz >= 3)
        return ca == 0 and (ch is None or ch <= 2) and (cz is None or cz <= 2)
    if tipo == "favorito":
        f, o = ("c", "f") if lado_fav == "casa" else ("f", "c")
        if m[f"verm_{f}"]:
            return False  # favorito com expulsão
        pressao_ch = (m.get(f"chutes_{f}") or 0) - (m.get(f"chutes_{o}") or 0)
        pressao_ca = (m.get(f"cantos_{f}") or 0) - (m.get(f"cantos_{o}") or 0)
        if m.get(f"posse_{f}") is not None and m[f"posse_{f}"] < 52:
            return False  # favorito sem a bola não está "em cima"
        if m.get(f"defesas_{o}") is not None and m[f"defesas_{o}"] < 1 and (m.get(f"gol_{f}") or 0) < 2:
            return False  # goleiro adversário não foi exigido
        return pressao_ch >= 2 or pressao_ca >= 2 or (m.get(f"gol_{f}") or 0) >= 2
    return False


# ---------------------------------------------------------------- jogo de trocação
_PERFIL = {}  # liga ESPN -> (hora, {time: (jogos, gols_pro, gols_contra)}, media_gols_por_time)


def perfil_times(liga_nome, casa, fora):
    """Ataque/defesa da temporada (tabela ESPN): força = gols por jogo / média da liga.
    Devolve None sem dados, ou {"cenario": "dois ataques fortes"|"ataque forte x defesa fraca"|None, "txt": [...]}."""
    import analista
    lg = analista.ESPN.get(SPORT.get(liga_nome, ""))
    if not lg:
        return None
    agora = time.monotonic()
    if lg not in _PERFIL or agora - _PERFIL[lg][0] > 6 * 3600:
        try:
            st = json.loads(analista._get(f"https://site.api.espn.com/apis/v2/sports/{lg}/standings"))
            tab = {}
            for ch in st.get("children") or [st]:
                for en in ch.get("standings", {}).get("entries", []):
                    v = {x["name"]: x.get("value") for x in en.get("stats", [])}
                    if v.get("gamesPlayed"):
                        tab[en["team"]["displayName"]] = (v["gamesPlayed"], v.get("pointsFor") or 0, v.get("pointsAgainst") or 0)
            j = sum(t[0] for t in tab.values())
            _PERFIL[lg] = (agora, tab, sum(t[1] for t in tab.values()) / j if j else None)
        except Exception:
            _PERFIL[lg] = (agora - 6 * 3600 + 600, {}, None)  # falhou: tenta de novo em 10 min
    _, tab, media = _PERFIL[lg]
    if not tab or not media:
        return None
    def achar(nome):
        k = casar(nome, list(tab), 0.6)
        return (k, tab[k]) if k and tab[k][0] >= 5 else (None, None)
    (nc, tc), (nf, tf) = achar(casa), achar(fora)
    if not tc or not tf:
        return None
    mc, mf = futebol_perfil.mando(lg, casa, "casa"), futebol_perfil.mando(lg, fora, "fora")
    ml = futebol_perfil.media_liga(lg)
    def atq(t):  # 1,0 = média da liga; metade pelo desempenho no mando do jogo (casa/fora)
        base = t[1] / t[0] / media
        m, ref = (mc, ml and ml["casa"]) if t is tc else (mf, ml and ml["fora"])
        return 0.5 * base + 0.5 * (m["pro"] / ref) if m and ref else base
    def dfr(t):  # quanto maior, pior a defesa
        base = t[2] / t[0] / media
        m, ref = (mc, ml and ml["fora"]) if t is tc else (mf, ml and ml["casa"])
        return 0.5 * base + 0.5 * (m["contra"] / ref) if m and ref else base
    lim_a, lim_d = 1.25, 1.2
    forte_c, forte_f = atq(tc) >= lim_a, atq(tf) >= lim_a
    fraca_c, fraca_f = dfr(tc) >= lim_d, dfr(tf) >= lim_d
    cen = ("dois ataques fortes" if forte_c and forte_f else
           "ataque forte x defesa fraca" if (forte_c and fraca_f) or (forte_f and fraca_c) else None)
    txt = [futebol_perfil.mando_txt(lg, casa, "casa") or f"{nc}: {tc[1] / tc[0]:.2f} gols feitos e {tc[2] / tc[0]:.2f} sofridos por jogo",
           futebol_perfil.mando_txt(lg, fora, "fora") or f"{nf}: {tf[1] / tf[0]:.2f} gols feitos e {tf[2] / tf[0]:.2f} sofridos por jogo"]
    tot = {nc: 0.5 * (tc[1] + tc[2]) / tc[0] + (0.5 * (mc["pro"] + mc["contra"]) if mc else 0.5 * (tc[1] + tc[2]) / tc[0]),
           nf: 0.5 * (tf[1] + tf[2]) / tf[0] + (0.5 * (mf["pro"] + mf["contra"]) if mf else 0.5 * (tf[1] + tf[2]) / tf[0])}
    liga_over = 2 * media >= 2.85
    times_over = [n for n, v in tot.items() if v >= 3.0]
    over_txt = ((f"campeonato over ({2 * media:.2f} gols/jogo)" if liga_over else "")
                + (("; " if liga_over and times_over else "") + "times over: " + ", ".join(f"{n} ({tot[n]:.2f} gols/jogo nos seus jogos)" for n in times_over) if times_over else ""))
    # gols esperados do confronto (ataque de um x defesa do outro, nos dois lados); 1,0 = média da liga
    return {"cenario": cen, "txt": txt, "over": bool(liga_over or times_over), "over_txt": over_txt, "confronto": round((atq(tc) * dfr(tf) + atq(tf) * dfr(tc)) / 2, 3),
            "gols_liga": 2 * media}


def _melhor_over(K, P, gc, gf, cfg, ev_min, ev_max=None):
    """Melhor linha de Over de gols (maior EV) acima do placar atual, com Pinnacle e Kambi de acordo."""
    melhor = None
    for linha, k in K["gols"].items():
        pl = P["gols"].get(linha)
        if linha <= gc + gf or linha > gc + gf + cfg.get("aovivo_over_max_gols", 1.5) or not pl or "Over" not in k or "over" not in pl or "under" not in pl or len(k) != 2:
            continue
        justa = coletor._shin({"Over": pl["over"], "Under": pl["under"]})
        if abs(coletor._shin(k)["Over"] - justa["Over"]) > cfg.get("aovivo_divergencia_max", 0.10):
            continue
        odd = k["Over"]
        evp = justa["Over"] * odd - 1
        if (ev_min <= evp <= (ev_max or cfg.get("ev_maximo", 0.15)) and cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)
                and (not melhor or evp > melhor[2])):
            melhor = (linha, odd, evp, justa["Over"])
    return melhor


def jogo_aberto_ok(m, atras):
    """Quem está perdendo pressiona e quem ganha ainda chega: jogo aberto (sem expulsão)."""
    if not m or m["verm_c"] or m["verm_f"]:
        return False
    a, b = ("c", "f") if atras == "casa" else ("f", "c")
    ca_, cb_ = m.get(f"chutes_{a}"), m.get(f"chutes_{b}")
    if ca_ is None or cb_ is None:
        return False
    if m.get(f"posse_{a}") is not None and m[f"posse_{a}"] < 48:
        return False  # quem perde não tem a bola: pressão é só de chute de longe
    return ca_ >= 3 and cb_ >= 1 and (ca_ + cb_ >= 5 or (m.get(f"gol_{a}") or 0) >= 1)


def ganha_ataca(m, atras):
    """Só quem está ganhando ataca (3+ chutes a 0-1 em ~10 min), sem expulsão. Também é pressão para o Over de gols: em 320 jogos os gols dele
    ficaram 11% (±8) acima do esperado e saiu mais um gol em 69% x 66% (backtest/quem_ganha_propoe.py). A Pinnacle segue confirmando o valor."""
    if not m or not atras or m["verm_c"] or m["verm_f"]:
        return False
    a, b = ("f", "c") if atras == "casa" else ("c", "f")
    return escanteio_time.ataque(m.get(f"chutes_{a}"), m.get(f"chutes_{b}")) == 1


def placar_decidido(gc, gf, reage, over=False):
    """3+ gols de diferença = decidido. Com 2: Under e escanteios só seguem se quem perde precisa do resultado ou é favorito; o Over de gols
    segue com qualquer time (pedido do usuário, 26/12/2026): aos 70' sai mais um em 57% dos jogos com 2 de diferença e em 54% com 1
    (backtest/trocacao_perdendo.py). Pressão do momento e preço da Pinnacle continuam obrigatórios."""
    d = abs(gc - gf)
    return d >= 3 or (d == 2 and not reage and not over)


def fora_do_metodo(cfg, evento_id, gc, gf, lado_fav, equilibrado=False):
    """As odds de gols e escanteios deste jogo não têm como virar alerta agora? (pedido do usuário, 27/12/2026: consultar só dentro do método)
    Só 3+ gols de diferença ou expulsão, que as regras já recusam. NÃO corta (pedido dele): adversário do favorito com um a menos e o favorito ou
    superfavorito empatando ou perdendo por até 2. As regras que usam a odd da lista geral (favorito vence ou empata) seguem sempre."""
    if not cfg.get("economia_ligada", False):
        return False
    if abs(gc - gf) >= 3:
        return True
    st = (HIST.get(evento_id) or [(0, {})])[-1][1]
    verm = {"casa": st.get("verm_c") or 0, "fora": st.get("verm_f") or 0}
    if not any(verm.values()):
        return False
    if not lado_fav or equilibrado:
        return True
    ganhando = "casa" if gc > gf else "fora" if gf > gc else None
    return not (verm["fora" if lado_fav == "casa" else "casa"] > verm[lado_fav] and ganhando != lado_fav)


def trocacao_ok(m):
    """Os dois times estão atacando agora (últimos ~10 min) e ninguém foi expulso."""
    if not m or m["verm_c"] or m["verm_f"]:
        return False
    cc, cf = m.get("chutes_c"), m.get("chutes_f")
    if cc is None or cf is None:
        return False  # sem chutes da ESPN não dá para afirmar que é trocação
    gol = (m.get("gol_c") or 0) + (m.get("gol_f") or 0)
    return cc >= 2 and cf >= 2 and (cc + cf >= 5 or gol >= 2)


def trocacao_leve(m):
    """A trocação que alerta (pedido do usuário, 26/12/2026): 1+ chute de cada time e 3+ somados nos últimos ~10 min, sem expulsão. Vale com o
    perfil ofensivo dos times (perfil_times) ou com o contexto do jogo (_trocacao). Em 601 jogos empatados (backtest/trocacao_empate.py): com o perfil, 51 jogos e gols 31% (±13)
    acima do previsto; sem ele, a trocação não traz gol a mais (-2% ±6)."""
    if not m or m["verm_c"] or m["verm_f"]:
        return False
    cc, cf = m.get("chutes_c"), m.get("chutes_f")
    return cc is not None and cf is not None and cc >= 1 and cf >= 1 and cc + cf >= 3


def _motivo_trocacao(liga, casa, fora, precisa, lado_fav):
    """(cenário dos times ofensivos ou None, texto do motivo; vazio = a trocação não vale)."""
    perf = perfil_times(liga, casa, fora)
    cen = perf["cenario"] if perf else None
    return cen, cen or " e ".join([f"{t} precisa do resultado" for l, t in (("casa", casa), ("fora", fora)) if precisa[l]]
                                  + ([f"{casa if lado_fav == 'casa' else fora} é o favorito e não está vencendo"] if lado_fav else []))


def _trocacao(cfg, e, liga, casa, fora, gc, gf, minuto, K, P, mom, precisa, avisados, lado_fav=None):
    """Critério 1 dos gols: empate e trocacao_leve, com valor na Pinnacle e um destes motivos: times ofensivos na temporada (valor de 2%+) ou o
    contexto (pedido do usuário, 26/12/2026: não ficar preso aos números da temporada): alguém precisa do resultado ou o favorito empata. Só pelo
    contexto os gols saíram na média do previsto, então vale o valor mínimo dos alertas comuns (3%). A regra anterior (trocacao_ok e alguém precisando
    do resultado) segue em modo sombra: só anota, para comparar as duas."""
    if not cfg.get("aovivo_trocacao", True) or gc != gf or not cfg.get("trocacao_minuto_min", 15) <= minuto <= cfg.get("trocacao_minuto_max", 70):
        return []
    chave, antiga = f"{e['event']['id']}|trocacao|{gc}-{gf}", trocacao_ok(mom) and (precisa["casa"] or precisa["fora"])
    if not trocacao_leve(mom) or (chave in avisados and not antiga):
        return []
    cen, motivo = _motivo_trocacao(liga, casa, fora, precisa, lado_fav)
    melhor = _melhor_over(K, P, gc, gf, cfg, cfg.get("trocacao_ev_minimo", 0.02) if cen else cfg.get("aovivo_ev_minimo", 0.03)) if motivo else None
    if not melhor:
        return []
    linha, odd, evp, pj = melhor
    reg = _linha(cfg, e, liga, "Trocação", "totals", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom)
    reg["trocacao_via"] = "times ofensivos" if cen else "contexto"
    if antiga and cen:
        quase(avisados, chave + "|antiga", reg, "trocação: regra antiga (modo sombra)")
    if chave in avisados:
        return []
    avisados += [chave, f"{e['event']['id']}|gols|Over|{gc}-{gf}"]  # não repete como alerta comum de gols
    return [(reg, _msg(cfg, "⚔️ Trocação", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols", odd, pj, evp,
                       f"{motivo}; os dois atacando ({mom['chutes_c'] + mom['chutes_f']:g} chutes em {mom['minutos']} min)"))]


def intensidade_forte(cfg, m):
    """Jogo muito forte: 6+ chutes ou 3+ no gol nos últimos 10 min, somando os dois times, sem expulsão. É a linha mais forte do mapa de intensidade
    (backtest/mapa_intensidade.py), exigida a pedido do usuário (26/12/2026) no Over 1.5 e no over limite sem a Pinnacle. No over limite
    (70 a 80') acerta mais: 56% x 50% (±4) em 521 jogos (backtest/limite_intensidade.py). No Over 1.5 não aumenta o acerto: com 1 gol,
    70% x 71% do mesmo minuto, e nenhum de 109 cortes se confirmou na outra metade dos jogos (backtest/over15_intensidade.py)."""
    return bool(m and not (m["verm_c"] or m["verm_f"]) and ((_soma(m, "chutes") or 0) >= cfg.get("intensidade_chutes", 6) or (_soma(m, "gol") or 0) >= cfg.get("intensidade_no_gol", 3)))


def favorito_atras_ok(cfg, m, atras, lado_fav, equilibrado, gc, gf):
    """Favorito ou super favorito perdendo por 1 ou 2: o Over de gols não espera a pressão (pedido do usuário, 26/12/2026). Nesses jogos os chutes de
    quem perde não separam quem tem mais gol (backtest/fome_e_diferenca.py), e jogo por jogo, sem olhar a pressão, saiu mais um gol em 573 de 716
    entradas: 80%, contra 78% previstos (backtest/favorito_sem_pressao.py). Sem expulsão; o valor na Pinnacle continua obrigatório."""
    return bool(cfg.get("favorito_atras_sem_pressao", True) and m and not (m["verm_c"] or m["verm_f"]) and atras and lado_fav == atras
                and not equilibrado and abs(gc - gf) <= 2)


def _criterio(al, fav_sem_vencer):
    """Anota o critério do contexto nos Overs de gols (pedido do usuário, 26/12/2026): 1 = trocação; 2 = favorito ou super favorito sem vencer.
    prioridade.ordenar usa isso para decidir quem fica primeiro com o dinheiro do teto; não cria nem corta alerta."""
    for l, _ in al:
        if l["mercado"] in ("totals", "gols_1t") and "Over" in l["selecao"]:
            c = 1 if l["tipo"] == "Trocação" else 2 if fav_sem_vencer else None
            if c:
                l["criterio"] = c


# ---------------------------------------------------------------- planilha ao vivo
def _pressao(mom):
    return {"chutes": _soma(mom, "chutes"), "gol": _soma(mom, "gol"), "cantos": _soma(mom, "cantos")} if mom else None


def _linha(cfg, e, liga, tipo, mercado, selecao, odd, justa_p, evp, minuto, gc, gf, mom):
    ev = e["event"]
    frac = min(evp / (odd - 1) * cfg["fracao_kelly"], cfg.get("aovivo_aposta_maxima_pct", 0.02))
    reg = {"detectada": datetime.now(timezone.utc).isoformat(), "inicio": ev["start"], "esporte": "Futebol", "liga": liga,
            "sport_key": SPORT.get(liga, ""), "evento_id": f"k{ev['id']}", "jogo": f"{ev['homeName']} x {ev['awayName']}",
            "casa_time": ev["homeName"], "fora_time": ev["awayName"], "tipo": tipo, "mercado": mercado, "selecao": selecao,
            "casa": coletor.casa_gols() if mercado in ("totals", "gols_1t") else coletor.casa_ao_vivo(), "odd": round(odd, 3), "odd_justa": round(1 / justa_p, 3), "ev": round(evp, 4),
            "stake": round(cfg["banca"] * frac, 2), "stake_pct": round(frac, 4), "minuto": minuto,
            "placar_alerta": f"{gc} x {gf}", "idade_justa": e.get("_idade"), "momento": _txt_momento(mom, ev["homeName"], ev["awayName"]),
            "pressao": _pressao(mom),
            "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0}
    return posse.anotar(cfg, reg, HIST.get(ev["id"]))  # teste silencioso: só guarda os números


def salvar_av(plan):
    try:
        bot.unificar_inicio(plan, ref=bot.ler_planilha())  # mesmo horário do jogo que a planilha pré-jogo
    except Exception as e:
        print(f"unificar início: {e}", flush=True)
    plan[:] = bot.sem_duplicatas(plan, lambda p: (p.get("evento_id"), p["mercado"], p["selecao"], p.get("detectada")))
    bot.marcar_extras(plan)
    PLAN_AV.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    num = lambda x: f"{x:.2f}".replace(".", ",") if isinstance(x, (int, float)) else x
    dt = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(bot.TZ_BR).strftime("%d/%m/%Y %H:%M")
    cab = ["Alerta", "Liga", "Jogo", "Tipo", "Minuto", "Placar no alerta", "Aposta", "Casa", "Odd", "Odd justa", "EV %",
           "Stake R$", "Momento", "Placar final", "Resultado", "Lucro R$", "Lucro (unid.)", "Linha"]
    linhas = [";".join(cab)]
    for p in plan:
        sel = "Empate" if p["selecao"] == "Draw" else p["selecao"]
        linhas.append(";".join(str(x).replace(";", ",") for x in [
            dt(p["detectada"]), p["liga"], p["jogo"], p["tipo"], p["minuto"], p["placar_alerta"], sel, p["casa"],
            num(p["odd"]), num(p["odd_justa"]), num(p["ev"] * 100), num(p["stake"]), p["momento"], p["placar"],
            p["resultado"], num(p["lucro"]), num(p["lucro_unidade"]), "extra" if p.get("extra") else "principal"]))
    PLAN_AV_CSV.write_text("\ufeff" + "\n".join(linhas), encoding="utf-8")


PERTO_DO_FIM = {"soccer": 105, "basketball_nba": 115, "basketball_euroleague": 95}   # minutos depois do início em que a conferência rápida começa a olhar
_NUMEROS = {}   # aposta de escanteios ou chutes -> (relógio, resultado) da 1ª leitura depois do fim


def _numeros_firmes(p, r):
    """Escanteios e chutes ainda podem ser corrigidos logo depois do apito: na conferência rápida só valem com duas leituras iguais, 2 min ou mais entre elas."""
    if p["mercado"].split("_")[0] not in ("escanteios", "chutes", "finalizacoes"):
        return True
    k = (p.get("evento_id"), p["mercado"], p["selecao"], p.get("detectada"))
    t, antes = _NUMEROS.get(k, (0, None))
    if antes != r:
        _NUMEROS[k] = (time.monotonic(), r)
        return False
    return time.monotonic() - t >= 120


def liquidar_av(arq=None, rapido=False):
    """Confere o resultado das entradas ao vivo de jogos já terminados. rapido (pedido do usuário, 29/12/2026: "torne mais rápido o alerta de green ou red"):
    de minuto em minuto, só a planilha dos alertas, a partir de PERTO_DO_FIM; o resultado continua valendo só com o jogo encerrado na fonte."""
    import analista
    from datetime import timedelta
    arq = arq or PLAN_AV
    plan = _ler(arq, [])
    agora, feitas = datetime.now(timezone.utc), 0
    for p in plan:
        if p["resultado"] != "pendente":
            continue
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        sk = p.get("sport_key", "")
        if agora < ini + timedelta(minutes=PERTO_DO_FIM.get(sk.split("_")[0] if sk.startswith("soccer") else sk, 120) if rapido else 120):
            continue
        try:
            r = analista.resultado_espn(p)
        except Exception:
            r = None
        if r and arq in (PLAN_AV, PLAN_SO) and agora < ini + timedelta(hours=4) and not _numeros_firmes(p, r):
            continue
        if r:
            p["placar"], p["resultado"] = r
            p["lucro_unidade"] = bot.lucro_un(p["odd"], r[1])
            p["lucro"] = round(p["stake"] * p["lucro_unidade"], 2)
            feitas += 1
        elif agora > ini + timedelta(days=2) and not espn.falhando():
            p["resultado"] = "sem placar"
            feitas += 1
    if feitas:
        if arq == PLAN_AV:
            salvar_av(plan)
        else:
            arq.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return feitas


def _msg(cfg, tipo, liga, casa, gc, gf, fora, minuto, aposta, odd, pj, evp, motivo):
    """Alerta enxuto: o quê, onde, quanto e por quê (detalhes completos ficam na planilha do site)."""
    minima = 1 / pj * (1 + cfg.get("aovivo_ev_minimo", 0.03))
    return [("", False), (f"🔴 {tipo} · {bot.com_bandeira(liga, SPORT.get(liga))}", True),
            (f"{casa} {gc}x{gf} {fora} · " + ("intervalo" if minuto == "Int" else f"{minuto}'"), False),
            (f"➡️ {aposta} @ {odd:.2f} · mín {minima:.2f}", True),
            (f"EV {evp * 100:.1f}% · {_stake(cfg, evp, odd)}", False),
            (f"📌 {motivo}", False)]


def _motivo_mom(m, lado):
    if not m:
        return ""
    ch, gl, ca = _soma(m, "chutes"), _soma(m, "gol"), _soma(m, "cantos")
    x = ", ".join(v for v in (f"{ch:g} chutes" if ch is not None else "", f"{gl:g} no gol" if gl is not None else "",
                              f"{ca:g} escanteios" if ca is not None else "") if v)
    de = _soma(m, "defesas")
    x += f", {de:g} defesas" if de else ""
    po = f" · posse {m['posse_c']:.0f}-{m['posse_f']:.0f}%" if m.get("posse_c") is not None and m.get("posse_f") is not None else ""
    return ("pressão" if lado == "Over" else "jogo morno") + f" nos últimos {m['minutos']} min: {x}{po}"


def _stake(cfg, evp, odd):
    frac = min(evp / (odd - 1) * cfg["fracao_kelly"], cfg.get("aovivo_aposta_maxima_pct", 0.02))
    return f"{frac * 100:.1f}% da banca = R$ {cfg['banca'] * frac:.0f}"


def _minuto_totais(cfg, minuto):
    return cfg.get("aovivo_totais", True) and cfg.get("aovivo_totais_minuto_min", 10) <= minuto <= cfg.get("aovivo_totais_minuto_max", 80)


def _adiantar_futebol(cfg, d):
    ids = []
    for e in d.get("events", []):
        caminho = "/".join(p.get("termKey", "") for p in e.get("event", {}).get("path", []))
        minuto = ((e.get("liveData") or {}).get("matchClock") or {}).get("minute")
        if minuto is not None and _minuto_totais(cfg, minuto) and any(caminho == c or caminho.endswith("/" + c.split("/", 1)[1]) for c in CAMINHOS):
            ids.append(e["event"]["id"])
    sincronia.adiantar([sincronia.url_jogo(i) for i in ids])


def jogos_da_lista(d):
    """{id: está nos minutos do canto limite?} dos jogos das ligas em andamento (para a sombra da economia)."""
    out = {}
    try:
        for e in d.get("events", []):
            rel = (e.get("liveData") or {}).get("matchClock") or {}
            if rel.get("minute") is not None and _liga_de(e.get("event", {})):
                out[e["event"]["id"]] = canto_limite.na_janela({"id": e["event"]["id"], "per": rel.get("periodId"), "min": rel["minute"], "corre": rel.get("running")})
    except Exception as ex:
        print(f"economia (sombra): {type(ex).__name__} {ex}", flush=True)
    return out


def _liga_de(ev):
    """Nome da liga acompanhada a que o jogo da Unibet pertence, ou None."""
    caminho = "/".join(p.get("termKey", "") for p in ev.get("path", []))
    return next((n for c, n in CAMINHOS.items() if caminho == c or caminho.endswith("/" + c.split("/", 1)[1])), None)


VOLTA = [0]  # onde começam, em avisados, as chaves marcadas nesta volta


def devolver_vez(avisados, barradas_, enviadas):
    """O alerta de futebol barrado no último passo (teto, aposta contrária, Over 1.5 já dado, odd alta) não gasta a vez do jogo: suas chaves
    saem de avisados e outro alerta ainda pode sair no mesmo placar ou tempo. Não mexe se um do mesmo jogo e assunto saiu nesta volta."""
    ja = {(p["evento_id"], prioridade.assunto(p)) for p in enviadas}
    livres = {(p["evento_id"], prioridade.assunto(p)) for p in barradas_ if p.get("esporte") == "Futebol" and p.get("tipo") != "Canto limite"} - ja
    if livres:
        dono = lambda k: ("k" + k.split("|", 1)[0], "canto" if "|escanteios" in k else "gol")
        avisados[VOLTA[0]:] = [k for k in avisados[VOLTA[0]:] if k.startswith("q|") or dono(k) not in livres]


def checar(cfg, fav, avisados):
    VOLTA[0] = len(avisados)
    _K_VOLTA.clear()
    if agenda.pular_futebol(cfg):  # nenhum jogo das ligas perto de começar: a lista é lida só de tempos em tempos
        return []
    CFG_SOMBRA.update(cfg)
    economia.antes_fut(cfg)
    d = coletor._json(KAMBI_LIVE)
    _ULT_FUT[:] = d.get("events", [])
    _virar_vizinhos(d)
    economia.depois_fut(jogos_da_lista(d))
    gatilho.lista(cfg, d.get("events", []))
    agenda.anotar("futebol", any(_liga_de(e.get("event", {})) for e in d.get("events", [])))
    fotos_cantos.comecar()
    pin = None
    alertas = []
    reais, sombra = (avisados, alertas), (barradas.AVISADOS, [])
    ev_min = cfg.get("aovivo_ev_minimo", 0.03)
    acompanhado = False
    for e, reto in ((x, r) for x in d.get("events", []) for r in (True, False)):
        if reto:
            acompanhado = False
        ev, live = e.get("event", {}), e.get("liveData", {})
        liga = _liga_de(ev)
        if not liga:
            continue
        casa, fora = ev.get("homeName"), ev.get("awayName")
        placar = live.get("score") or {}
        minuto = (live.get("matchClock") or {}).get("minute")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        if minuto is None:
            continue
        if reto:
            coletor.RITMO["jogos"] += 1
            turno.futebol(ev["id"], minuto, (live.get("matchClock") or {}).get("running"))
            registrar_momento(e, liga, minuto)
            try:
                fotos_cantos.ver(e, liga, minuto, gc, gf, HIST[ev["id"]][-1][1])
            except Exception as ex:
                print(f"foto dos cantos: {ex}", flush=True)
        mom = momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
        if reto:
            try:
                _limite_pressao(cfg, e, liga, casa, fora, gc, gf, minuto, mom, avisados, fav)
            except Exception as ex:
                print(f"over limite (teste): {type(ex).__name__} {ex}", flush=True)
            try:
                reais[1].extend(_escanteio_time(cfg, e, liga, casa, fora, gc, gf, minuto, mom, reais[0], fav))
            except Exception as ex:
                print(f"escanteios do time: {type(ex).__name__} {ex}", flush=True)
        if coletor._novas():  # sem Pinnacle ao vivo: gols pela nossa conta (_sem_pinnacle, _under_proprio e _limite_1t). A odd só é lida em jogo que pode alertar
            corre = (live.get("matchClock") or {}).get("running") is not False
            if reto and corre and abs(gc - gf) <= 2 and _minuto_totais(cfg, minuto) and any(momento_ok(mom, "gols", l) for l in (("Over", "Under") if cfg.get("futebol_under_vivo", True) else ("Over",))):
                try:
                    kambi_totais_ao_vivo(ev["id"])
                except Exception as ex:
                    print(f"odds ao vivo: {type(ex).__name__} {ex}", flush=True)
                    coletor.RITMO["falha"] = True
            continue
        if reto:  # jogo acompanhado de perto (chave paga): total de gols com preço atual
            relogio = live.get("matchClock") or {}
            P = acompanhar.futebol(cfg, SPORT.get(liga, ""), ev, gc, gf, minuto >= 45 and relogio.get("running") is False,
                                   lambda: _vale_consulta(cfg, e, liga, casa, fora, gc, gf, minuto, mom, fav)) if 8 <= minuto <= 80 and abs(gc - gf) < 3 else None
            acompanhado = P is not None
            perto_gols = P["gols"] if P else {}
            if not P:
                continue
            gatilho.pinnacle(ev["id"], "perto", P["gols"])
        else:
            if pin is None:
                try:
                    pin = pinnacle_ao_vivo()
                    if pin and sincronia.recente(cfg, "Futebol"):
                        _adiantar_futebol(cfg, d)  # preço recém-renovado: lê os jogos da Unibet agora, todos juntos
                except Exception as ex:
                    print(f"pinnacle ao vivo: {ex}", flush=True)
                    coletor.RITMO["falha"] = True
                    pin = {}
            cat = lambda n: tuple(t for t in ("(W)", "U19", "U20", "U21", "U23", "II", "Reserves", "Women") if t in n.split() or t in n)
            cands = [k for k in pin if casar(casa, [k[0]], 0.6) and casar(fora, [k[1]], 0.6) and cat(k[0]) == cat(casa) and cat(k[1]) == cat(fora)]
            # trava: a Pinnacle tem que estar no MESMO placar (senão é outro jogo parecido ou preço atrasado)
            cands = [k for k in cands if (pin[k].get("placar") or (None, None)) == (gc, gf)]
            if len(cands) != 1:
                continue
            pk = cands[0]
            P = pin[pk]
            gatilho.pinnacle(ev["id"], "copia", P["gols"], P["escanteios"])
            try:
                fotos_cantos.pinnacle(ev["id"], P)
            except Exception as ex:
                print(f"foto dos cantos: {ex}", flush=True)
            if acompanhado:
                P = dict(P, gols=acompanhar.sem_repetir(P["gols"], perto_gols))  # essas linhas já foram vistas com o preço atual
        # trava: a Pinnacle entrega cópias de até 15 min; com preço velho o Over parece ter valor sem ter
        # (segue as mesmas regras, mas a aposta só é anotada em silêncio, em barradas.py)
        # a idade que vale é a diferença entre os dois preços comparados: Pinnacle x as leituras deste jogo na Unibet (lista = 1x2; jogo = gols e cantos)
        idade_p = P.get("idade")
        if not reto:
            if idade_p is not None and idade_p <= cfg.get("aovivo_idade_max_seg", 60) and _minuto_totais(cfg, minuto):
                try:
                    kambi_totais_ao_vivo(ev["id"])  # fica guardada para esta volta (_K_VOLTA)
                except Exception:
                    pass  # a leitura normal, abaixo, trata a falha
            idade_p = sincronia.diferenca("Futebol", KAMBI_LIVE, *([sincronia.url_jogo(ev["id"])] if ev["id"] in _K_VOLTA else []))
        avisados, alertas = reais if coletor.preco_fresco(cfg, idade_p, "futebol, de perto" if reto else "futebol") else sombra
        e["_idade"] = None if idade_p is None else round(idade_p)
        sk = SPORT.get(liga, "")
        nec_c, nec_f = contexto.necessidade(sk, casa), contexto.necessidade(sk, fora)
        precisa = {"casa": bool(nec_c and nec_c["precisa"]), "fora": bool(nec_f and nec_f["precisa"])}
        # time que precisa do resultado e não está vencendo depois dos 60': vai para cima (Under perde sentido)
        pressao_tabela = minuto >= 60 and ((precisa["casa"] and gc <= gf) or (precisa["fora"] and gf <= gc))
        # favorito do pré-jogo (odds da Pinnacle guardadas antes do jogo)
        ch_fav = next((k for k, v in fav.items() if casar(casa, [v["casa"]], 0.6) and casar(fora, [v["fora"]], 0.6)), None)
        lado_fav_pre, equilibrado = None, False
        if ch_fav:
            fv = fav[ch_fav]
            lado_fav_pre, _, equilibrado = lado_favorito(cfg, fv, gc, gf, sk, casa, fora)
        atras = "casa" if gc < gf else "fora" if gf < gc else None
        fav_sem_vencer = bool(lado_fav_pre and not equilibrado and atras in (None, lado_fav_pre))
        lg_espn = __import__("analista").ESPN.get(sk)
        bom_reacao, txt_reacao = futebol_perfil.reacao(lg_espn, casa if atras == "casa" else fora, atras) if atras else (False, "")
        # quem perde precisa do resultado, é favorito ou costuma buscar o resultado quando sai atrás
        # reação sozinha só vale perdendo por 1 (com 2 gols exige necessidade ou favoritismo)
        reage = bool(atras and (precisa[atras] or lado_fav_pre == atras or (bom_reacao and abs(gc - gf) == 1)))
        # motivação: 3+ gols de diferença = jogo decidido (perdedor desanima, vencedor administra);
        # com 2 gols, o Over segue com qualquer time; o resto, só se quem perde precisa do resultado ou é favorito/super favorito
        decidido, over_decidido = placar_decidido(gc, gf, reage), placar_decidido(gc, gf, reage, True)  # não alerta; só registra quase entrada

        # ---- INTERVALO: relógio parado no fim do 1º tempo -> lê o 1º tempo inteiro (rendimento, expulsões),
        #      tabela, mando e favorito; alerta se houver EV+ (ou odd desajustada) contra a Pinnacle
        clock = live.get("matchClock") or {}
        pid = str(clock.get("periodId", "")).upper()
        if pid in ("HALF_TIME", "HALFTIME", "PAUSE") or (pid == "FIRST_HALF" and minuto >= 45 and clock.get("running") is False):
            if cfg.get("aovivo_intervalo", True) and not over_decidido:  # com 2 gols, lá dentro só sai Over
                do_intervalo = _intervalo(cfg, e, liga, casa, fora, gc, gf, P, precisa, reage, lado_fav_pre, nec_c, nec_f, avisados, txt_reacao, (fav.get(ch_fav) or {}).get("over25"), equilibrado)
                _criterio(do_intervalo, fav_sem_vencer)
                alertas += do_intervalo
            continue

        # ---- gols e escanteios ao vivo (qualquer jogo das 20 ligas)
        if cfg.get("aovivo_totais", True) and cfg.get("aovivo_totais_minuto_min", 10) <= minuto <= cfg.get("aovivo_totais_minuto_max", 80):
            try:
                K = None if ev["id"] not in _K_VOLTA and fora_do_metodo(cfg, ev["id"], gc, gf, lado_fav_pre, equilibrado) else kambi_totais_ao_vivo(ev["id"])
                time.sleep(0.1 if K else 0)
            except Exception:
                coletor.RITMO["falha"] = True
                K = None
            K = K or {"gols": {}, "escanteios": {}, "gols_1t": {}}
            o25, n15 = (fav.get(ch_fav) or {}).get("over25"), len(alertas)
            odd_propria.futebol(cfg, ev, liga, minuto, gc, gf, K, P, o25, chance_mais)  # sombra: só anota
            K15 = _sem_over15(cfg, e, liga, gc, gf, minuto, K, P, mom, avisados, o25)  # só para os Overs: o Under 1.5 segue em K
            if not over_decidido:
                alertas += _over_1t(cfg, e, liga, casa, fora, gc, gf, minuto, pid, K, P, mom, avisados)
            try:
                alertas += _mais3(cfg, e, liga, casa, fora, gc, gf, minuto, K, P, mom, (fav.get(ch_fav) or {}).get("over25"), avisados)
            except Exception as ex:
                print(f"mais 3 gols: {type(ex).__name__} {ex}", flush=True)
            # ---- JOGO DE TROCAÇÃO: empate + perfil ofensivo + os dois atacando agora -> over de gols com valor (critério 1 dos gols)
            alertas += _trocacao(cfg, e, liga, casa, fora, gc, gf, minuto, K15, P, mom, precisa, avisados, lado_fav_pre)

            # ---- JOGO ABERTO: 1 ou 2 gols de diferença, quem perde PRECISA da vitória e pressiona, quem ganha ainda chega,
            #      em campeonato/times de muitos gols -> tende a sair mais gol
            k_ab = f"{ev['id']}|aberto|{gc}-{gf}"
            if (cfg.get("aovivo_jogo_aberto", True) and atras and abs(gc - gf) <= 2 and k_ab not in avisados
                    and cfg.get("aberto_minuto_min", 20) <= minuto <= cfg.get("aberto_minuto_max", 75)
                    and reage and jogo_aberto_ok(mom, atras)):
                perf = perfil_times(liga, casa, fora)
                if perf and perf["over"]:
                    melhor = _melhor_over(K15, P, gc, gf, cfg, cfg.get("aberto_ev_minimo", 0.02))
                    if melhor:
                        linha, odd, evp, pj = melhor
                        avisados.append(k_ab)
                        avisados.append(f"{ev.get('id')}|gols|Over|{gc}-{gf}")
                        quem = casa if atras == "casa" else fora
                        alertas.append((_linha(cfg, e, liga, "Jogo aberto", "totals", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom),
                                        _msg(cfg, "🔓 Jogo aberto", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols", odd, pj, evp,
                                             f"{quem} " + ("precisa vencer" if precisa[atras] else "perde um jogo equilibrado" if lado_fav_pre == atras and equilibrado else "era o favorito" if lado_fav_pre == atras else "costuma reagir") + " e pressiona; "
                                             + (txt_reacao + "; " if txt_reacao else "") + perf["over_txt"].split(";")[0])))

            # ---- GOL TARDIO: 60-80', placar aberto a 1 gol (ou empate), os dois times com gol depois dos 70' em muitos jogos
            #      (no mando de hoje) e jogo vivo agora -> Over (mais um gol)
            k_td = f"{ev['id']}|tardio|{gc}-{gf}"
            if (cfg.get("aovivo_gol_tardio", True) and abs(gc - gf) <= 1 and k_td not in avisados
                    and cfg.get("tardio_minuto_min", 60) <= minuto <= cfg.get("tardio_minuto_max", 80) and momento_ok(mom, "gols", "Over")):
                lg = __import__("analista").ESPN.get(SPORT.get(liga, ""))
                mc_ = futebol_perfil.mando(lg, casa, "casa") if lg else None
                mf_ = futebol_perfil.mando(lg, fora, "fora") if lg else None
                ml_ = futebol_perfil.media_liga(lg) if lg else None
                if mc_ and mf_ and ml_:
                    taxa = (mc_["jogos_gol_70"] + mf_["jogos_gol_70"]) / 2
                    if taxa >= max(cfg.get("tardio_taxa_min", 0.70), ml_["jogos_gol_70"] + 0.08) and min(mc_["jogos_gol_70"], mf_["jogos_gol_70"]) >= 0.6:
                        melhor = _melhor_over(K15, P, gc, gf, cfg, cfg.get("tardio_ev_minimo", 0.02))
                        if melhor and melhor[0] == gc + gf + 0.5:  # só "mais um gol"
                            linha, odd, evp, pj = melhor
                            avisados += [k_td, f"{ev.get('id')}|gols|Over|{gc}-{gf}"]
                            alertas.append((_linha(cfg, e, liga, "Gol tardio", "totals", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom),
                                            _msg(cfg, "⏱️ Gol tardio", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols", odd, pj, evp,
                                                 f"gol depois dos 70' em {mc_['jogos_gol_70']:.0%} (casa) e {mf_['jogos_gol_70']:.0%} (fora) dos jogos; liga {ml_['jogos_gol_70']:.0%}")))

            fav_livre = favorito_atras_ok(cfg, mom, atras, lado_fav_pre, equilibrado, gc, gf) and not momento_ok(mom, "gols", "Over") and not ganha_ataca(mom, atras)
            melhores = {}  # (campo, lado) -> melhor linha por EV: um alerta por mercado e placar, não um por linha
            melhores_q = {}  # idem para as quase entradas
            todas = {}  # (campo, lado) -> todas as linhas que passaram (mesmo sentido convive, como no pré-jogo)
            total_cantos = cfg.get("escanteios_total_ao_vivo", True)  # False: nem alerta nem anota (pedido do usuário, 28/12/2026); canto limite não passa por aqui
            for campo, nome_m in (("gols", "GOLS"), ("escanteios", "ESCANTEIOS")) if total_cantos else (("gols", "GOLS"),):
                for linha, k in K[campo].items():
                    # linha realista: gols até 2 acima do placar; escanteios até 6 acima dos atuais
                    atual = gc + gf if campo == "gols" else (sum(P["cantos"]) if P.get("cantos") and None not in P["cantos"] else None)
                    if atual is not None and linha > atual + (cfg.get("aovivo_over_max_gols", 1.5) if campo == "gols" else 5.5):
                        continue
                    pl = P[campo].get(linha)
                    if not pl or len(k) != 2 or "over" not in pl or "under" not in pl:
                        continue
                    justa = coletor._shin({"Over": pl["over"], "Under": pl["under"]})
                    kp = coletor._shin(k)
                    if abs(kp["Over"] - justa["Over"]) > cfg.get("aovivo_divergencia_max", 0.10):
                        continue  # um dos lados atrasado/suspenso
                    for lado, odd in k.items():
                        if lado == "Under" and not cfg.get("futebol_under_vivo", True):
                            continue  # under no futebol só no pré-jogo (pedido do usuário, 01/01/2027): nem alerta nem anota
                        if campo == "gols" and lado == "Over" and linha not in K15["gols"]:
                            continue
                        evp = justa[lado] * odd - 1
                        if not (ev_min <= evp <= cfg.get("ev_maximo", 0.15)):
                            continue
                        if not (cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)):
                            continue
                        motivos = []
                        if not momento_ok(mom, campo, lado) and not (campo == "gols" and lado == "Over" and (fav_livre or ganha_ataca(mom, atras))):
                            motivos.append("momento do jogo")  # chutes/defesas/posse/cruzamentos não confirmam
                        if campo == "gols" and lado == "Under" and cfg.get("under_propria", False):
                            motivos.append("under pela Pinnacle: agora vale a nossa conta")  # só anota, para comparar (_under_proprio)
                        if lado == "Under" and pressao_tabela:
                            motivos.append("tabela (alguém precisa do resultado)")
                        if over_decidido if campo == "gols" and lado == "Over" else decidido:
                            motivos.append("placar decidido")
                        if not motivos and odd_alta.barrada(cfg, {"esporte": "Futebol", "tipo": nome_m.capitalize(), "mercado": "totals" if campo == "gols" else "escanteios",
                                                                  "selecao": f"{lado} {linha:g}", "odd": odd, "pressao": _pressao(mom)}):
                            motivos.append(odd_alta.FILTRO)
                        estado = f"{gc}-{gf}" if campo == "gols" else f"{P['cantos']}"
                        chave_av = f"{ev.get('id')}|{campo}|{lado}|{estado}"
                        oposto = f"{ev.get('id')}|{campo}|{'Under' if lado == 'Over' else 'Over'}|{estado}"
                        if chave_av in avisados or oposto in avisados:
                            continue  # já avisado (ou já avisado o lado contrário, ex.: trocação/jogo aberto = Over)
                        if motivos:
                            if (len(motivos) == 1 and mom and not (mom["verm_c"] or mom["verm_f"])  # sem histórico não conta
                                    and ((campo, lado) not in melhores_q or evp > melhores_q[(campo, lado)][0])):
                                melhores_q[(campo, lado)] = (evp, chave_av, _linha(cfg, e, liga, nome_m.capitalize(), "totals" if campo == "gols" else "escanteios",
                                                                                    f"{lado} {linha:g}", odd, justa[lado], evp, minuto, gc, gf, mom), motivos[0])
                            continue
                        todas.setdefault((campo, lado), []).append((evp, linha, odd, justa[lado]))
                        if (campo, lado) not in melhores or evp > melhores[(campo, lado)][0]:
                            melhores[(campo, lado)] = (evp, linha, lado, odd, justa, chave_av, campo, nome_m)
            for (campo_q, lado_q), (evq, chq, lq, mq) in melhores_q.items():
                if (campo_q, lado_q) not in melhores:  # só se não houve alerta de verdade no mesmo mercado
                    quase(avisados, chq, lq, mq)
            por_campo = {}
            for v in melhores.values():  # Over x Under do mesmo mercado se contradizem: fica o de maior EV
                if v[6] not in por_campo or v[0] > por_campo[v[6]][0]:
                    por_campo[v[6]] = v
            for evp, linha, lado, odd, justa, chave_av, campo, nome_m in por_campo.values():
                        if campo == "escanteios" and cfg.get("escanteios_total_sombra", True):  # regra antiga: só anota (pedido do usuário, 26/12/2026)
                            quase(avisados, chave_av + "|sombra", _linha(cfg, e, liga, nome_m.capitalize(), "escanteios", f"{lado} {linha:g}", odd, justa[lado],
                                                                         evp, minuto, gc, gf, mom), escanteio_time.FILTRO_ANTIGA)
                            continue
                        avisados.append(chave_av)
                        cantos = P.get("cantos")
                        merc = "totals" if campo == "gols" else "escanteios"
                        extras = sorted((x for x in todas.get((campo, lado), []) if x[1] != linha), key=lambda x: x[1])
                        sem_pressao = campo == "gols" and lado == "Over" and fav_livre
                        msg = _msg(cfg, "⚽ Gols" if campo == "gols" else "🚩 Escanteios", liga, casa, gc, gf, fora, minuto,
                                   f"{lado} {linha:g} {'gols' if campo == 'gols' else 'escanteios'}", odd, justa[lado], evp,
                                   (_motivo_mom(mom, lado).replace("pressão", "stats", 1) if sem_pressao else _motivo_mom(mom, lado)) + (f" | escanteios {cantos[0]}-{cantos[1]}" if campo == "escanteios" and cantos and None not in cantos else ""))
                        if sem_pressao:
                            msg.append((f"⭐ {casa if atras == 'casa' else fora} era o favorito e está perdendo: entrada sem esperar a pressão", False))
                        if extras:  # outras linhas no mesmo sentido, também com valor: uma linha só na mensagem
                            msg.insert(4, ("➕ também: " + " · ".join(f"{lado} {x[1]:g} @ {x[2]:.2f} (EV {x[0] * 100:.1f}%)" for x in extras), False))
                        reg = _linha(cfg, e, liga, nome_m.capitalize(), merc, f"{lado} {linha:g}", odd, justa[lado], evp, minuto, gc, gf, mom)
                        if sem_pressao:
                            reg["favorito_sem_pressao"] = True  # para medir à parte
                        alertas.append((reg, msg))
                        for evx, lx, ox, pjx in extras:
                            alertas.append((_linha(cfg, e, liga, nome_m.capitalize(), merc, f"{lado} {lx:g}", ox, pjx, evx, minuto, gc, gf, mom), []))

            _conta_over15(cfg, alertas[n15:], minuto, gc + gf, o25, no_gol_1t(ev["id"]))
            _criterio(alertas[n15:], fav_sem_vencer)

            # ---- CAÇADOR DE LINHAS BAIXAS: Over de cantos numa linha que a Pinnacle não oferece, abaixo da principal dela
            if total_cantos and not decidido and "escanteios" not in por_campo:
                try:
                    baixas = _linha_baixa(cfg, e, liga, casa, fora, gc, gf, minuto, K, P, mom, avisados)
                    if cfg.get("escanteios_total_sombra", True):
                        for reg, _ in baixas:
                            quase(avisados, f"{ev.get('id')}|baixa|{reg['cantos_alerta']}|sombra", reg, escanteio_time.FILTRO_ANTIGA)
                        baixas = []
                    alertas += baixas
                except Exception as ex:
                    print(f"linha baixa: {ex}", flush=True)

        # ---- favorito / super favorito perdendo
        if not (cfg.get("aovivo_minuto_min", 10) <= minuto <= cfg.get("aovivo_minuto_max", 75)):
            continue
        chave = next((k for k, v in fav.items() if casar(casa, [v["casa"]], 0.6) and casar(fora, [v["fora"]], 0.6)), None)
        if not chave:
            continue
        f = fav[chave]
        lado_fav, odd_pre, equilibrado = lado_favorito(cfg, f, gc, gf, sk, casa, fora)
        if not lado_fav:
            continue
        if not (gc < gf if lado_fav == "casa" else gf < gc):
            continue
        motivos_fav = []
        if mom and mom[f"verm_{'c' if lado_fav == 'casa' else 'f'}"]:
            continue  # favorito com expulsão
        if not momento_ok(mom, "favorito", None, lado_fav):
            motivos_fav.append("momento do favorito (posse/pressão/goleiro)")
        nec_fav = nec_c if lado_fav == "casa" else nec_f
        if nec_fav and nec_fav["sem_objetivo"]:
            motivos_fav.append("favorito sem objetivo na tabela")
        if len(motivos_fav) > 1:
            continue
        tipo = "EQUILIBRADO" if equilibrado else "SUPER FAVORITO" if odd_pre <= cfg.get("aovivo_super_max", 1.50) else "FAVORITO"
        time_fav = casa if lado_fav == "casa" else fora
        bo = next((b for b in e.get("betOffers", []) if b.get("criterion", {}).get("label") in ("Full Time", "Match Odds")), None)
        if not bo or len(P["h2h"]) != 3:
            continue
        mapa = {"OT_ONE": "home", "OT_CROSS": "draw", "OT_TWO": "away"}
        kodds = {mapa[o["type"]]: o["odds"] / 1000 for o in bo.get("outcomes", []) if o.get("type") in mapa and o.get("odds")}
        if len(kodds) != 3:
            continue
        justa = coletor._shin(P["h2h"])
        kp = coletor._shin(kodds)
        if max(abs(kp[x] - justa[x]) for x in justa) > cfg.get("aovivo_divergencia_max", 0.10):
            continue  # trava: Pinnacle e Kambi têm que estar "vendo" o mesmo jogo
        sel = "home" if lado_fav == "casa" else "away"
        # vitória do favorito x empate se contradizem: fica só a de maior EV (e nada se uma já foi avisada no jogo)
        if any(f"{ev.get('id')}|{x}|{gc}-{gf}" in avisados for x in (sel, "draw")):
            continue
        opcoes = []
        for s_, rotulo in ((sel, f"{time_fav} vence"), ("draw", "Empate")):
            odd = kodds.get(s_)
            if odd:
                evp = justa[s_] * odd - 1
                if ev_min <= evp <= cfg.get("ev_maximo", 0.15) and odd >= cfg.get("aovivo_odd_minima", 1.5):
                    opcoes.append((evp, s_, rotulo, odd))
        for evp, s_, rotulo, odd in sorted(opcoes, reverse=True)[:1]:
            k = f"{ev.get('id')}|{s_}|{gc}-{gf}"  # um aviso por placar
            if motivos_fav:
                if not mom:
                    continue  # sem histórico do momento: não dá para dizer que "quase" entrou
                quase(avisados, k, _linha(cfg, e, liga, f"{tipo.capitalize()} perdendo", "h2h",
                                          (casa if s_ == "home" else fora) if s_ != "draw" else "Draw", odd, justa[s_], evp, minuto, gc, gf, mom),
                      motivos_fav[0])
                continue
            avisados.append(k)
            alertas.append((_linha(cfg, e, liga, f"{tipo.capitalize()} perdendo", "h2h",
                                   (casa if s_ == "home" else fora) if s_ != "draw" else "Draw", odd, justa[s_], evp, minuto, gc, gf, mom),
                            _msg(cfg, {"SUPER FAVORITO": "⭐ Super favorito", "EQUILIBRADO": "⚖️ Jogo equilibrado:"}.get(tipo, "⭐ Favorito") + " perdendo", liga, casa, gc, gf, fora, minuto,
                                 rotulo, odd, justa[s_], evp, f"{time_fav} era {odd_pre:.2f} antes do jogo e pressiona" + (f"; {txt_reacao}" if txt_reacao and atras == lado_fav else ""))))
    try:
        reais[1].extend(_sem_pinnacle(cfg, d, fav, pin, reais[0]))
        reais[1].extend(_under_proprio(cfg, d, fav, reais[0]))
        reais[1].extend(_limite_1t(cfg, d, fav, reais[0]))
        _janela_limite(cfg, d, fav, reais[0], reais[1])  # por último: quem já teve alerta com valor não repete
    except Exception as ex:
        print(f"sem a Pinnacle: {type(ex).__name__} {ex}", flush=True)
    _guardar_teste_valor(reais[0])
    _anotar_gols(cfg, d, fav, reais[0])
    _fav_perdendo(cfg, d, fav, reais[0])
    barradas.FILA += [x[0] for x in sombra[1]]
    barradas.CANDS += [x for x in sombra[1] if x[0]["tipo"] != linha_baixa.TIPO]  # a Pinnacle não tem essa linha: não gasta crédito
    cantos_movi.rodar(cfg, d.get("events", []), _liga_de, HIST)  # estatísticas de cantos da bet365: só anota, em paralelo
    return reais[1]


def _linha_baixa(cfg, e, liga, casa, fora, gc, gf, minuto, K, P, mom, avisados):
    """Caçador de linhas baixas (linha_baixa.py): só Over, com os cantos da Unibet e da Pinnacle iguais e o momento confirmando."""
    if not cfg.get("linha_baixa", True) or not P.get("cantos") or None in P["cantos"]:
        return []
    eid = e["event"]["id"]
    snap = HIST[eid][-1][1] if HIST.get(eid) else {}
    if (snap.get("cantos_c"), snap.get("cantos_f")) != tuple(P["cantos"]):
        return []  # uma das casas ainda não contou o último canto: a linha pareceria baixa sem ser
    achou = linha_baixa.cacar(cfg, K["escanteios"], P["escanteios"], sum(P["cantos"]))
    chave = f"{eid}|escanteios|Over|{P['cantos']}"  # a mesma do alerta comum: um aviso por contagem de cantos
    if not achou or chave in avisados or chave.replace("|Over|", "|Under|") in avisados:
        return []
    linha, odd, evp, pj, ref, principal = achou
    cfg = dict(cfg, aovivo_ev_minimo=cfg.get("linha_baixa_ev_minimo", 0.05),
               aovivo_aposta_maxima_pct=cfg.get("linha_baixa_aposta_maxima_pct", 0.01))
    reg = _linha(cfg, e, liga, linha_baixa.TIPO, "escanteios", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom)
    reg.update(linha_ref=ref, linha_principal=principal, cantos_alerta=sum(P["cantos"]))
    if not momento_ok(mom, "escanteios", "Over"):
        if mom and not (mom["verm_c"] or mom["verm_f"]):
            quase(avisados, f"{chave}|baixa", reg, "momento do jogo")
        return []
    if odd_alta.barrada(cfg, reg):
        quase(avisados, f"{chave}|baixa", reg, odd_alta.FILTRO)
        return []
    avisados.append(chave)
    return [(reg, _msg(cfg, "🎯 Linha baixa de cantos", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} escanteios", odd, pj, evp,
                       f"Pinnacle trabalha com {principal:g}; {sum(P['cantos'])} cantos até agora; " + _motivo_mom(mom, "Over")))]


def _over_1t(cfg, e, liga, casa, fora, gc, gf, minuto, pid, K, P, mom, avisados):
    """Over de gols só do 1º tempo: mesmo valor e mesma pressão do over comum, dos 10 aos 35 min, e só com o preço da
    Pinnacle recém-gerado (trava em checar). A chance de gol no 1º tempo cai a cada minuto: preço de alguns minutos atrás vira EV falso."""
    if not cfg.get("aovivo_gols_1t", True) or pid != "FIRST_HALF":
        return []
    if not cfg.get("gols_1t_minuto_min", 10) <= minuto <= cfg.get("gols_1t_minuto_max", 35):
        return []
    chave = f"{e['event']['id']}|gols_1t|Over|{gc}-{gf}"  # um aviso por placar
    if chave in avisados:
        return []
    melhor = _melhor_over({"gols": K["gols_1t"]}, {"gols": P["gols_1t"]}, gc, gf, cfg, cfg.get("aovivo_ev_minimo", 0.03))
    if not melhor:
        return []
    linha, odd, evp, pj = melhor
    reg = _linha(cfg, e, liga, "Gols 1º tempo", "gols_1t", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom)
    if not momento_ok(mom, "gols", "Over"):
        if mom and not (mom["verm_c"] or mom["verm_f"]):
            quase(avisados, chave, reg, "momento do jogo")
        return []
    if odd_alta.barrada(cfg, reg):  # a melhor linha tem odd alta sem contexto: anota e tenta a melhor abaixo do teto
        quase(avisados, chave, reg, odd_alta.FILTRO)
        melhor = _melhor_over({"gols": K["gols_1t"]}, {"gols": P["gols_1t"]}, gc, gf, dict(cfg, odd_maxima=cfg.get("odd_teto", 2.3) - 0.001), cfg.get("aovivo_ev_minimo", 0.03))
        if not melhor:
            return []
        linha, odd, evp, pj = melhor
        reg = _linha(cfg, e, liga, "Gols 1º tempo", "gols_1t", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom)
    avisados.append(chave)
    return [(reg, _msg(cfg, "⏱️ Gols no 1º tempo", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols SÓ NO 1º TEMPO",
                       odd, pj, evp, _motivo_mom(mom, "Over")))]


def _movimentado(st):
    """1º tempo com chances dos dois lados (sem chutes da ESPN: pelos escanteios)."""
    ch_c, ch_f, sg_c, sg_f = (st.get(x) for x in ("chutes_c", "chutes_f", "gol_c", "gol_f"))
    return ch_c + ch_f >= 10 and sg_c + sg_f >= 4 if None not in (ch_c, ch_f, sg_c, sg_f) else (st.get("cantos_c") or 0) + (st.get("cantos_f") or 0) >= 7


def chance_over(faltam, minuto, perf=None, bonus=0, chutes=None, reacao=1.0):
    """Chance de saírem `faltam` gols ou mais até o fim, sem olhar odd nenhuma. Medida em 3.767 jogos de 30 campeonatos
    (backtest/over15_x_limite.py, 26/12/2026): 0,036 gol por minuto dali em diante; média de gols do campeonato com peso 0,6 e
    ataques x defesas com 0,35. chutes nos últimos 10 min: 4 ou mais = +3%, 0 ou 1 = -3% (aos 70', saiu gol em 60% x 55%;
    aos 60, 65 e 75' quase não separa: backtest/pressao_70.py).
    bonus: 5% se alguém precisa do resultado, que a base não tem como medir; é suposição. reacao: ver _reacao."""
    p = perf or {}
    mu = 0.036 * max(1, 95 - minuto) * max(0.3, p.get("confronto") or 1) ** 0.35 * ((p.get("gols_liga") or 2.9) / 2.9) ** 0.6 * (1 + 0.05 * bonus)
    mu *= 1 if chutes is None or 2 <= chutes <= 3 else 1.03 if chutes >= 4 else 0.97
    mu *= reacao
    return 1 - sum(math.exp(-mu) * mu ** k / math.factorial(k) for k in range(faltam))


def _odds_pre(fav, casa, fora):
    return next((v for v in (fav or {}).values() if casar(casa, [v["casa"]], 0.6) and casar(fora, [v["fora"]], 0.6)), None)


def _odd_pre(fav, casa, fora):
    """(lado do favorito do pré-jogo, odd dele) ou (None, None)."""
    f = _odds_pre(fav, casa, fora)
    return (None, None) if not f else ("casa", f["odd_casa"]) if f["odd_casa"] < f["odd_fora"] else ("fora", f["odd_fora"])


def favorito_max(cfg, perdendo):
    """Odd de antes até a qual o time é favorito (pedido do usuário, 26/12/2026: super até 1.50, favorito até 2.00). Medido em 43 mil jogos
    (backtest/faixas_favorito.py): perdendo no intervalo, 1.80 a 2.00 ainda empata ou vira 42% (1.60 a 1.80: 48%). Empatando não vale: vence só
    40% (48% até 1.80) e saem 5% menos gols do que o previsto; aí o corte segue 1.80."""
    return cfg.get("aovivo_favorito_max", 2.0) if perdendo else cfg.get("aovivo_favorito_max_empate", 1.80)


def lado_favorito(cfg, f, gc, gf, sk="", casa="", fora=""):
    """(lado que as regras de favorito acompanham, odd de antes do jogo, jogo equilibrado?) ou (None, None, False).
    Com favorito (favorito_max) é ele. Sem favorito (ex.: big six), é quem está perdendo, se a odd dele era de até equilibrado_odd_max
    (pedido do usuário, 26/12/2026). Medido em 54 mil jogos (backtest/classicos_equilibrados.py): nesses jogos quem perde reage só o que
    a odd já previa (entre grandes e médios: empata ou vira 34%, vira 11%), por isso não ganha o bônus de _reacao; valem as mesmas travas
    do favorito (pressão agora e valor contra a Pinnacle). Só entre times grandes (clube tradicional) e médios (fora do terço de baixo da tabela)."""
    if not f:
        return None, None, False
    lado, odd = ("casa", f["odd_casa"]) if f["odd_casa"] < f["odd_fora"] else ("fora", f["odd_fora"])
    atras = "casa" if gc < gf else "fora" if gf < gc else None
    if odd <= favorito_max(cfg, atras == lado):
        return lado, odd, False
    if atras and f[f"odd_{atras}"] <= cfg.get("equilibrado_odd_max", 3.6) and all(futebol_perfil.camisa(sk, t) or contexto.medio(sk, t) for t in (casa, fora)):
        return atras, f[f"odd_{atras}"], True
    return None, None, False


def _reacao(cfg, fav, sk, casa, fora, gc, gf):
    """Quanto sobe o ritmo de gols quando quem perde por 1 ou 2 é super favorito (+15%), favorito (+5%) ou clube tradicional (+5%).
    Quem não é favorito também se abre (backtest/quem_perde_se_abre.py): +3% perdendo por 1, +5% por 2; grande azarão (acima de 7.00), não.
    Medido do intervalo em diante em 54 mil jogos (backtest/favorito_perdendo.py, 26/12/2026); perto dos 60' é estimativa. Só na conta de
    chance de gol: não alerta sozinho e não vale para vitória nem empate, em que a odd já diz tudo."""
    if not 1 <= abs(gc - gf) <= 2:
        return 1.0
    atras = "casa" if gc < gf else "fora"
    lado, odd = _odd_pre(fav, casa, fora)
    r = 1.0 if lado != atras else 1.15 if odd <= 1.40 else 1.05 if odd <= favorito_max(cfg, True) else 1.0
    if r == 1.0 and (_odds_pre(fav, casa, fora) or {}).get(f"odd_{atras}", 0) <= 7:
        r = 1.03 if abs(gc - gf) == 1 else 1.05
    return r * (1.05 if futebol_perfil.camisa(sk, casa if atras == "casa" else fora) else 1.0)


def _over15_min(cfg, st):
    """Chance mínima (Pinnacle) para recomendar Over 1.5 no intervalo. As stats do 1º tempo são apoio: só mexem na régua. Em 815 jogos
    0 x 0 no intervalo (backtest/stats_1t.py), com 0 ou 1 chute no gol o Over 1.5 bateu 41%; com 2 ou mais, 47%."""
    no_gol = None if None in (st.get("gol_c"), st.get("gol_f")) else st["gol_c"] + st["gol_f"]
    return cfg.get("over15_chance_min", 0.50) + (0.03 if no_gol is not None and no_gol <= 1 else 0)


def no_gol_1t(evento_id):
    """Chutes no gol dos dois times no 1º tempo (última foto até os 45'), ou None se não foi vista."""
    st = next((s for m, s in reversed(HIST.get(evento_id) or []) if 40 <= m <= 45), {})
    return None if None in (st.get("gol_c"), st.get("gol_f")) else st["gol_c"] + st["gol_f"]


def chance_over15(minuto, gols, over25=None, gol_1t=None):
    """Chance de o jogo passar de 1.5 com 0 ou 1 gol até aqui (pedido do usuário, 26/12/2026: "equacione isso"; backtest/over15_equacao.py).
    Gols que faltam = exp(-3.6988 + 1.0352 ln(97 - minuto) + 0.3746 logit(chance de Over 2.5 antes do jogo)), 4% a menos no 0 x 0 (11.601 jogos).
    Dos 46 aos 65' desta temporada: com 1 gol previu 73% e bateu 73% (805 jogos); 0 x 0, previu 36% e bateu 34% (421). Com 0 ou 1 chute no gol
    no 1º tempo (gol_1t) saem menos gols (-14%±9 no 0 x 0, -24%±11 com 1 gol): desconto de 15%. Os chutes dos últimos 10 min quase não mudam a
    conta: ficam como critério de pressão. Sem a odd de antes do jogo, usa 50%. O ajuste por quantidade de gols é o mesmo de chance_mais (com 1 gol no
    intervalo dizia 76,9/76,6/77,6% e saiu 79,4/78,5/79,8% em 2017-20, 2020-23 e 2023-26): as duas contas dão o mesmo preço para o mesmo gol."""
    o = min(max(over25 or 0.5, 0.2), 0.92)
    mu = math.exp(-3.6988 + 1.0352 * math.log(97 - min(minuto, 95)) + 0.3746 * math.log(o / (1 - o))) * (0.96 * 1.016 if gols == 0 else 1.034) * (0.85 if gol_1t is not None and gol_1t <= 1 else 1)
    return 1 - math.exp(-mu) * (1 + mu if gols == 0 else 1)


def trava_over15(cfg, minuto, gols, over25, odd, gol_1t=None):
    """Por que o Over 1.5 ao vivo não pode alertar agora, ou None. Antes dos 40' nada muda; dos 40' ao intervalo espera; dos 46
    aos 65' a odd precisa pagar também a nossa conta; depois, só com 1 gol, que é o over limite de sempre. Com 0 x 0, não sai mais a partir dos 40'."""
    if gols > 1 or minuto < cfg.get("over15_espera_de", 40):
        return None
    if minuto < cfg.get("over15_espera_ate", 46):
        return "Over 1.5 dos 40' ao intervalo: esperando"
    if minuto > cfg.get("over15_minuto_max", 65):
        return None if gols else "Over 1.5 com 0 x 0 depois dos 65'"
    if not gols and not cfg.get("over15_zero_a_zero", False):  # bate em 31% (70% com 1 gol) e tiraria a vez do over limite (pedido do usuário, 26/12/2026)
        return "Over 1.5 com 0 x 0 dos 46 aos 65': guarda a vez do over limite"
    return None if chance_over15(minuto, gols, over25, gol_1t) * odd - 1 >= cfg.get("over15_ev_proprio", 0.05) else "Over 1.5 dos 46 aos 65': a odd não paga a nossa conta"


def _sem_over15(cfg, e, liga, gc, gf, minuto, K, P, mom, avisados, over25=None):
    """As odds sem a linha de Over 1.5 quando ela não pode alertar; a que teria valor na Pinnacle fica nas quase entradas, para medir a trava."""
    g1 = no_gol_1t(e["event"]["id"])
    motivo = trava_over15(cfg, minuto, gc + gf, over25, (K["gols"].get(1.5) or {}).get("Over", 0), g1) if 1.5 in K["gols"] else None
    if not motivo:
        return K
    m = _melhor_over(dict(K, gols={1.5: K["gols"][1.5]}), P, gc, gf, cfg, cfg.get("aovivo_ev_minimo", 0.03))
    if m:
        reg = _linha(cfg, e, liga, "Gols", "totals", "Over 1.5", m[1], m[3], m[2], minuto, gc, gf, mom)
        reg.update(over25_pre=over25, no_gol_1t=g1, chance_propria=round(chance_over15(minuto, gc + gf, over25, g1), 4))
        quase(avisados, f"{e['event']['id']}|{motivo}", reg, motivo)
    return dict(K, gols={l: x for l, x in K["gols"].items() if l != 1.5})


def _conta_over15(cfg, alertas, minuto, gols, over25, gol_1t=None):
    """Escreve a nossa conta no alerta de Over 1.5 dos 46 aos 65' e na planilha."""
    for reg, msg in alertas:
        if reg["selecao"] == "Over 1.5" and reg["mercado"] == "totals" and cfg.get("over15_espera_ate", 46) <= minuto <= cfg.get("over15_minuto_max", 65):
            p = chance_over15(minuto, gols, over25, gol_1t)
            reg.update(over25_pre=over25, no_gol_1t=gol_1t, chance_propria=round(p, 4))
            if msg:
                msg.append((f"🧮 Nossa conta: chance {p:.0%}; não entre abaixo de {(1 + cfg.get('over15_ev_proprio', 0.05)) / p:.2f}" + (f"; {gol_1t:g} chutes no gol no 1º tempo" if gol_1t is not None else ""), False))


_GOLS_VISTOS = {}  # jogo -> [(minuto, total de gols)]


def gols_recentes(eid, minuto, gols, janela=15):
    """Gols vistos por este monitor nos últimos 15 min (começa em 0 quando ele reinicia)."""
    h = _GOLS_VISTOS.setdefault(eid, [])
    if not h or h[-1][1] != gols:
        h.append((minuto, gols))
    antes = [g for m, g in h if m <= minuto - janela]
    return max(0, gols - (antes[-1] if antes else h[0][1]))


SO_NOSSA = "valor só pela nossa conta, sem a odd da casa concordar"
FRENTE_TESTE = "over à frente com valor de 0 a 3% (teste)"
LIMITE_TESTE = "over limite com valor de 0 a 3%, sem alerta (teste)"
LIMITE_LIGA = "over limite com valor só pela odd justa do campeonato, sem alerta (teste)"
# Gols esperados no fim do jogo pela Pinnacle ao vivo / pela nossa conta, por campeonato (pedido do usuário, 02/01/2027: "temos que aplicar nessa regra a odd justa por
# campeonato"). 745 jogos, puxado para a média de todos quando há poucos (backtest/ajuste_liga_pinnacle.py). Em jogos não vistos errou menos em 107 de 120 divisões no over à
# frente e 114 de 120 no over limite. Vale no over à frente (mais 2 gols, 46 a 65'); no over limite só anota, porque as apostas seguem no prejuízo. Liga fora da lista: como era.
GOLS_LIGA = {"soccer_mexico_ligamx": 1.108, "soccer_italy_serie_a": 1.053, "soccer_uefa_europa_league": 1.047, "soccer_epl": 1.043, "soccer_france_ligue_one": 1.043,
             "soccer_spain_la_liga": 1.036, "soccer_portugal_primeira_liga": 1.030, "soccer_germany_bundesliga": 1.015, "soccer_uefa_champs_league": 1.014,
             "soccer_efl_champ": 1.011, "soccer_netherlands_eredivisie": 0.999}


def gols_da_liga(cfg, liga):
    return GOLS_LIGA.get(SPORT.get(liga, ""), 1) if cfg.get("ajuste_campeonato", False) else 1


def na_frente(cfg, minuto, gols, linha):
    """É o over à frente do usuário: mais 2 gols, dos 46 aos 65'? (0 x 0 tem regra própria, chance_over15)"""
    return gols > 0 and linha == gols + 1.5 and cfg.get("over15_espera_ate", 46) <= minuto <= cfg.get("over15_minuto_max", 65)
_TESTE_VALOR = []   # over limite a anotar no fim da volta, se nenhuma regra alertou


def _teste_valor(cfg, e, liga, casos, minuto, gc, gf, o25, mom, avisados):
    """TESTE SILENCIOSO (ok do usuário, 02/01/2027: "pode programar e publicar o teste silencioso"; "faça o mesmo com o over limite dentro da regra dos 70 a 80
    minutos"). Dentro dos critérios de sempre, com valor de 0% até o mínimo do alerta na nossa conta junto com a da casa:
    over à frente: mais 2 gols, 46 a 65' (é o que ele chama de "over 1.5"). Com 3%+ quase nada passa: 3, 6 e 26 apostas em 746 jogos; com 0%+, 10, 39 e 111
    (backtest/over_frente_campeonato.py). over limite: mais 1 gol, 70 a 80'. O alerta pelo método (_janela_limite) já aceita essa faixa: anota só o que ele deixou passar.
    SÓ ANOTA nas quase entradas, uma vez por placar: nenhum alerta muda, nenhuma consulta nova (a odd é a que as regras leem nesta volta). Desligar: "teste_valor_0_3": false."""
    if not cfg.get("teste_valor_0_3", False):
        return
    if cfg.get("over15_espera_ate", 46) <= minuto <= cfg.get("over15_minuto_max", 65):
        gols = 2
    elif cfg.get("quente_minuto_max", 70) <= minuto <= cfg.get("limite_minuto_max", 80):
        gols = 1
    else:
        return
    linha = gc + gf + gols - 0.5
    caso = next((c for c in casos if c[2] == linha), None)
    if not caso or (gols == 2 and linha == 1.5 and not cfg.get("over15_zero_a_zero", False)):
        return
    k = kambi_totais_ao_vivo(e["event"]["id"])["gols"].get(linha) or {}
    if len(k) != 2 or not cfg.get("aovivo_odd_minima", 1.5) <= k["Over"] <= cfg.get("odd_maxima", 3.5):
        return
    fator = gols_da_liga(cfg, liga)
    propria = chance_mais(gols, minuto, o25, fator=fator if gols == 2 else 1)
    if gols == 1:                               # mesma conta do alerta: favorito perdendo tem preço próprio
        atras = "casa" if gc < gf else "fora" if gf < gc else None
        propria = favorito_atras_preco(cfg, propria, atras, *caso[4])
    p = odd_propria.mista(propria, k["Over"], k["Under"])
    valor = p * k["Over"] - 1
    if gols == 1 and valor < 0:                 # hoje não tem valor: teria com a odd justa do campeonato?
        nova = favorito_atras_preco(cfg, chance_mais(1, minuto, o25, fator=fator), atras, *caso[4])
        pn = odd_propria.mista(nova, k["Over"], k["Under"])
        if 0 <= pn * k["Over"] - 1 <= cfg.get("ev_maximo", 0.15):
            reg = _linha(cfg, e, liga, caso[0], "totals", f"Over {linha:g}", k["Over"], pn, pn * k["Over"] - 1, minuto, gc, gf, mom)
            reg.update(idade_justa=None, over25_pre=o25, chance_propria=round(nova, 4), gols_liga=fator, odd_under=k["Under"])
            _TESTE_VALOR.append((f"{e['event']['id']}|gols|Over|{gc}-{gf}", reg, LIMITE_LIGA))
        return
    if not 0 <= valor < cfg.get("odd_propria_ev", 0.03):
        return
    reg = _linha(cfg, e, liga, caso[0], "totals", f"Over {linha:g}", k["Over"], p, valor, minuto, gc, gf, mom)
    reg.update(idade_justa=None, over25_pre=o25, chance_propria=round(propria, 4), odd_under=k["Under"])
    chave = f"{e['event']['id']}|gols|Over|{gc}-{gf}"
    if gols == 2:
        quase(avisados, f"{chave}|frente_teste", reg, FRENTE_TESTE)
    else:
        _TESTE_VALOR.append((chave, reg, LIMITE_TESTE))


def _guardar_teste_valor(avisados):
    """Fim da volta: anota os over limites de 0 a 3% que nenhuma regra alertou."""
    while _TESTE_VALOR:
        chave, reg, motivo = _TESTE_VALOR.pop(0)
        if chave not in avisados:
            quase(avisados, f"{chave}|limite_{'liga' if motivo == LIMITE_LIGA else 'teste'}", reg, motivo)


def _sem_pinnacle(cfg, d, fav, pin, avisados):
    """Trocação, favorito perdendo, over à frente ou over limite em que a Pinnacle não confirmou o valor (preço não bate, velho ou sem o jogo): alerta assim mesmo quando a odd
    paga a nossa conta (pedido do usuário, 26/12/2026: "se o preço da Pinnacle não bater, mas o jogo bater os critérios, pode alertar; nos dois
    casos entramos e depois comparamos"). Vale também o over
    à frente (46 a 65', mais 1 ou 2 gols em jogo muito aberto: 3+ gols com intensidade_forte, ou 2+ gols em 15 min;
    backtest/over_frente_loucura.py) e o over limite (70 a 80', com intensidade_forte). Nos outros, só mais um gol, onde a conta foi medida jogo a jogo (backtest/favorito_sem_pressao.py). Aposta de até 0,5% da banca. Marca sem_pinnacle e ev_pinnacle para comparar. Roda depois das regras de sempre: quem a Pinnacle confirma tem a vez."""
    out = []
    if not cfg.get("sem_pinnacle", True):
        return out
    for e in d.get("events", []):
        ev, live = e.get("event", {}), e.get("liveData") or {}
        liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
        minuto, casa, fora = relogio.get("minute"), ev.get("homeName"), ev.get("awayName")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        chave = f"{ev.get('id')}|gols|Over|{gc}-{gf}"
        if not liga or minuto is None or relogio.get("running") is False or not _minuto_totais(cfg, minuto):
            continue
        # quem entrou antes dos 70' sem a Pinnacle não tira a vez do over limite no mesmo placar (com ou sem ela)
        if minuto >= cfg.get("quente_minuto_max", 70) and f"{chave}|cedo" in avisados:
            for x in (chave, f"{chave}|cedo"):
                while x in avisados:
                    avisados.remove(x)
            continue  # na próxima volta as regras com a Pinnacle olham primeiro
        if chave in avisados:
            continue
        gols_recentes(ev["id"], minuto, gc + gf)  # guarda o placar mesmo sem stats
        pre, mom = _odds_pre(fav, casa, fora), momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
        o25 = (pre or {}).get("over25")
        if not mom or not o25 or not 0 < o25 < 1:
            continue
        sk = SPORT.get(liga, "")
        atras = "casa" if gc < gf else "fora" if gf < gc else None
        lado, _, igual = lado_favorito(cfg, pre, gc, gf, sk, casa, fora)
        gols, casos = gc + gf, []  # (tipo, motivo, linha, favorito sem vencer?)
        if favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf):
            casos.append(("Gols", f"{casa if atras == 'casa' else fora} era o favorito e está perdendo", gols + 0.5, True))
        elif not atras and cfg.get("aovivo_trocacao", True) and cfg.get("trocacao_minuto_min", 15) <= minuto <= cfg.get("trocacao_minuto_max", 70) and trocacao_leve(mom):
            nec = {l: contexto.necessidade(sk, t) for l, t in (("casa", casa), ("fora", fora))}
            motivo = _motivo_trocacao(liga, casa, fora, {l: bool(n and n["precisa"]) for l, n in nec.items()}, lado)[1]
            if motivo:
                casos.append(("Trocação", motivo, gols + 0.5, True))
        # Over à frente só em jogo louco: 3+ gols com intensidade muito forte (mais 2 gols: 45% x 34% da média) ou 2+ gols em 15 min (mais 1: 77% x 71%;
        # mais 2: 41% x 35%). Com 0 ou 1 gol a intensidade não separa nada, e a vez fica para o over limite (pedidos do usuário, 26/12/2026)
        louco = gols_recentes(ev["id"], minuto, gols) >= cfg.get("loucura_gols_15", 2) and not (mom["verm_c"] or mom["verm_f"])
        if gols and abs(gc - gf) <= 2 and cfg.get("over15_espera_ate", 46) <= minuto <= cfg.get("over15_minuto_max", 65) and (louco or (gols >= 3 and intensidade_forte(cfg, mom))):
            porque = "jogo louco: 2 ou mais gols em 15 min" if louco else "intensidade muito forte"
            for l in ((gols + 1.5, gols + 0.5) if gols >= 3 else (gols + 0.5, gols + 1.5)):  # com 3+ gols, mais 2 é onde o jogo louco mais passa da média
                casos.append(("Over à frente", f"{porque}; " + _motivo_mom(mom, "Over"), l, bool(lado and not igual and atras in (None, lado))))
        if (cfg.get("quente_minuto_max", 70) <= minuto <= cfg.get("limite_minuto_max", 80) and abs(gc - gf) <= 2 and not casos and intensidade_forte(cfg, mom)):
            casos.append(("Gols", "Over limite com intensidade muito forte; " + _motivo_mom(mom, "Over"), gols + 0.5, bool(lado and not igual and atras in (None, lado))))
        # Nos outros jogos com a pressão de sempre, a nossa conta também vale (pedido do usuário, 28/12/2026), medida meio a meio com a odd da Unibet
        # (odd_propria.mista). Só Over: o Under segue com a Pinnacle. Só jogo que esta volta já leu na Unibet: nenhuma consulta nova
        n_velhos = len(casos)
        if cfg.get("odd_propria_futebol", False) and ev["id"] in _K_VOLTA and abs(gc - gf) <= 2 and momento_ok(mom, "gols", "Over"):
            casos += [("Gols", _motivo_mom(mom, "Over"), gols + x, bool(lado and not igual and atras in (None, lado))) for x in (0.5, 1.5)]
        if not casos:
            continue
        try:
            _teste_valor(cfg, e, liga, [(*c, (lado, igual)) for c in casos], minuto, gc, gf, o25, mom, avisados)
        except Exception as ex:             # um teste nunca derruba os alertas
            print(f"teste de valor de 0 a 3%: {type(ex).__name__}", flush=True)
        g1 = no_gol_1t(ev["id"])
        for i, (tipo, motivo, linha, fav_sem_vencer) in enumerate(casos):
            # modelo de 30/12 (pedido do usuário, 28/12/2026): todo Over precisa de valor na nossa conta junto com a odd da casa. Só pela nossa, perdeu nas
            # odds reais (backtest/gols_odd_real.py: 21V 47D na bet365 e na Pinnacle): fica anotado
            meio = i >= n_velhos or bool(coletor._novas())
            minimo = cfg.get("odd_propria_ev", 0.03) if meio else cfg.get("sem_pinnacle_ev", 0.05)
            k = kambi_totais_ao_vivo(ev["id"])["gols"].get(linha) or {}
            odd = k.get("Over", 0)
            piso = (minuto >= cfg.get("quente_minuto_max", 70) and linha == gols + 0.5 and _minima_fav(cfg, mom, atras, lado, igual, gc, gf)) or cfg.get("aovivo_odd_minima", 1.5)
            if len(k) != 2 or not piso <= odd <= cfg.get("odd_maxima", 3.5) or (linha == 1.5 and trava_over15(cfg, minuto, gols, o25, odd, g1)):
                continue
            fator = gols_da_liga(cfg, liga) if na_frente(cfg, minuto, gols, linha) else 1
            p = chance_over15(minuto, gols, o25, g1) if linha == 1.5 else chance_mais(int(linha + 0.5) - gols, minuto, o25, fator=fator)
            if linha == gols + 0.5 and minuto >= cfg.get("quente_minuto_max", 70):
                p = favorito_atras_preco(cfg, p, atras, lado, igual)
            propria = p
            if meio:
                p = odd_propria.mista(p, odd, k["Under"])
            valor = ev_sem_liga = p * odd - 1
            if fator != 1:                      # o teto segue pela conta de antes: o campeonato não tira alerta que já saía
                antes = chance_mais(2, minuto, o25)
                ev_sem_liga = (odd_propria.mista(antes, odd, k["Under"]) if meio else antes) * odd - 1
            if minimo <= valor and min(valor, ev_sem_liga) <= cfg.get("ev_maximo", 0.15):
                break
            if meio and i < n_velhos and cfg.get("sem_pinnacle_ev", 0.05) <= propria * odd - 1 <= cfg.get("ev_maximo", 0.15):
                quase(avisados, f"{chave}|{tipo}|so_nossa", _linha(cfg, e, liga, tipo, "totals", f"Over {linha:g}", odd, propria, propria * odd - 1, minuto, gc, gf, mom), SO_NOSSA)
        else:
            continue
        c2 = dict(cfg, aovivo_aposta_maxima_pct=cfg.get("sem_pinnacle_aposta_pct", 0.005), aovivo_ev_minimo=minimo)
        reg = _linha(c2, e, liga, tipo, "totals", f"Over {linha:g}", odd, p, valor, minuto, gc, gf, mom)
        reg.update(idade_justa=None, sem_pinnacle=True, ev_pinnacle=None, over25_pre=o25, chance_propria=round(propria, 4))
        if fator != 1:
            reg.update(gols_liga=fator, ev_sem_liga=round(ev_sem_liga, 4))     # para medir: o que seria sem o campeonato
        if meio:
            reg["odd_propria"] = True  # para comparar depois com os alertas confirmados pela Pinnacle
        P = next((v for (a, b), v in (pin or {}).items() if casar(casa, [a], 0.6) and casar(fora, [b], 0.6) and v.get("placar") == (gc, gf)), None)
        x = ((P or {}).get("gols") or {}).get(linha) or {}
        if "over" in x and "under" in x:
            reg["ev_pinnacle"] = round(coletor._shin({"Over": x["over"], "Under": x["under"]})["Over"] * odd - 1, 4)
        al = [(reg, _msg(c2, {"Trocação": "⚔️ Trocação", "Over à frente": "🎯 Over à frente"}.get(tipo, "⚽ Gols"), liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols", odd, p, valor, motivo)
               + [("⚠️ Sem a Pinnacle: ela não confirmou o valor" + (f" (EV {reg['ev_pinnacle'] * 100:.1f}% por ela)" if reg["ev_pinnacle"] is not None else "")
                   + (f"; vale a nossa conta ({propria:.0%}) junto com a odd da casa, chance {p:.0%}. Aposta reduzida" if meio else f"; vale só a nossa conta, chance {p:.0%}. Aposta reduzida"), False)])]
        _criterio(al, fav_sem_vencer)
        if minuto >= cfg.get("quente_minuto_max", 70) and linha == gols + 0.5:
            _contexto_over(*al[0], casa, fora, atras, lado, igual)
        avisados += [chave] + ([f"{chave}|cedo"] if minuto < cfg.get("quente_minuto_max", 70) else [])
        out += al
    return out


def _under_proprio(cfg, d, fav, avisados):
    """Under de gols só pela nossa conta, meio a meio com a odd da Unibet (odd_propria.mista), sem a Pinnacle (pedido do usuário, 28/12/2026: "esse
    under pode vir de outro lugar"). As travas do Under seguem: jogo morno agora, sem expulsão, até 1 gol de diferença e, dos 60' em diante, ninguém
    que precise do resultado empatando ou perdendo. Só jogo que esta volta já leu na Unibet: nenhuma consulta nova. Desligar: "under_propria": false."""
    out = []
    if not cfg.get("under_propria", False) or not cfg.get("futebol_under_vivo", True):
        return out
    for e in d.get("events", []):
        ev, live = e.get("event", {}), e.get("liveData") or {}
        liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
        minuto, casa, fora = relogio.get("minute"), ev.get("homeName"), ev.get("awayName")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        chave = f"{ev.get('id')}|gols|Under|{gc}-{gf}"
        if (not liga or minuto is None or relogio.get("running") is False or not _minuto_totais(cfg, minuto) or ev["id"] not in _K_VOLTA or abs(gc - gf) > 1
                or chave in avisados or f"{ev.get('id')}|gols|Over|{gc}-{gf}" in avisados):
            continue
        mom, o25 = momento(ev["id"], cfg.get("aovivo_momento_minutos", 10)), (_odds_pre(fav, casa, fora) or {}).get("over25")
        if not o25 or not 0 < o25 < 1 or not momento_ok(mom, "gols", "Under"):
            continue
        nec = [contexto.necessidade(SPORT.get(liga, ""), t) for t in (casa, fora)]
        if minuto >= 60 and any(n and n["precisa"] and a <= b for n, a, b in zip(nec, (gc, gf), (gf, gc))):
            continue
        melhor, minimo = None, cfg.get("odd_propria_ev", 0.03)
        for n in (1, 2):  # sair menos de n gols até o fim
            linha = gc + gf + n - 0.5
            k = kambi_totais_ao_vivo(ev["id"])["gols"].get(linha) or {}
            odd = k.get("Under", 0)
            if len(k) != 2 or not cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5):
                continue
            propria = 1 - chance_mais(n, minuto, o25)
            p = odd_propria.mista(propria, odd, k["Over"])
            if minimo <= p * odd - 1 <= cfg.get("ev_maximo", 0.15) and (not melhor or p * odd - 1 > melhor[2]):
                melhor = linha, odd, p * odd - 1, p, propria
        if not melhor:
            continue
        linha, odd, valor, p, propria = melhor
        c2 = dict(cfg, aovivo_aposta_maxima_pct=cfg.get("sem_pinnacle_aposta_pct", 0.005), aovivo_ev_minimo=minimo)
        reg = _linha(c2, e, liga, "Gols", "totals", f"Under {linha:g}", odd, p, valor, minuto, gc, gf, mom)
        reg.update(idade_justa=None, sem_pinnacle=True, odd_propria=True, ev_pinnacle=None, over25_pre=o25, chance_propria=round(propria, 4))
        out.append((reg, _msg(c2, "⚽ Gols", liga, casa, gc, gf, fora, minuto, f"Under {linha:g} gols", odd, p, valor, _motivo_mom(mom, "Under"))
                    + [(f"🧮 Pela nossa conta ({propria:.0%}) junto com a odd da casa, chance {p:.0%}. Aposta reduzida", False)]))
        avisados.append(chave)
    return out


def chance_1t(minuto, over25):
    """Chance de sair mais um gol até o intervalo, pela chance de Over 2.5 antes do jogo. Medida dos 15 aos 33' em 1.820 jogos de 2026/27; o peso do
    Over 2.5 vem de 49.785 jogos antigos (backtest/calibrar_1t.py). Em jogos não vistos: disse 33/38/43/47/52/57/65%, saiu 33/37/43/48/53/58/63%.
    O placar não muda a chance (0, 1 ou 2+ gols: 51/51/49%)."""
    return 1 - math.exp(-math.exp(-3.5095 + 0.9713 * math.log(47 - minuto) + 0.4362 * math.log(over25 / (1 - over25))))


def favorito_atras_preco(cfg, p, atras, lado, igual):
    """Chance do over limite (mais um gol) com o favorito perdendo: 10% mais gols esperados. A odd de antes do jogo já traz campeonato e times, mas não
    isto. Medido (28/12/2026): 541 jogos com o favorito perdendo no intervalo, +9,8% (±6,8) no 2º tempo (backtest/disputa_over_limite.py); minuto a
    minuto, a conta dizia 52/51% e saiu 58/62% nos 15-33' e 70-80' (100 e 91 jogos, as duas metades; backtest/limite_contexto_preco.py). Fica o menor."""
    return 1 - (1 - p) ** cfg.get("favorito_atras_gols", 1.10) if atras and atras == lado and not igual else p


def _contexto_over(reg, msg, casa, fora, atras, lado, igual):
    """Over limite: anota o contexto de quem está perdendo (pedido do usuário, 28/12/2026: "leve em consideração o contexto, disputa de alguma coisa ou
    rebaixamento"). 1 = o favorito perde; 2 = quem perde disputa título, vaga ou foge da queda. prioridade.ordenar usa na ordem; não cria nem corta alerta.
    Medido em 5.967 jogos do fim de 5 temporadas (backtest/disputa_over_limite.py), gols do 2º tempo contra o esperado pela odd: favorito perdendo no
    intervalo +9,8% (±6,8, igual nas duas metades); perdendo e no topo +5,3% (±5,3); contra a queda +2,5% (±5,7); empate com disputa 0%."""
    if not atras:
        return
    quem = casa if atras == "casa" else fora
    if atras == lado and not igual:
        reg["contexto_over"] = 1
        msg.append((f"🎯 Contexto: {quem} era o favorito e está perdendo", False))
        return
    try:
        nec = contexto.necessidade(reg["sport_key"], quem)
    except Exception as e:
        return print(f"contexto do over limite: {type(e).__name__}", flush=True)
    if nec and nec["precisa"]:
        reg["contexto_over"] = 2
        msg.append((f"🎯 Contexto: está perdendo e precisa do resultado. {nec['txt']}", False))


# As 11 ligas em que a regra foi medida. Em 426 jogos de outras (EUA, Argentina, Brasil, Turquia, Bélgica, Escócia) a pressão no 1º tempo deu MENOS gol
LIGAS_QUALIDADE = {"soccer_epl", "soccer_efl_champ", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga", "soccer_france_ligue_one",
                   "soccer_netherlands_eredivisie", "soccer_portugal_primeira_liga", "soccer_mexico_ligamx", "soccer_uefa_champs_league", "soccer_uefa_europa_league"}
FORA_QUALIDADE = "over limite do 1º tempo: liga em que a regra não foi medida"
SOMBRA_QUALIDADE = "over limite do 1º tempo: modo sombra"


def rever_qualidade(cfg, plan, avisados):
    """Revisão com 100 alertas resolvidos: acerto abaixo de 59% (o empate na odd média de 1,71) manda um e-mail ao dono e o alerta SEGUE saindo até ele
    decidir (pedido do usuário, 29/12/2026: "me avise antes de deixar em modo sombra"). Repete a cada 50 alertas. Modo sombra: "qualidade_1t_sombra": true."""
    r = [p["resultado"] == "ganhou" for p in plan if p.get("qualidade_1t") and p.get("resultado") in ("ganhou", "perdeu")]
    n, minimo = len(r), cfg.get("qualidade_1t_acerto_min", 0.59)
    marca = f"rever_qualidade_1t|{n // 50}"
    if n < cfg.get("qualidade_1t_rever", 100) or sum(r) / n >= minimo or marca in avisados or cfg.get("qualidade_1t_sombra"):
        return False
    try:
        import aviso_dono
        aviso_dono.enviar("Over limite do 1º tempo: acerto abaixo do combinado", f"Em {n} alertas de 6+ chutes, o acerto está em {sum(r) / n:.0%}, abaixo dos {minimo:.0%} combinados. "
                          "Os alertas continuam saindo até você decidir. Para deixar só anotando, responda ao seu consultor.")
    except Exception as ex:               # não saiu: tenta de novo no próximo alerta
        print(f"aviso da revisão do over limite: {type(ex).__name__}", flush=True)
        return False
    avisados.append(marca)
    return True


def _qualidade_1t(cfg, e, liga, casa, fora, gc, gf, minuto, mom, odd, p, avisados):
    """Over limite do 1º tempo DE QUALIDADE (pedido do usuário, 28/12/2026: "uns 6 alertas com boa chance de dar green, tem que ter filtro de qualidade").
    15 a 33', 6+ chutes em 10 min, até 2 gols de diferença, odd de 1,50 a 2,20. NÃO exige valor na conta: exceção aprovada por ele, com três proteções
    (só as ligas medidas, 0,25% da banca, revisão com 100 alertas). Escolhida entre 2.100 regras em metade de 831 jogos e conferida na outra
    (backtest/seis_por_dia.py): Unibet 121 alertas, 65% de acerto, +10,2% (±15); bet365 67%, +11,9%; Pinnacle 66%, +14,0%. Lucro ainda não provado.
    Um por jogo; não gasta a vez do alerta com valor. Devolve (linha, mensagens) ou None."""
    marca = f"{e['event']['id']}|qualidade_1t"
    if (not coletor._novas() or not cfg.get("qualidade_1t", True) or marca in avisados or mom["verm_c"] or mom["verm_f"] or (_soma(mom, "chutes") or 0) < 6
            or not 1.5 <= odd <= cfg.get("qualidade_1t_odd_max", 2.2) or p * odd - 1 < -0.12 or gols_recentes(e["event"]["id"], minuto, gc + gf, 3)):
        return None
    pct = cfg.get("qualidade_1t_aposta_pct", 0.0025)
    reg = _linha(cfg, e, liga, "Gols 1º tempo", "gols_1t", f"Over {gc + gf + 0.5:g}", odd, p, p * odd - 1, minuto, gc, gf, mom)
    reg.update(stake=round(cfg["banca"] * pct, 2), stake_pct=pct, qualidade_1t=True, limite_1t=True, idade_justa=None, sem_pinnacle=True, ev_pinnacle=None)
    motivo = FORA_QUALIDADE if reg["sport_key"] not in LIGAS_QUALIDADE else SOMBRA_QUALIDADE if cfg.get("qualidade_1t_sombra", False) else None
    if motivo:
        quase(avisados, marca, reg, motivo)
        return None
    rever_qualidade(cfg, _ler(PLAN_AV, []), avisados)
    avisados.append(marca)
    return reg, [("", False), (f"⏱️ Over limite do 1º tempo · {bot.com_bandeira(liga, reg['sport_key'])}", True), (f"{casa} {gc}x{gf} {fora} · {minuto}'", False),
                 (f"➡️ {reg['selecao']} gols SÓ NO 1º TEMPO @ {odd:.2f} · mín 1.50", True), (f"💰 {cfg['banca'] * pct / cfg.get('unidade', 100):.2g} un = R$ {reg['stake']:.0f}", False),
                 (f"📌 {_motivo_mom(mom, 'Over')}", False), ("📊 Em jogos assim, saiu mais um gol até o intervalo em 65% (121 jogos). Lucro ainda em teste", False)]


def _limite_1t(cfg, d, fav, avisados):
    """Over limite do 1º tempo (pedido do usuário, 28/12/2026: "mesmos critérios do over limite do 2º tempo, com odd de valor"; janela dos 15 aos 33'):
    só mais um gol até o intervalo, intensidade_forte, sem expulsão, até 2 gols de diferença e odd que paga a nossa conta (5 a 15%). Aposta de até 0,5%.
    A chance é calculada antes; só jogo que passa em tudo consulta a odd. Roda depois das outras regras: quem a Pinnacle confirma tem a vez.
    Desligar: "limite_1t": false."""
    out = []
    if not cfg.get("limite_1t", False):
        return out
    for e in d.get("events", []):
        ev, live = e.get("event", {}), e.get("liveData") or {}
        liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
        minuto, casa, fora = relogio.get("minute"), ev.get("homeName"), ev.get("awayName")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        chave = f"{ev.get('id')}|gols_1t|Over|{gc}-{gf}"  # a mesma do over do 1º tempo: um aviso por placar
        if (not liga or minuto is None or relogio.get("running") is False or str(relogio.get("periodId", "")).upper() != "FIRST_HALF" or abs(gc - gf) > 2
                or not cfg.get("limite_1t_minuto_min", 15) <= minuto <= cfg.get("limite_1t_minuto_max", 33) or chave in avisados):
            continue
        mom, o25 = momento(ev["id"], cfg.get("aovivo_momento_minutos", 10)), (_odds_pre(fav, casa, fora) or {}).get("over25")
        if not o25 or not 0 < o25 < 1 or not mom:
            continue
        lado, _, igual = lado_favorito(cfg, _odds_pre(fav, casa, fora), gc, gf, SPORT.get(liga, ""), casa, fora)
        atras = "casa" if gc < gf else "fora" if gf < gc else None
        forte = intensidade_forte(cfg, mom)
        # modelo de 30/12: vale a pressão comum (4+ chutes ou 2+ no gol) ou o favorito perdendo, como no 2º tempo; quem segura é o valor (pedido do usuário, 28/12/2026)
        if not forte and not (coletor._novas() and (momento_ok(mom, "gols", "Over") or favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf))):
            continue
        p, linha, minimo = favorito_atras_preco(cfg, chance_1t(minuto, o25), atras, lado, igual), gc + gf + 0.5, cfg.get("sem_pinnacle_ev", 0.05)
        propria, novas = p, coletor._novas()
        k = kambi_totais_ao_vivo(ev["id"])["gols_1t"].get(linha) or {}
        odd = k.get("Over", 0)
        if len(k) != 2 or not cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5):
            continue
        if novas:  # modelo de 30/12: a mesma regra dos outros Overs, nossa conta junto com a odd da casa (pedido do usuário, 28/12/2026)
            p, minimo = odd_propria.mista(p, odd, k["Under"]), cfg.get("odd_propria_ev", 0.03)
        if not minimo <= p * odd - 1 <= cfg.get("ev_maximo", 0.15):
            al = _qualidade_1t(cfg, e, liga, casa, fora, gc, gf, minuto, mom, odd, p, avisados) if novas else None
            if al:
                _criterio([al], bool(lado and not igual and atras in (None, lado)))
                _contexto_over(*al, casa, fora, atras, lado, igual)
                out.append(al)
            if novas and cfg.get("sem_pinnacle_ev", 0.05) <= propria * odd - 1 <= cfg.get("ev_maximo", 0.15):
                quase(avisados, f"{chave}|so_nossa", _linha(cfg, e, liga, "Gols 1º tempo", "gols_1t", f"Over {linha:g}", odd, propria, propria * odd - 1, minuto, gc, gf, mom), SO_NOSSA)
            continue
        c2 = dict(cfg, aovivo_aposta_maxima_pct=cfg.get("sem_pinnacle_aposta_pct", 0.005), aovivo_ev_minimo=minimo)
        reg = _linha(c2, e, liga, "Gols 1º tempo", "gols_1t", f"Over {linha:g}", odd, p, p * odd - 1, minuto, gc, gf, mom)
        reg.update(idade_justa=None, sem_pinnacle=True, limite_1t=True, ev_pinnacle=None, over25_pre=o25, chance_propria=round(propria, 4))
        if novas:
            reg["odd_propria"] = True
        al = (reg, _msg(c2, "⏱️ Over limite do 1º tempo", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols SÓ NO 1º TEMPO", odd, p, p * odd - 1,
                              ("intensidade muito forte; " if forte else "") + _motivo_mom(mom, "Over"))
                    + [(f"🧮 {'Nossa conta junto com a odd da casa' if novas else 'Pela nossa conta'}: chance {p:.0%}, odd mínima {(1 + minimo) / p:.2f}. Aposta reduzida", False)])
        _criterio([al], bool(lado and not igual and atras in (None, lado)))
        _contexto_over(*al, casa, fora, atras, lado, igual)
        out.append(al)
        avisados.append(chave)
    return out


def odd_de_entrada(p, minimo=.03, margem=1.08):
    """A menor odd em que a nossa chance, junto com a da casa, dá `minimo` de valor, se a casa cobra 8% de margem (a da Unibet nos over limites)."""
    o = 1.01
    while o < 9:
        if odd_propria.mista(p, o, 1 / max(.02, margem - 1 / o)) * o - 1 >= minimo:
            return round(o, 2)
        o += .01
    return 9.0


def _minima_fav(cfg, mom, atras, lado, igual, gc, gf):
    """Odd mínima fixa do over limite do 2º tempo com o favorito perdendo (usuário, 02/01/2027: 1,61 e, no mesmo dia, 1,70), no lugar da que sobe por minuto; None nos outros jogos.
    Em 725 jogos, odd real (nba-calibragem/qual_odd.py): a 1,70, bet365 52 ap +1,3 un, Unibet 66 +4,7, Pinnacle 75 +7,7; a 1,61, -0,8, +1,2 e +5,6. Nos outros jogos a 1,61 fixa
    perderia 23 a 30 un, e por isso ficam com a de antes."""
    return cfg.get("limite_fav_odd_minima") if favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf) else None


def _ajuste_fav(cfg, liga, lado, igual, atras, gc, gf):
    """(gols do campeonato, folga da mínima) do over limite do 2º tempo (usuário, 02/01/2027, depois de Liverpool 1x1 e Arsenal 1x0: "tinha que alertar os dois jogos";
    "cada campeonato a odd tem um valor"). Favorito ganhando: a mínima usa os gols do campeonato. Favorito empatando: isso e folga de 22%. Perdendo (mínima fixa) e
    sem favorito: como antes. Em jogos com odd real (nba-calibragem/arsenal.py; bet365/Unibet/Pinnacle): ganhando 20/11/41 ap, -3,0/+0,8/-1,0 un (antes 13/7/30,
    -0,8/-0,5/-3,0); empatando 43/42/59 ap, +0,3/+2,5/+2,0 (antes 8/4/13, -3,1/-0,6/-2,6): perto do empate, lucro não provado."""
    folga = cfg.get("janela_folga", 0.12)
    if not cfg.get("limite_fav_liga", False) or not lado or igual or atras == lado:
        return 1, folga
    return gols_da_liga(cfg, liga), cfg.get("limite_fav_empate_folga", folga) if gc == gf else folga


def _janela_limite(cfg, d, fav, avisados, saida=None):
    """Aviso de JANELA de over limite (aprovado pelo usuário em 28/12/2026: é o mercado preferido dele, e a odd de valor quase não aparece na hora).
    O jogo está na faixa (15-33' ou 70-80') com pressão ou contexto: sai a odd mínima, sem valor confirmado; a pessoa espera o preço. Só no modelo de 30/12.
    AVISO DESLIGADO em 29/12/2026 (janela_limite: false; usuário: "não quero aviso e alerta, sem poluição").
    2º TEMPO, a entrada principal dele, vira ALERTA ÚNICO em `saida` (over_limite_metodo; usuário, 29/12/2026: "não precisa chegar na odd justa, apenas
    respeitar o método e o que foi estabelecido ontem"): mesmos critérios e a mesma folga de 12%, com a odd lida, até 0,5% da banca. Na odd real
    (janela_filtro.py, 831 jogos): Unibet 11 ap +0,4 un, bet365 30 ap -5,7, Pinnacle 71 ap -6,5: lucro não provado, dito a ele.
    Um por jogo e tempo, em planilha própria (sem_preco.py). Precisa de pressão comum (4+ chutes ou 2+ no gol) ou do favorito perdendo.
    FILTRO (pedido do usuário, 28/12/2026: "muita exposição de capital, mas não perder oportunidades"): só avisa quando a odd lida está a até 12% da mínima
    (janela_folga); longe disso não há oportunidade, e o jogo é olhado de novo a cada volta. Medido na Unibet (backtest/janela_filtro.py, 831 jogos): de 928
    avisos para 72, sem perder nenhuma vez em que a odd chegou. Quem entrasse já no aviso, sem esperar a odd, perderia 10 a 14%. Sem odd na fonte, não
    avisa (futebol_sem_odd). Capital: até 0,5% por janela e 6 janelas em 45 min (janela_max_abertas; eram 4 até 02/01/2027); daí em diante, só anota."""
    n = 0
    aviso, metodo = cfg.get("janela_limite", True), cfg.get("over_limite_metodo", False) and saida is not None
    if not coletor._novas() or not (aviso or metodo):
        return n
    abertas = None
    for e in d.get("events", []):
        ev, live = e.get("event", {}), e.get("liveData") or {}
        liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
        minuto, casa, fora = relogio.get("minute"), ev.get("homeName"), ev.get("awayName")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        if not liga or minuto is None or relogio.get("running") is False or abs(gc - gf) > 2:
            continue
        t1 = str(relogio.get("periodId", "")).upper() == "FIRST_HALF"
        if not aviso and (t1 or not metodo):
            continue
        if t1 and cfg.get("limite_1t_minuto_min", 15) <= minuto <= cfg.get("limite_1t_minuto_max", 33):
            merc, chave = "gols_1t", f"{ev.get('id')}|gols_1t|Over|{gc}-{gf}"
        elif not t1 and cfg.get("quente_minuto_max", 70) <= minuto <= cfg.get("limite_minuto_max", 80):
            merc, chave = "totals", f"{ev.get('id')}|gols|Over|{gc}-{gf}"
        else:
            continue
        marca, pre = f"{ev['id']}|janela|{merc}", _odds_pre(fav, casa, fora)
        o25, mom = (pre or {}).get("over25"), momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
        if marca in avisados or chave in avisados or (t1 and f"{ev['id']}|qualidade_1t" in avisados) or not mom or mom["verm_c"] or mom["verm_f"] or not o25 or not 0 < o25 < 1:
            continue
        sk = SPORT.get(liga, "")
        lado, _, igual = lado_favorito(cfg, pre, gc, gf, sk, casa, fora)
        atras = "casa" if gc < gf else "fora" if gf < gc else None
        forte, comum = intensidade_forte(cfg, mom), momento_ok(mom, "gols", "Over")
        if not forte and not comum and not favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf):
            continue
        linha = gc + gf + 0.5
        fator, folga = (1, cfg.get("janela_folga", 0.12)) if t1 or not metodo else _ajuste_fav(cfg, liga, lado, igual, atras, gc, gf)
        chance = lambda m: favorito_atras_preco(cfg, chance_1t(m, o25) if t1 else chance_mais(1, m, o25, fator=fator), atras, lado, igual)
        p = chance(minuto)
        minima = max(cfg.get("aovivo_odd_minima", 1.5), odd_de_entrada(p, cfg.get("odd_propria_ev", 0.03)))
        reg = _linha(cfg, e, liga, "Over limite", merc, f"Over {linha:g}", minima, p, 0.03, minuto, gc, gf, mom)
        for k in ("odd", "ev", "stake", "stake_pct"):
            reg.pop(k, None)               # não há aposta: só a chance e a odd mínima
        extra = []
        _contexto_over(reg, extra, casa, fora, atras, lado, igual)
        camp = prioridade.campeonato_over(reg)
        agora = (kambi_totais_ao_vivo(ev["id"]).get("gols_1t" if t1 else "gols") or {}).get(linha) or {}
        lida = agora.get("Over", 0)
        fixa = None if t1 or not metodo else _minima_fav(cfg, mom, atras, lado, igual, gc, gf)
        if lida and not (fixa or minima * (1 - folga)) <= lida <= minima * (1 + folga):
            continue                       # longe da mínima (ou alta demais: preço velho); olha de novo na próxima volta
        if not lida and not (cfg.get("futebol_sem_odd", False) and (reg.get("contexto_over") == 1 or (forte and camp))):
            continue                       # sem odd da casa não há alerta (usuário, 29/12/2026); se ela chegar, sai na próxima volta
        if abertas is None:
            abertas = bot.ler_planilha() + _ler(PLAN_AV, [])
        if bot.contra_aberta(reg, abertas) or bot.over15_antes(reg, abertas):
            continue
        if camp:
            reg["campeonato_over"] = camp
            extra.append((f"🔥 Campeonato de muitos gols nesta faixa ({camp}º da lista)", False))
        if metodo and not t1:
            al = _limite_metodo(cfg, e, liga, casa, fora, gc, gf, minuto, mom, p, agora, fixa or minima * (1 - folga), reg, extra, avisados)
            if al:
                _criterio([al], bool(lado and not igual and atras in (None, lado)))
                avisados += [marca, chave]     # um por jogo no 2º tempo, e o alerta com valor não repete a mesma aposta
                saida.append(al)
            continue
        limite = datetime.now(timezone.utc) - timedelta(minutes=45)
        abertas_j = sum((x.get("tipo") == reg["tipo"] or x.get("aviso_canto")) and x["resultado"] == "pendente" and datetime.fromisoformat(x["detectada"]) >= limite for x in sem_preco.ler())
        cheio, pct = abertas_j >= cfg.get("janela_max_abertas", 4), cfg.get("sem_pinnacle_aposta_pct", 0.005)
        reg.update(prob=round(p, 4), odd_minima=minima, over25_pre=o25, odd_lida=lida or None, capital_cheio=cheio)
        capital = (f"🔒 Já são {abertas_j} avisos abertos: só acompanhe este, sem pôr mais capital" if cheio
                   else f"💰 Se a odd chegar: no máximo {cfg['banca'] * pct / cfg.get('unidade', 100):.2g} un = R$ {cfg['banca'] * pct:.0f}")
        depois = minuto + 5
        mais = f" Aos {depois}', só com {max(cfg.get('aovivo_odd_minima', 1.5), odd_de_entrada(chance(depois), cfg.get('odd_propria_ev', 0.03))):.2f}+." if depois <= (33 if t1 else 80) else ""
        avisados.append(marca)
        n += bool(sem_preco.enviar(cfg, reg, [("", False), (f"⏱️ Over limite do {'1º' if t1 else '2º'} tempo · {bot.com_bandeira(liga, sk)}", True), (f"{casa} {gc}x{gf} {fora} · {minuto}'", False),
                  (f"➡️ Over {linha:g} gols{' SÓ NO 1º TEMPO' if t1 else ''}: entre só com odd {minima:.2f} ou maior", True),
                  (f"🧮 Nossa chance: {p:.0%} (odd justa {1 / p:.2f}).{mais}" + (f" Odd lida agora: {lida:.2f}." if lida else " Sem odd na fonte: confira na sua casa."), False),
                  (f"📌 {_motivo_mom(mom, 'Over')}", False), *extra, (capital, False), ("⚠️ Abaixo da odd mínima, não entre: é aviso, não é aposta recomendada", False)], push=3))
    return n


FAV_1X2 = "favorito perdendo: vitória ou empate (teste silencioso)"
_FAV_LIDO = {}     # (jogo, placar) -> [relógio da última consulta à Pinnacle, quantas]


def _fav_perdendo(cfg, d, fav, avisados):
    """TESTE SILENCIOSO (usuário, 02/01/2027, depois de Liverpool x Coventry): vitória ou empate do favorito que perde por 1 ou 2, dos 10 aos 75', sem expulsão.
    Odd da casa (API-Football, só a resposta que as regras já leram) contra a Pinnacle de agora (PinnRadar). NUNCA ALERTA: com 3 a 15% de valor vai para as quase
    entradas; toda leitura vai para o repositório privado (fav_1x2). Em 124 jogos não houve lucro provado (backtest/favorito_perdendo_1x2.py).
    Cota: 3 consultas por jogo e placar, com 8 minutos entre elas, e para em pinnradar.TETO_FAV. Desligar: "fav_1x2_teste": false."""
    if not cfg.get("fav_1x2_teste", False) or not coletor._novas():
        return
    for e in d.get("events", []):
        try:
            ev, live = e.get("event", {}), e.get("liveData") or {}
            liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
            minuto = relogio.get("minute")
            if not liga or minuto is None or relogio.get("running") is False or not cfg.get("aovivo_minuto_min", 10) <= minuto <= cfg.get("aovivo_minuto_max", 75):
                continue
            gc, gf, casa, fora = int(placar.get("home")), int(placar.get("away")), ev.get("homeName"), ev.get("awayName")
            atras, pre = "casa" if gc < gf else "fora" if gf < gc else None, _odds_pre(fav, casa, fora)
            if not atras or not pre:
                continue
            mom = momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
            lado, odd_pre, igual = lado_favorito(cfg, pre, gc, gf, SPORT.get(liga, ""), casa, fora)
            k, agora = (ev["id"], gc, gf), time.monotonic()
            antes = _FAV_LIDO.get(k) or [-1e9, 0]
            if not favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf) or antes[1] >= 3 or agora - antes[0] < 480:
                continue
            odds = coletor._novas().resultado_guardado(ev["id"], gol_odd.VALE)
            if not odds:
                continue
            _FAV_LIDO[k] = [agora, antes[1] + 1]
            time_, s = (casa, "home") if lado == "casa" else (fora, "away")
            justa = pinnradar.resultado_vivo({"casa_time": casa, "fora_time": fora, "inicio": ev["start"], "mercado": "h2h", "placar_alerta": f"{gc} x {gf}"})
            pressao, ruim = momento_ok(mom, "favorito", None, lado), isinstance(justa, str)
            gol_odd.gravar({"id": ev["id"], "liga": SPORT.get(liga, ""), "jogo": f"{casa} x {fora}", "min": minuto, "placar": [gc, gf], "favorito": lado, "odd_pre": odd_pre, "odds": odds,
                            "pinnacle": None if ruim else {x: round(v, 4) for x, v in justa.items()}, "motivo": justa if ruim else None, "pressao": bool(pressao)}, pasta="fav_1x2")
            if ruim:
                continue
            for x, sel in ((s, time_), ("draw", "Draw")):
                valor = justa[x] * odds[x] - 1
                if cfg.get("aovivo_ev_minimo", 0.03) <= valor <= cfg.get("ev_maximo", 0.15) and odds[x] >= cfg.get("aovivo_odd_minima", 1.5):
                    reg = _linha(cfg, e, liga, "Favorito perdendo", "h2h", sel, odds[x], justa[x], valor, minuto, gc, gf, mom)
                    quase(avisados, f"{ev['id']}|fav1x2|{x}|{gc}-{gf}", dict(reg, com_pressao=bool(pressao)), FAV_1X2)
        except Exception as ex:             # um teste nunca derruba os alertas
            print(f"favorito perdendo (teste): {type(ex).__name__}", flush=True)


def _anotar_frente(cfg, ev, liga, minuto, gc, gf, fav, avisados):
    """Odd de mais 2 gols dos 46 aos 65' (over à frente) e o que segurou o alerta (ok do usuário, 02/01/2027, depois de Brighton x United). Nenhuma consulta nova:
    só a odd que as regras ou outra anotação já leram há até 60 s; sem ela, grava o motivo sem a odd."""
    casa, fora, gols = ev.get("homeName"), ev.get("awayName"), gc + gf
    o25, mom = (_odds_pre(fav, casa, fora) or {}).get("over25"), momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
    o25 = o25 if o25 and 0 < o25 < 1 else None
    try:
        linhas = (_K_VOLTA.get(ev["id"]) or _totais_da_resposta(coletor._novas().gols_guardados(ev["id"], gol_odd.VALE, pedir=False)))["gols"]
    except coletor.EmDescanso:
        linhas = {}
    agora, fator = linhas.get(gols + 1.5) or {}, gols_da_liga(cfg, liga)
    odd, under = (agora["Over"], agora["Under"]) if len(agora) == 2 else (None, None)
    conta = {}
    for nome, f in (("", fator), ("_sem_liga", 1)):
        p = chance_mais(2, minuto, o25, fator=f) if o25 else None
        conta["chance" + nome] = round(p, 4) if p else None
        conta["valor" + nome] = round(odd_propria.mista(p, odd, under) * odd - 1, 4) if p and odd else None
    louco = gols_recentes(ev["id"], minuto, gols) >= cfg.get("loucura_gols_15", 2)
    pressao = bool(mom and (momento_ok(mom, "gols", "Over") or louco or (gols >= 3 and intensidade_forte(cfg, mom))))
    gol_odd.gravar({"id": ev["id"], "liga": SPORT.get(liga, ""), "jogo": f"{casa} x {fora}", "min": minuto, "placar": [gc, gf], "linha": gols + 1.5, "odd": odd, "under": under,
                    "linhas": {f"{l:g}": [x.get("Over"), x.get("Under")] for l, x in sorted(linhas.items())}, **conta, "gols_liga": fator, "pressao": _pressao(mom),
                    "minutos": mom["minutos"] if mom else None, "louco": louco,
                    "motivo": gol_odd.motivo_frente(f"{ev['id']}|gols|Over|{gc}-{gf}" in avisados, gc, gf, mom, o25, pressao, odd, conta["valor"], conta["valor_sem_liga"], cfg.get("odd_propria_ev", 0.03),
                                                    cfg.get("ev_maximo", 0.15), cfg.get("aovivo_odd_minima", 1.5), cfg.get("odd_maxima", 3.5))}, pasta="gols_46_65")


def _anotar_gols(cfg, d, fav, avisados):
    """Odd de mais um gol dos 70 aos 80' (e de mais 2 dos 46 aos 65', _anotar_frente) e o que segurou o alerta (gol_odd.py). Só anota, depois das regras: não mexe em _K_VOLTA nem em avisados."""
    if not coletor._novas() or not gol_odd.ligada():
        return
    for e in d.get("events", []):
        try:
            ev, live = e.get("event", {}), e.get("liveData") or {}
            liga, relogio, placar = _liga_de(ev), live.get("matchClock") or {}, live.get("score") or {}
            minuto = relogio.get("minute")
            if (not liga or minuto is None or relogio.get("running") is False or str(relogio.get("periodId", "")).upper() == "FIRST_HALF"):
                continue
            if cfg.get("over15_espera_ate", 46) <= minuto <= cfg.get("over15_minuto_max", 65):
                _anotar_frente(cfg, ev, liga, minuto, int(placar.get("home")), int(placar.get("away")), fav, avisados)
            if (not cfg.get("quente_minuto_max", 70) <= minuto <= cfg.get("limite_minuto_max", 80)):
                continue
            gc, gf, casa, fora = int(placar.get("home")), int(placar.get("away")), ev.get("homeName"), ev.get("awayName")
            pre, mom = _odds_pre(fav, casa, fora), momento(ev["id"], cfg.get("aovivo_momento_minutos", 10))
            o25 = (pre or {}).get("over25")
            o25 = o25 if o25 and 0 < o25 < 1 else None
            lado, _, igual = lado_favorito(cfg, pre, gc, gf, SPORT.get(liga, ""), casa, fora) if pre else (None, None, False)
            atras = "casa" if gc < gf else "fora" if gf < gc else None
            fator, folga = _ajuste_fav(cfg, liga, lado, igual, atras, gc, gf)
            p, piso = favorito_atras_preco(cfg, chance_mais(1, minuto, o25, fator=fator), atras, lado, igual) if o25 else None, cfg.get("aovivo_odd_minima", 1.5)
            minima = max(piso, odd_de_entrada(p, cfg.get("odd_propria_ev", 0.03))) if p else None
            fixa = _minima_fav(cfg, mom, atras, lado, igual, gc, gf)
            menor = (fixa or round(max(piso, minima * (1 - folga)), 3)) if minima else None
            try:
                gols = (_K_VOLTA.get(ev["id"]) or _totais_da_resposta(coletor._novas().gols_guardados(ev["id"], gol_odd.VALE)))["gols"]
            except coletor.EmDescanso:
                gols = {}
            agora = gols.get(gc + gf + 0.5) or {}
            odd = agora.get("Over") if len(agora) == 2 else None
            alertou = f"{ev['id']}|janela|totals" in avisados or f"{ev['id']}|gols|Over|{gc}-{gf}" in avisados
            pressao = bool(mom and (intensidade_forte(cfg, mom) or momento_ok(mom, "gols", "Over")))
            gol_odd.gravar({"id": ev["id"], "liga": SPORT.get(liga, ""), "jogo": f"{casa} x {fora}", "min": minuto, "placar": [gc, gf], "linha": gc + gf + 0.5,
                            "odd": odd, "under": agora.get("Under"), "linhas": {f"{l:g}": [x.get("Over"), x.get("Under")] for l, x in sorted(gols.items())},
                            "chance": round(p, 4) if p else None, "gols_liga": gols_da_liga(cfg, liga), "minima": minima, "menor": menor,
                            "pressao": _pressao(mom), "minutos": mom["minutos"] if mom else None, "favorito_atras": bool(atras and atras == lado and not igual),
                            "motivo": gol_odd.motivo(alertou, abs(gc - gf), mom, o25, pressao, favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf), odd, minima, folga,
                                                     piso, cfg.get("odd_maxima", 3.5), fixa)})
        except Exception as ex:  # sem detalhes: o log é público, e a anotação nunca derruba o monitor
            print(f"anotação da odd de gol: {type(ex).__name__}", flush=True)


def _limite_metodo(cfg, e, liga, casa, fora, gc, gf, minuto, mom, propria, agora, menor, base, extra, avisados):
    """O alerta do over limite do 2º tempo pelo método (ver _janela_limite): (linha da planilha, mensagem) ou None se a odd não serve."""
    odd, menor = agora.get("Over", 0), max(cfg.get("aovivo_odd_minima", 1.5), menor)
    if len(agora) != 2 or not menor <= odd <= cfg.get("odd_maxima", 3.5):
        return None
    p, linha, pct = odd_propria.mista(propria, odd, agora["Under"]), gc + gf + 0.5, cfg.get("sem_pinnacle_aposta_pct", 0.005)
    valor = p * odd - 1
    if valor > cfg.get("ev_maximo", 0.15):
        return None                        # alta demais: preço velho
    reg = _linha(cfg, e, liga, "Gols", "totals", f"Over {linha:g}", odd, p, valor, minuto, gc, gf, mom)
    desde = datetime.now(timezone.utc) - timedelta(minutes=45)
    abertos = sum(bool(x.get("limite_metodo")) and x["resultado"] == "pendente" and datetime.fromisoformat(x["detectada"]) >= desde for x in _ler(PLAN_AV, []))
    reg.update({k: base[k] for k in ("contexto_over", "campeonato_over") if k in base}, stake=round(cfg["banca"] * pct, 2), stake_pct=pct,
               limite_metodo=True, idade_justa=None, sem_pinnacle=True, ev_pinnacle=None, chance_propria=round(propria, 4))
    if abertos >= cfg.get("janela_max_abertas", 4):   # não dispara "só acompanhe" (usuário, 29/12/2026): só anota; se abrir vaga, ainda pode sair
        quase(avisados, f"{e['event']['id']}|limite_metodo|{gc}-{gf}", reg, f"over limite do 2º tempo: já havia {cfg.get('janela_max_abertas', 4)} abertos em 45 min")
        return None
    k = revisao.rever(_ler(PLAN_AV, []), "limite_metodo", "Over limite do 2º tempo")
    if k:
        reg["limite_metodo_revisto"] = k
    capital = f"EV {valor * 100:.1f}% · {pct * 100:.1f}% da banca = R$ {reg['stake']:.0f}"
    return reg, [("", False), (f"🔴 ⏱️ Over limite do 2º tempo · {bot.com_bandeira(liga, reg['sport_key'])}", True), (f"{casa} {gc}x{gf} {fora} · {minuto}'", False),
                 (f"➡️ Over {linha:g} gols @ {odd:.2f} · mín {menor:.2f}", True), (capital, False), (f"📌 {_motivo_mom(mom, 'Over')}", False), *extra]


def _limite_pressao(cfg, e, liga, casa, fora, gc, gf, minuto, mom, avisados, fav=None):
    """TESTE SILENCIOSO (pedido do usuário, 26/12/2026): over limite dos 70 aos 80' só pela nossa conta e pela pressão, sem a Pinnacle.
    Não alerta nem gasta: vai para as quase entradas, para comparar com os que a Pinnacle confirma."""
    ev, ch = e["event"], _soma(mom, "chutes") if mom else None
    k = f"{ev['id']}|limite_pressao|{gc}-{gf}"
    if (not cfg.get("limite_pressao_teste", True) or not 70 <= minuto <= 80 or abs(gc - gf) > 1 or (ch or 0) < 4 or mom["verm_c"] or mom["verm_f"] or f"q|{k}" in avisados):
        return
    o = kambi_totais_ao_vivo(ev["id"])["gols"].get(gc + gf + 0.5) or {}
    odd = o.get("Over", 0)
    if len(o) != 2 or not cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5):
        return
    p = chance_over(1, minuto, perfil_times(liga, casa, fora), 0, ch, _reacao(cfg, fav, SPORT.get(liga, ""), casa, fora, gc, gf))
    if p * odd - 1 < cfg.get("aovivo_ev_minimo", 0.03):
        return
    linha = _linha(cfg, e, liga, "Over limite", "totals", f"Over {gc + gf + 0.5:g}", odd, p, p * odd - 1, minuto, gc, gf, mom)
    if not bot.over15_antes(linha, bot.ler_planilha() + _ler(PLAN_AV, [])):
        quase(avisados, k, linha, "over limite pela pressão, sem Pinnacle (teste)")


def _escanteio_time(cfg, e, liga, casa, fora, gc, gf, minuto, mom, avisados, fav=None):
    """Over de escanteios de quem perde por 1 ou 2, ou do favorito empatando (escanteio_time.py). Aposta de até 1% com contexto (é o favorito, ou o
    jogo vale título, copas ou rebaixamento); sem contexto ou no empate, até 0,5%. Um alerta em cada tempo e nunca a mesma linha duas vezes: o do 1º
    tempo não impede outro no 2º (pedidos do usuário, 26/12/2026)."""
    ev = e["event"]
    base = f"{ev['id']}|escanteios_time"
    chave = base + ("|2t" if minuto >= 45 else "")
    if not cfg.get("escanteio_time", True) or abs(gc - gf) > 2 or not 20 <= minuto <= 80 or chave in avisados:
        return []
    m_foto, st = (HIST.get(ev["id"]) or [(None, {})])[-1]
    if m_foto is None or abs(m_foto - minuto) > 1:
        return []
    verm = {"casa": st.get("verm_c") or 0, "fora": st.get("verm_f") or 0}
    sk = SPORT.get(liga, "")
    lado_fav, odd_fav = _odd_pre(fav, casa, fora)
    atras = "casa" if gc < gf else "fora" if gf < gc else None
    if not lado_fav or odd_fav > favorito_max(cfg, atras == lado_fav):
        lado_fav = None
    ref = atras or lado_fav
    # adversário com um ou mais jogadores a menos e o favorito empatando ou perdendo: anota e, dos 65' em diante, alerta se passar em todos os critérios (pedidos do usuário, 27 e 28/12/2026). Em 21
    # jogos antigos os escanteios do favorito ficaram 35% (±43) acima do normal: poucos para virar regra. Qualquer outra expulsão fica de fora
    a_mais = verm["fora" if lado_fav == "casa" else "casa"] - verm[lado_fav] if lado_fav and lado_fav == ref else 0
    de = cfg.get("escanteio_a_mais_minuto")  # sem este número, nunca alerta
    pode, anotado = bool(a_mais > 0 and de and minuto >= de), f"q|{chave}|a_mais" in avisados
    if any(verm.values()) and (a_mais <= 0 or anotado and not pode):
        return []
    if not ref:
        return []  # empate sem favorito
    if a_mais <= 0 and cfg.get("escanteio_time_so_a_mais", False):
        return []  # a sombra dos escanteios de um time acabou; fica só o favorito com jogador a mais (pedido do usuário, 28/12/2026)
    f = escanteio_time.forca(__import__("analista").ESPN.get(sk), casa, fora, ref)
    if f is None:
        return []
    cfg = dict(cfg, aovivo_ev_minimo=cfg.get("escanteio_time_ev_minimo", 0.08), aovivo_aposta_maxima_pct=cfg.get("escanteio_time_aposta_maxima_pct", 0.01))
    if a_mais > 0 and not pode:
        cfg = dict(cfg, escanteio_time_ev_minimo=0)  # guarda também o que pagaria só o normal: o valor fica anotado para comparar
    linhas, boas = kambi_totais_ao_vivo(ev["id"]).get("escanteios_time", {}), []
    for ganha in (False, True) if atras and cfg.get("escanteio_time_quem_ganha", False) else (False,):
        lado = ref if not ganha else "fora" if atras == "casa" else "casa"
        x, y, time_ = ("c", "f", casa) if lado == "casa" else ("f", "c", fora)
        batidos, atq = st.get(f"cantos_{x}"), escanteio_time.ataque((mom or {}).get(f"chutes_{x}"), (mom or {}).get(f"chutes_{y}"))
        if batidos is None or (ganha and atq != 1):
            continue  # quem ganha só entra se for ele que está propondo o jogo
        no_jogo, odd_dele = st.get(f"chutes_{x}"), (_odds_pre(fav, casa, fora) or {}).get(f"odd_{lado}")
        poucos = minuto >= 46 and no_jogo is not None and no_jogo / minuto * 10 < 1
        c3 = dict(cfg, escanteio_time_desconto_perde=cfg.get("escanteio_time_desconto_perde", 0.05) + cfg.get("escanteio_time_desconto_poucos_chutes", 0.03)) if poucos else cfg
        m = escanteio_time.avaliar(c3, linhas.get(time_) or {}, int(batidos), minuto, -f if ganha else f, lado == "casa", atq, ganha, not atras, odd_dele)
        if pode and not m and not anotado:  # não paga o mínimo para alertar: fica a anotação de estudo
            m = escanteio_time.avaliar(dict(c3, escanteio_time_ev_minimo=0), linhas.get(time_) or {}, int(batidos), minuto, -f if ganha else f, lado == "casa", atq, ganha, not atras, odd_dele)
            m = m and (*m[:4], m[4] or "valor abaixo do mínimo")
        if not m:
            continue
        linha, odd, evp, p, motivo = m
        repetida = f"{base}|{time_} {linha:g}"
        if repetida in avisados:
            continue
        nec = contexto.necessidade(sk, time_)
        if not motivo and not ganha:
            motivo = "favorito empatando" if not atras and not cfg.get("escanteio_time_empate", True) else None
        if not motivo and None in ((mom or {}).get("chutes_c"), (mom or {}).get("chutes_f")):
            motivo = "sem as stats dos últimos minutos"  # ex.: monitor recém-reiniciado (Hull x Liverpool, 26/12/2026): não alerta no escuro
        disputa = escanteio_time.disputa(sk, nec)
        cheia = evp >= cfg.get("escanteio_time_ev_cheio", 0.08) and p >= cfg.get("escanteio_time_chance_min", 0.55) and bool(atras) and (lado == lado_fav or disputa)
        # valor de 5 a 8% é do tamanho do erro da conta: metade da aposta (pedido do usuário, 26/12/2026); chance abaixo de 55% também (27/12/2026)
        c2 = dict(cfg, aovivo_aposta_maxima_pct=cfg.get("escanteio_time_aposta_baixa_pct", 0.005)) if not cheia else cfg
        reg = _linha(c2, e, liga, escanteio_time.TIPO, "escanteios_time", f"{time_} Over {linha:g}", odd, p, evp, minuto, gc, gf, mom)
        reg.update(cantos_alerta=int(batidos), forca=round(-f if ganha else f, 2), time_ganha=ganha, ataque=atq, favorito=lado == lado_fav, disputa=disputa, odd_pre=odd_fav, odd_time=odd_dele, chutes_jogo=no_jogo, necessidade=(nec or {}).get("txt"))
        if a_mais > 0:
            reg["jogadores_a_mais"] = a_mais
        if a_mais > 0 and (ganha or motivo or not pode):
            if not ganha and not anotado:
                quase(avisados, f"{chave}|a_mais", dict(reg, jogadores_a_mais=a_mais, motivo_regra=motivo), escanteio_time.FILTRO_A_MAIS)
            continue
        if motivo:
            quase(avisados, f"{chave}|{'ganha|' if ganha else ''}{motivo}", reg, f"escanteios do time: {motivo}")
            continue
        quem = "super favorito" if odd_fav and odd_fav <= cfg.get("aovivo_super_max", 1.50) else "favorito"
        porque = "está ganhando e segue atacando sozinho" if ganha else (f"é o {quem} (odd {odd_fav:.2f} antes do jogo) e está " if lado == lado_fav else "está ") + ("perdendo" if atras else "empatando")
        porque += f", com {a_mais} jogador{'es' if a_mais > 1 else ''} a mais" if a_mais > 0 else ""
        boas.append((evp, repetida, (reg, _msg(c2, "🚩 Escanteios do time", liga, casa, gc, gf, fora, minuto, f"{time_} Over {linha:g} escanteios", odd, p, evp,
                                               f"{time_} {porque}; {batidos:g} até agora; chance {p:.0%} (conta própria, sem a Pinnacle)" + (f"; {nec['txt']}" if nec else "")))))
    if not boas:
        return []
    _, repetida, alerta = max(boas, key=lambda b: b[0])
    avisados += [chave, repetida]
    if cfg.get("escanteio_time_sombra", True) and not pode:  # modo sombra até 04/01/2027 (pedido do usuário, 26/12/2026): passou na regra, só anota
        quase(avisados, repetida + "|sombra", alerta[0], escanteio_time.FILTRO_SOMBRA)
        return []
    return [alerta]


def _vale_consulta(cfg, e, liga, casa, fora, gc, gf, minuto, mom, fav=None):
    """Plano grátis: este jogo merece 1 crédito da The Odds API agora? (pedido do usuário, 26/12/2026)
    "intervalo" = só para Over 1.5, hoje dos 46 aos 54'; "quente" = perto dos 60', quando a odd do Over já subiu;
    "limite" = dos 70 aos 80', só mais um gol; None = não gasta.
    Quem escolhe é a conta: chance_over x odd da Unibet. Fora dela, só o que as regras de alerta já barrariam (seria crédito perdido).
    Só decide o gasto: quem decide a aposta são as regras de sempre, com o preço da Pinnacle."""
    clock = (e.get("liveData") or {}).get("matchClock") or {}
    pid = str(clock.get("periodId", "")).upper()
    intervalo = pid in ("HALF_TIME", "HALFTIME", "PAUSE") or (pid == "FIRST_HALF" and minuto >= 45 and clock.get("running") is False)
    cedo = not intervalo and cfg.get("over15_espera_ate", 46) <= minuto < cfg.get("quente_minuto_min", 55) and gc + gf <= 1  # só o Over 1.5, com a cota que era do intervalo
    if not intervalo and not cedo and not cfg.get("quente_minuto_min", 55) <= minuto <= cfg.get("limite_minuto_max", 80):
        return None
    limite = not intervalo and minuto > cfg.get("quente_minuto_max", 70)  # daí em diante só o over limite (mais um gol): odd justa de ~1.73 aos 70' a ~2.33 aos 80'
    if abs(gc - gf) > 2 or (intervalo and gc + gf > 1):
        return None  # decidido, ou o Over 1.5 já bateu
    st = (HIST.get(e["event"]["id"]) or [(0, {})])[-1][1]
    atras = "casa" if gc < gf else "fora" if gf < gc else None
    anima = intervalo or momento_ok(mom, "gols", "Over") or trocacao_ok(mom) or (atras and (jogo_aberto_ok(mom, atras) or ganha_ataca(mom, atras)))
    if not anima and atras:
        lado, _, igual = lado_favorito(cfg, _odds_pre(fav, casa, fora), gc, gf, SPORT.get(liga, ""), casa, fora)
        anima = favorito_atras_ok(cfg, mom, atras, lado, igual, gc, gf)
    leve = not atras and minuto <= cfg.get("trocacao_minuto_max", 70) and trocacao_leve(mom)  # só vale com times ofensivos ou contexto, conferido abaixo
    if st.get("verm_c") or st.get("verm_f") or not (anima or leve):
        return None
    sk = SPORT.get(liga, "")
    precisa = {l for l, n in (("casa", contexto.necessidade(sk, casa)), ("fora", contexto.necessidade(sk, fora))) if n and n["precisa"]}
    perf = perfil_times(liga, casa, fora)
    if not anima and not ((perf and perf["cenario"]) or precisa or lado_favorito(cfg, _odds_pre(fav, casa, fora), gc, gf, sk, casa, fora)[0]):
        return None
    reage = False
    if atras:  # mesma conta de checar(): quem perde precisa, era o favorito ou costuma reagir
        era = lado_favorito(cfg, _odds_pre(fav, casa, fora), gc, gf, sk, casa, fora)[0] == atras
        reage = bool(atras in precisa or era or (abs(gc - gf) == 1 and futebol_perfil.reacao(__import__("analista").ESPN.get(sk), casa if atras == "casa" else fora, atras)[0]))
    if intervalo and (trava_over15(cfg, 45, gc + gf, None, 0) or not ((perf and perf["over"]) or reage)):
        return None
    try:
        gols = kambi_totais_ao_vivo(e["event"]["id"])["gols"]  # fica guardada para esta volta: a mesma leitura serve às regras
    except Exception:
        return None
    if intervalo:
        # 0 x 0 no intervalo: nem times nem campeonato separaram quem chega a 2 gols (47 a 49% em todas as faixas). Vale a chance que a
        # própria Unibet dá: perto de 50% ou mais, a Pinnacle confirma; abaixo disso o Over 1.5 não sairia (over15_chance_min)
        k = gols.get(1.5) or {}
        return "intervalo" if (len(k) == 2 and cfg.get("aovivo_odd_minima", 1.5) <= k["Over"] <= cfg.get("odd_maxima", 3.5)
                               and coletor._shin(k)["Over"] >= _over15_min(cfg, st) - 0.04) else None
    linhas = [l for l in gols if l % 1 == 0.5 and gc + gf < l <= gc + gf + (0.5 if limite else cfg.get("aovivo_over_max_gols", 1.5))]
    if 1.5 in linhas and trava_over15(cfg, minuto, gc + gf, (_odds_pre(fav, casa, fora) or {}).get("over25"), gols[1.5].get("Over", 0), no_gol_1t(e["event"]["id"])):
        linhas.remove(1.5)  # não alertaria: seria crédito perdido
    if cedo:
        linhas = [l for l in linhas if l == 1.5]
    ev = e["event"]
    mais1 = {"esporte": "Futebol", "mercado": "totals", "selecao": f"Over {gc + gf + 0.5:g}", "placar_alerta": f"{gc} x {gf}", "evento_id": f"k{ev['id']}",
             "jogo": f"{casa} x {fora}", "casa_time": casa, "fora_time": fora, "inicio": ev["start"], "sport_key": sk}
    if gc + gf + 0.5 in linhas and bot.over15_antes(mais1, bot.ler_planilha() + _ler(PLAN_AV, [])):
        linhas.remove(gc + gf + 0.5)  # já teve Over 1.5: o over limite não sairia
    bonus, reac = bool(precisa), _reacao(cfg, fav, sk, casa, fora, gc, gf)
    valor = max((chance_over(int(l + 0.5) - gc - gf, minuto, perf, bonus, _soma(mom, "chutes"), reac) * gols[l]["Over"] - 1 for l in linhas
                 if l in gols and cfg.get("aovivo_odd_minima", 1.5) <= gols[l].get("Over", 0) <= cfg.get("odd_maxima", 3.5)), default=-1)
    return ("limite" if limite else "intervalo" if cedo else "quente") if valor >= cfg.get("futebol_pago_ev_estimado", -0.03) else None


def chance_mais(gols, minuto, over25, chutes=None, ajuste=True, fator=1):
    """Chance de saírem mais `gols` até o fim, pela chance de Over 2.5 antes do jogo. Medida dos 20 aos 60' em 1.820 jogos com o minuto de cada gol
    e corrigida pelo nível de 3 temporadas fechadas (backtest/mais3_ao_vivo.py). Mais 3 com 65%+: previsto 60/51/40/29/18% aos 20/30/40/50/60',
    saiu 62/52/43/31/18%. Com até 3 chutes nos últimos 10 min saem 12% menos gols do que o esperado.
    ajuste (29/12/2026, backtest/precificacao_futebol.py correcao): a média de gols estava certa, mas 'sai mais 1' acontecia 1 ponto acima do dito nas 10
    temporadas. Aprendido em 33.233 jogos de 2017 a 2023: 3,4% a mais para 1 gol e 1,6% para 2. Em jogos não vistos, 2023 a 2026: dizia 77,7%, passa a dizer
    78,8%, saiu 78,9%. Junto com a odd da casa, errou menos nas 12 combinações de casa e minuto medidas.
    fator: gols a mais ou a menos do campeonato (GOLS_LIGA)."""
    mu = math.exp(-3.6988 + 1.0352 * math.log(97 - minuto) + 0.3746 * math.log(over25 / (1 - over25))) * (0.88 if chutes is not None and chutes <= 3 else 1)
    mu *= fator * ({1: 1.034, 2: 1.016}.get(gols, 1) if ajuste else 1)
    return 1 - sum(math.exp(-mu) * mu ** k / math.factorial(k) for k in range(gols))


def _mais3(cfg, e, liga, casa, fora, gc, gf, minuto, K, P, mom, over25, avisados):
    """Over de mais 3 gols com o jogo rolando, dos 20 aos 60' (pedido do usuário, 26/12/2026): exceção, só em jogo bom, com a menor aposta e
    quando a odd paga o risco nas DUAS contas (Pinnacle e chance_mais). Um por jogo; não gasta a vez dos outros alertas de gols.
    A odd pode passar de 3.50, até 6.00: a conta acertou também aí (odd justa 3.5 a 4.5: 25% x 26%; 4.5 a 6: 20% x 20%). Não há peso por
    campeonato: a diferença de gols no fim entre eles é a do acaso (backtest/gols_no_fim.py)."""
    eid = e["event"]["id"]
    chave, linha = f"{eid}|mais3", gc + gf + 2.5
    if (not cfg.get("mais3", True) or not over25 or not cfg.get("over_frente_min", 0.58) <= over25 < 0.95 or abs(gc - gf) > 2 or chave in avisados
            or not cfg.get("mais3_minuto_min", 20) <= minuto <= cfg.get("mais3_minuto_max", 60) or not mom or mom["verm_c"] or mom["verm_f"]):
        return []
    m = _melhor_over(dict(K, gols={l: x for l, x in K["gols"].items() if l == linha}), P, gc, gf, dict(cfg, aovivo_over_max_gols=2.5, odd_maxima=cfg.get("mais3_odd_maxima", 6.0)), cfg.get("aovivo_ev_minimo", 0.03))
    if not m:
        return []
    _, odd, evp, pj = m
    nossa, folga = chance_mais(3, minuto, over25, _soma(mom, "chutes")), cfg.get("over_frente_ev_3", 0.06)
    alta = odd > cfg.get("odd_maxima", 3.5)  # odd acima de 3.50: mais folga e metade da aposta
    folga = cfg.get("mais3_ev_alta", 0.10) if alta else folga
    c2 = dict(cfg, aovivo_aposta_maxima_pct=cfg.get("mais3_aposta_alta_pct", 0.0025) if alta else cfg.get("over_frente_aposta_pct_3", 0.005))
    reg = _linha(c2, e, liga, "Over à frente", "totals", f"Over {linha:g}", odd, pj, evp, minuto, gc, gf, mom)
    reg.update(over25_pre=over25, gols_a_frente=3, chance_propria=round(nossa, 4))
    if evp < folga or nossa * odd - 1 < folga:
        quase(avisados, f"{chave}|{gc}-{gf}", reg, "over à frente: mais 3 gols sem risco x retorno")
        return []
    avisados.append(chave)
    return [(reg, _msg(c2, "🎯 Over à frente", liga, casa, gc, gf, fora, minuto, f"Over {linha:g} gols", odd, pj, evp,
                       f"jogo bom para gols: {over25:.0%} de Over 2.5 antes do apito; faltam 3 gols, chance {nossa:.0%} pela nossa conta; aposta reduzida"))]


def _over_a_frente(cfg, K, P, gc, gf, over25, min15):
    """(linha, odd, ev, chance, gols que faltam, teto da aposta, motivo para só anotar ou None) do Over de mais 2 ou mais 3 gols no intervalo, só em jogo bom, ou None.
    Jogo bom = chance de Over 2.5 antes do apito. Em 52 mil jogos (backtest/over_a_frente.py), com 58 a 65% saem mais 2 gols em 53% e com
    65% ou mais em 62% (mais 3: 33%); o placar, a liga e os times não acrescentam nada a essa odd. A de mais 3 só entra com 65% ou mais e
    com a menor aposta. O valor contra a Pinnacle é obrigatório nas duas."""
    if not over25 or not cfg.get("over_frente", True) or abs(gc - gf) > 2:
        return None
    for gols, minimo, teto in ((2, cfg.get("over_frente_min", 0.58), cfg.get("over_frente_aposta_pct", 0.01)),
                               (3, cfg.get("over_frente_min_3", 0.65), cfg.get("over_frente_aposta_pct_3", 0.005))):
        if over25 < minimo:
            continue
        linha = gc + gf + gols - 0.5
        m = _melhor_over(dict(K, gols={l: x for l, x in K["gols"].items() if l == linha}), P, gc, gf, dict(cfg, aovivo_over_max_gols=2.5), cfg.get("intervalo_ev_minimo", 0.03))
        if m and not (linha == 1.5 and m[3] < min15):
            # a de mais 3 é exceção (pedido do usuário): valor folgado na Pinnacle E odd que paga a chance medida no histórico
            vale = gols == 2 or (m[2] >= cfg.get("over_frente_ev_3", 0.06) and chance_mais(3, 45, over25) * m[1] >= 1 + cfg.get("over_frente_ev_3", 0.06))
            return (*m, gols, teto, None if vale else "over à frente: mais 3 gols sem risco x retorno")
    return None


def _intervalo(cfg, e, liga, casa, fora, gc, gf, P, precisa, reage, lado_fav, nec_c, nec_f, avisados, txt_reacao="", over25=None, equilibrado=False):
    ev = e["event"]
    k_iv = f"{ev['id']}|intervalo"
    if k_iv in avisados:
        return []
    h = HIST.get(ev["id"]) or []
    st = h[-1][1] if h else {}
    if st.get("verm_c") or st.get("verm_f"):
        return []  # expulsão muda o jogo: fora
    ch_c, ch_f, sg_c, sg_f = (st.get(x) for x in ("chutes_c", "chutes_f", "gol_c", "gol_f"))
    ca_c, ca_f = st.get("cantos_c") or 0, st.get("cantos_f") or 0
    tem_chutes = None not in (ch_c, ch_f, sg_c, sg_f)
    ev_min, desaj_min, desaj_max = cfg.get("intervalo_ev_minimo", 0.03), cfg.get("desajuste_ev_minimo", 0.08), cfg.get("desajuste_ev_maximo", 0.25)
    rend = (f"1º tempo: chutes {ch_c:g}-{ch_f:g}, no gol {sg_c:g}-{sg_f:g}, escanteios {ca_c}-{ca_f}" if tem_chutes
            else f"1º tempo: escanteios {ca_c}-{ca_f}")
    out = []
    try:
        K = kambi_totais_ao_vivo(ev["id"])
    except Exception:
        K = {"gols": {}, "escanteios": {}}
    K = _sem_over15(cfg, e, liga, gc, gf, 45, K, P, None, avisados, over25)
    # A) 2º tempo com gols: 1º tempo movimentado + liga/times over (ou quem perde precisa reagir)
    mov = _movimentado(st)
    if (mov or gc + gf <= 1) and abs(gc - gf) <= 2:
        if not mov:  # 1º tempo parado: só o Over 1.5, que bate igual com ou sem 1º tempo movimentado (47% x 46%, medido em 26/12/2026)
            K = dict(K, gols={l: x for l, x in K["gols"].items() if l == 1.5})
        perf = perfil_times(liga, casa, fora)
        if (perf and perf["over"]) or reage:
            m = _melhor_over(K, P, gc, gf, cfg, ev_min, desaj_max)
            if m and m[0] == 1.5 and m[3] < _over15_min(cfg, st):
                # medida certa (pedido do usuário, 26/12/2026): 0 x 0 no intervalo chega a 2 gols em só 47% dos jogos, e o over limite
                # mais tarde bate ~60%. Abaixo de 50% pela Pinnacle não recomenda: deixa a vaga para o over limite
                quase(avisados, f"{ev['id']}|over15baixo", _linha(cfg, e, liga, "Intervalo", "totals", "Over 1.5", m[1], m[3], m[2], 45, gc, gf, None), "Over 1.5 com menos de 50% de chance")
                m = _melhor_over(dict(K, gols={l: x for l, x in K["gols"].items() if l != 1.5}), P, gc, gf, cfg, ev_min, desaj_max)
            if m:  # _melhor_over já limita a linha a no máximo 2 gols acima do placar
                linha, odd, evp, pj = m
                tipo = "⚡ Intervalo (desajustada)" if evp > cfg.get("ev_maximo", 0.15) or evp >= desaj_min else "⏸️ Intervalo"
                motivo = rend + ("; " + perf["over_txt"].split(";")[0] if perf and perf["over"] else "; quem perde precisa reagir")
                out.append((_linha(cfg, e, liga, "Intervalo", "totals", f"Over {linha:g}", odd, pj, evp, 45, gc, gf, None),
                            _msg(cfg, tipo, liga, casa, gc, gf, fora, "Int", f"Over {linha:g} gols", odd, pj, evp, motivo)))
    # A2) over à frente em jogo bom (pedido do usuário, 26/12/2026)
    if not out:
        m = _over_a_frente(cfg, K, P, gc, gf, over25, _over15_min(cfg, st))
        if m:
            linha, odd, evp, pj, gols, teto, motivo = m
            c2 = dict(cfg, aovivo_aposta_maxima_pct=teto)
            reg = _linha(c2, e, liga, "Over à frente", "totals", f"Over {linha:g}", odd, pj, evp, 45, gc, gf, None)
            reg.update(over25_pre=over25, gols_a_frente=gols)
            if motivo:
                quase(avisados, f"{ev['id']}|frente3", reg, motivo)
            else:
                out.append((reg, _msg(c2, "🎯 Over à frente", liga, casa, gc, gf, fora, "Int", f"Over {linha:g} gols", odd, pj, evp,
                                      f"jogo bom para gols: {over25:.0%} de Over 2.5 antes do apito; faltam {gols} gols; aposta reduzida")))
    # B) favorito perdendo/empatando no intervalo, mas mandando no 1º tempo
    if not out and lado_fav and tem_chutes and len(P.get("h2h") or {}) == 3:
        a, b = ("c", "f") if lado_fav == "casa" else ("f", "c")
        chf, cho, sgf = st[f"chutes_{a}"], st[f"chutes_{b}"], st[f"gol_{a}"]
        nec_fav = nec_c if lado_fav == "casa" else nec_f
        nao_vence = (gc <= gf) if lado_fav == "casa" else (gf <= gc)
        posse_ok = st.get(f"posse_{a}") is None or st[f"posse_{a}"] >= 55
        if (nao_vence and abs(gc - gf) <= 1 and chf >= 6 and chf >= 1.5 * max(1, cho) and sgf >= 3 and posse_ok
                and not (nec_fav and nec_fav["sem_objetivo"])):
            bo = next((x for x in e.get("betOffers", []) if x.get("criterion", {}).get("label") in ("Full Time", "Match Odds")), None)
            mapa = {"OT_ONE": "home", "OT_CROSS": "draw", "OT_TWO": "away"}
            kodds = {mapa[o["type"]]: o["odds"] / 1000 for o in (bo or {}).get("outcomes", []) if o.get("type") in mapa and o.get("odds")}
            if len(kodds) == 3:
                justa, kp = coletor._shin(P["h2h"]), coletor._shin(kodds)
                s_ = "home" if lado_fav == "casa" else "away"
                odd = kodds[s_]
                evp = justa[s_] * odd - 1
                if (max(abs(kp[x] - justa[x]) for x in justa) <= cfg.get("aovivo_divergencia_max", 0.10)
                        and (ev_min <= evp <= cfg.get("ev_maximo", 0.15) or desaj_min <= evp <= desaj_max)
                        and cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)):
                    nome = casa if s_ == "home" else fora
                    out.append((_linha(cfg, e, liga, "Intervalo", "h2h", nome, odd, justa[s_], evp, 45, gc, gf, None),
                                _msg(cfg, "⏸️ Intervalo · " + ("jogo equilibrado" if equilibrado else "favorito"), liga, casa, gc, gf, fora, "Int", f"{nome} vence", odd, justa[s_], evp,
                                     f"{rend}; {nome} " + ("perde um jogo equilibrado" if equilibrado else "era o favorito") + " e dominou" + (f"; {txt_reacao}" if txt_reacao else ""))))
    if out:
        avisados.append(k_iv)
    return out[:1]


def liquidar_quase():
    return liquidar_av(PLAN_QUASE)


SAUDE = RAIZ / "dados" / "saude_aovivo.json"  # consultas aceitas e recusadas por fonte (risco de bloqueio)
# Só Telegram (usuário, 29/12/2026: "não coloque na planilha, só alerte no telegram e depois se deu green ou red"): ligas da config "so_telegram".
# Arquivo próprio: o site, o dashboard, o lucro e os tetos do futebol não leem; vale para o limite de apostas por jogo e para o green/red.
PLAN_SO = RAIZ / "dados" / "planilha_so_telegram.json"
PUSH_ESTADO = RAIZ / "dados" / "push_estado.json"  # resultados e contagens de greens/reds já enviados ao celular
GREEN, RED = ("ganhou", "meia vitória"), ("perdeu", "meia derrota")


def _contagem_push(ps):
    """Só a contagem de greens e reds (pedido do usuário)."""
    return f"{sum(p['resultado'] in GREEN for p in ps)} green {sum(p['resultado'] in RED for p in ps)} red"


def _aviso_resultado(ps, rotulo, maximo):
    """Linhas do aviso de green/red de um jogo encerrado (celular e grupo do Telegram)."""
    g, r = sum(p["resultado"] in GREEN for p in ps), sum(p["resultado"] in RED for p in ps)
    titulo = " ".join(x for x in (f"✅ {g if g > 1 else ''} GREEN" if g else "", f"❌ {r if r > 1 else ''} RED" if r else "") if x).replace("  ", " ") or "➖ ANULADA"
    linhas = [(f"{titulo} · {ps[0]['jogo']}", True), (f"{rotulo} · final {str(ps[0]['placar']).split(' | ')[0]}", False)]
    for p in ps[:maximo]:
        ic = "✅ GREEN" if p["resultado"] in GREEN else "❌ RED" if p["resultado"] in RED else "➖ ANULADA"
        sel = "Empate" if p["selecao"] == "Draw" else p["selecao"]
        merc = "" if p["mercado"] in ("h2h", "totals", "spreads") else bot.MERCADOS_PT.get(p["mercado"], p["mercado"]) + ": "
        odd = f"{p['odd']:.2f}" if p.get("odd") else f"mínima {p['odd_minima']:.2f}"
        linhas.append((f"{ic} · {merc}{sel} @ {odd}", False))
    if len(ps) > maximo:
        linhas.append((f"+{len(ps) - maximo} no site", False))
    return linhas


def _sem_odd_enviados():
    """Alertas sem a odd da casa (pontos de um time, canto limite): saíam no Telegram e nunca recebiam o green/red (visto em 31/12/2026). Só os daquele dia em diante, para não mandar os antigos de uma vez.
    O que foi só anotado, para medir, nunca foi alerta e não tem resultado a avisar: na 1ª versão, 7 linhas dessas saíram no grupo (31/12/2026). No basquete só pontos de um time é enviado."""
    return [p for p in sem_preco.ler() if p["detectada"] >= "2026-12-31T18:00" and not p.get("so_anotado") and (p["esporte"] != "Basquete" or p["mercado"] == "pontos_time")]


def telegram_resultados(cfg):
    """Green/red no grupo do Telegram, um aviso por jogo encerrado (pedido do usuário, 22/12/2026). Só apostas AO VIVO,
    as únicas alertadas no grupo. O controle ("telegram" em push_estado.json) é separado do celular: um falhar não afeta o outro."""
    if not cfg.get("telegram_resultados", True):
        return 0
    chave = lambda p: f"{p.get('evento_id')}|{p['mercado']}|{p['selecao']}|{p.get('detectada')}"
    feitas = [p for p in _ler(PLAN_AV, []) + _ler(PLAN_SO, []) + _ler(tenis.PLAN_AV, []) + _sem_odd_enviados() if p["resultado"] in GREEN + RED + ("anulada",)]
    est = _ler(PUSH_ESTADO, None)
    if est is None:
        return 0  # push_resultados cria o arquivo na 1ª volta
    grava = lambda: PUSH_ESTADO.write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    if "telegram" not in est:  # 1ª vez: o que já estava conferido não vira aviso
        est["telegram"] = [chave(p) for p in feitas]
        grava()
    ja, jogos = set(est["telegram"]), {}
    for p in feitas:
        if chave(p) not in ja:
            jogos.setdefault(p.get("evento_id"), []).append(p)
    for ps in jogos.values():
        bot.enviar_telegram(cfg, "\n".join(f"<b>{html.escape(t)}</b>" if b else html.escape(t) for t, b in _aviso_resultado(ps, "Ao vivo", 10)))
        est["telegram"] = (est["telegram"] + [chave(p) for p in ps])[-3000:]
        grava()
    return len(jogos)


def push_resultados(cfg, agora=None):
    """Push no celular: green/red de cada jogo encerrado e a contagem de greens e reds (ao vivo e pré-jogo)
    às 14:00 e às 23:00 (Brasília). O alerta de aposta pré-jogo não gera push (pedido do usuário)."""
    from datetime import timedelta
    if not (cfg.get("ntfy_topico") or "").strip():
        return 0
    agora = (agora or datetime.now(timezone.utc)).astimezone(bot.TZ_BR)
    plan = _ler(PLAN_AV, []) + _ler(tenis.PLAN_AV, [])
    pre = _planilha_pre() + _tenis_pre()
    ids_pre = {id(p) for p in pre}
    chave = lambda p: (f"pre|{p.get('evento_id')}|{p['mercado']}|{p['selecao']}" if id(p) in ids_pre
                       else f"{p.get('evento_id')}|{p['mercado']}|{p['selecao']}|{p.get('detectada')}")
    feitas = [p for p in plan + pre if p["resultado"] in GREEN + RED + ("anulada",)]
    est = _ler(PUSH_ESTADO, None)
    grava = lambda: PUSH_ESTADO.write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    if est is None:  # 1ª vez: o que já estava conferido não vira aviso
        est = {"resultados": [chave(p) for p in feitas], "contagens": []}
        grava()
    ja, jogos, n = set(est["resultados"]), {}, 0
    for p in feitas:
        if chave(p) not in ja:
            jogos.setdefault((id(p) in ids_pre, p.get("evento_id")), []).append(p)
    for (eh_pre, _), ps in jogos.items():
        # enxuto: até 4 apostas por aviso (a contagem do título inclui todas)
        bot.enviar_ntfy(cfg, _aviso_resultado(ps, "Pré-jogo" if eh_pre else "Ao vivo", 4))
        est["resultados"] = (est["resultados"] + [chave(p) for p in ps])[-3000:]
        grava()
        n += 1
    for dia in (agora - timedelta(days=1), agora):
        for h in (14, 23):
            hora = dia.replace(hour=h, minute=0, second=0, microsecond=0)
            k = f"{hora:%Y-%m-%d %H}"
            if not hora <= agora < hora + timedelta(hours=3) or k in est["contagens"]:  # 3h de folga se o turno do GitHub atrasar
                continue
            do_dia = lambda ps, d: [p for p in ps if bot.dia_br(p) == bot.dia_br({"inicio": d.isoformat()})]
            hoje_av, hoje_pre = do_dia(plan, hora), do_dia(pre, hora)
            linhas = [(f"📊 {h}h · Hoje: {_contagem_push(hoje_av + hoje_pre)}", True),
                      (f"Ao vivo: {_contagem_push(hoje_av)} · Pré: {_contagem_push(hoje_pre)}", False)]
            ont = hora - timedelta(days=1)  # só às 14h: jogos da noite costumam terminar depois do aviso das 23h
            linhas.append(((f"Ontem: {_contagem_push(do_dia(plan + pre, ont))} · " if h == 14 else "") + f"Total: {_contagem_push(plan + pre)}", False))
            bot.enviar_ntfy(cfg, linhas)
            est["contagens"] = (est["contagens"] + [k])[-60:]
            grava()
            n += 1
    return n


_SALVA = [None]


def hora_de_salvar(cfg, passou):
    """A cada 10 min, ou já no minuto seguinte quando sai alerta ou resultado (usuário, 29/12/2026: "a planilha dá pra atualizar mais rapidamente?")."""
    agora = [(p.get("evento_id"), p.get("selecao"), p.get("detectada"), p.get("resultado")) for a in (PLAN_AV, PLAN_SO, tenis.PLAN_AV) for p in _ler(a, [])]
    if passou > 10 * 60 or (agora != _SALVA[0] and passou > cfg.get("planilha_salvar_seg", 60)):
        _SALVA[0] = agora
        return True
    return False


def guardar_no_github():
    """No GitHub Actions: salva a planilha ao vivo no repositório a cada ~30 min (o site a publica na rodada seguinte)."""
    import os
    import subprocess
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    arqs = [str(p) for p in (FAVORITOS, AVISADOS, PLAN_AV, PLAN_AV_CSV, PLAN_QUASE, tenis.PLAN_AV, tenis.PRE, bot.FECHAMENTO, bot.DISPONIBILIDADE, PUSH_ESTADO, SAUDE, barradas.ARQ, barradas.ARQ_AV, confirmar.ARQ, economia.ARQ, ferias.ARQ, sombra_espn.ARQ, gatilho.ARQ, fonte_stats.ARQ, gols_fontes.ARQ, canto_limite.ARQ, canto_confere.ARQ, movi.ARQ, pinnradar.ARQ, sem_preco.ARQ, PLAN_SO, sombra_nba.ARQ, cs2.JOGOS, cs2.FORCA) if p.exists()]
    sh = lambda *a: subprocess.run(list(a), cwd=RAIZ, capture_output=True, text=True)
    sh("git", "config", "user.name", "github-actions[bot]")
    sh("git", "config", "user.email", "41898733+github-actions[bot]@users.noreply.github.com")
    sh("git", "add", "-f", *arqs)
    pre = pre_jogo_com_resultado(sh)  # pré-jogo: só quem grava é o bot.yml; aqui só se pede a rodada
    if sh("git", "diff", "--cached", "--quiet").returncode == 0:
        if pre:
            republicar(sh, f"{pre} resultado(s) pré-jogo na ESPN")
        return
    r = sh("bash", "guardar.sh", "Planilha ao vivo [skip ci]")
    if r.stdout.strip():
        print(r.stdout.strip(), flush=True)
    republicar(sh, "planilha ao vivo")


def _planilha_pre(sh=None):
    """Planilha pré-jogo mais nova: a do GitHub (o bot.yml é quem grava) ou, fora do Actions, a local."""
    import os
    import subprocess
    if os.environ.get("GITHUB_ACTIONS"):
        sh = sh or (lambda *a: subprocess.run(list(a), cwd=RAIZ, capture_output=True, text=True))
        sh("git", "fetch", "-q", "origin", "main")
        r = sh("git", "show", "origin/main:dados/planilha.json")
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    return bot.ler_planilha()


def _tenis_pre():
    """Tênis pré-jogo: mesma ideia de _planilha_pre, logo depois do fetch que ela faz."""
    import os
    import subprocess
    if os.environ.get("GITHUB_ACTIONS"):
        r = subprocess.run(["git", "show", "origin/main:dados/planilha_tenis.json"], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    return _ler(tenis.PLAN, [])


def capturar_fechamento(janela_min=15):
    """CLV: guarda a odd justa da Pinnacle das apostas pré-jogo pendentes cujo jogo começa nos próximos minutos.
    Regrava a cada volta até o jogo começar, então fica a captura mais perto do início. Só este arquivo é gravado aqui."""
    from datetime import timedelta
    agora = datetime.now(timezone.utc)
    pend = [p for p in _planilha_pre() if p.get("resultado") == "pendente"]
    try:
        if n := pinnradar.no_alerta(pend, agora):
            print(f"PinnRadar: odd justa de agora em {n} aposta(s) que acabaram de entrar", flush=True)
    except Exception as e:
        print(f"PinnRadar, no alerta: {type(e).__name__}", flush=True)
    alvo = [p for p in pend if agora < datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) <= agora + timedelta(minutes=janela_min)]
    if not alvo:
        return 0
    novos = coletor.fechamento(alvo)
    try:
        novos.update(pinnradar.fechamento(alvo, agora))         # preço de agora: vale mais que o da API-Football, de até 4 h
    except Exception as e:
        print(f"PinnRadar, fechamento: {type(e).__name__}", flush=True)
    if novos:
        fech = _ler(bot.FECHAMENTO, {})
        fech.update(novos)
        bot.FECHAMENTO.write_text(json.dumps(fech, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"fechamento (CLV): {len(novos)} de {len(alvo)} aposta(s) com odd da Pinnacle", flush=True)
    return len(novos)


def marcar_firmes(disp, agora):
    """Teste silencioso (pedido do usuário, 22/12/2026), basquete pré-jogo: 15 a 40 min depois do registro, o valor ainda existe
    com a odd da Unibet de agora e um preço da Pinnacle gerado DEPOIS do registro? Anota em disp[chave]["firme"]; não muda
    aposta, valor nem aviso. Tenta a cada ~3 min até o preço da Pinnacle renovar."""
    alvo = []
    for p in _planilha_pre():
        if (p.get("resultado") != "pendente" or p.get("esporte") != "Basquete" or not p.get("registrada") or "kambi" not in p.get("casa", "").lower()
                or p["mercado"] not in coletor.MERCADOS_FECH or datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) <= agora):
            continue
        idade = (agora - datetime.fromisoformat(p["registrada"].replace("Z", "+00:00"))).total_seconds()
        d = disp.get(bot.chave_fech(p), {})
        if 15 * 60 <= idade < 40 * 60 and int(idade / 60) % 3 == 0 and not (d.get("registrada") == p["registrada"] and "firme" in d):
            alvo.append((p, idade))
    if not alvo:
        return 0
    just, odds, n = coletor.fechamento([p for p, _ in alvo]), coletor.conferir_kambi([p for p, _ in alvo]), 0
    pin_de = {sk: pid for _, pid, _, sk, _ in coletor.LIGAS_BASQ}
    for p, idade in alvo:
        ch, pin = bot.chave_fech(p), coletor.IDADE.get(f"{coletor.PIN}/leagues/{pin_de.get(p.get('sport_key'))}/markets/straight")
        if ch not in just or ch not in odds or pin is None or pin >= idade:
            continue  # sem os dois preços, ou o da Pinnacle ainda é o de antes do registro
        if disp.get(ch, {}).get("registrada") != p["registrada"]:
            disp[ch] = {"odd_alerta": p["odd"], "registrada": p["registrada"]}
        odd = odds[ch]
        disp[ch]["firme"] = {"odd": odd, "odd_justa": just[ch]["odd_justa"], "ev": round(just[ch]["prob"] * odd - 1, 4) if odd else None,
                             "min": round(idade / 60), "idade_pin": round(pin), "estimado": "linha_ref" in just[ch]}
        n += 1
    return n


def conferir_disponibilidade():
    """5 e 15 min depois do alerta pré-jogo, reconsulta a odd na Kambi (Unibet) e anota se ainda estava lá.
    A conferência sai quando a aposta já aparece na planilha do GitHub (o bot grava 1 a 4 min após detectar), por isso
    a janela é larga e o minuto real fica anotado."""
    agora = datetime.now(timezone.utc)
    disp = _ler(bot.DISPONIBILIDADE, {})
    alvo = {"5": [], "15": []}
    for p in _planilha_pre():
        if p.get("resultado") != "pendente" or "kambi" not in p.get("casa", "").lower() or not p.get("registrada"):
            continue  # "detectada" repete a hora da última busca completa; só "registrada" é a hora real da aposta
        if datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) <= agora:
            continue  # jogo começou: a odd pré-jogo não existe mais
        idade = (agora - datetime.fromisoformat(p["registrada"].replace("Z", "+00:00"))).total_seconds() / 60
        d = disp.get(bot.chave_fech(p), {})
        if d.get("registrada") != p["registrada"]:
            d = {}  # a aposta saiu da planilha e voltou: mede de novo
        if "5" not in d and 5 <= idade < 14:
            alvo["5"].append((p, idade))
        elif "15" not in d and 15 <= idade < 40:
            alvo["15"].append((p, idade))
    n = marcar_firmes(disp, agora)
    for k, ps in alvo.items():
        if not ps:
            continue
        odds = coletor.conferir_kambi([p for p, _ in ps])
        for p, idade in ps:
            ch = bot.chave_fech(p)
            if ch not in odds:
                continue
            if disp.get(ch, {}).get("registrada") != p["registrada"]:
                disp[ch] = {"odd_alerta": p["odd"], "registrada": p["registrada"]}
            disp[ch][k] = {"odd": odds[ch], "min": round(idade)}
            n += 1
    if n:
        bot.DISPONIBILIDADE.write_text(json.dumps(disp, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"disponibilidade Unibet: {n} odd(s) conferida(s)", flush=True)
    return n


def pre_jogo_com_resultado(sh):
    """Conta apostas pré-jogo pendentes (versão do GitHub) cujo resultado já saiu na ESPN.
    Sem isso a planilha pré-jogo só era liquidada no agendamento de 2h, que o GitHub atrasa até 1h."""
    try:
        import analista
        from datetime import timedelta
        plan = _planilha_pre(sh)
        agora = datetime.now(timezone.utc)
        n, vistos = 0, set()
        for p in plan:
            if p.get("resultado") != "pendente" or p.get("evento_id") in vistos:
                continue
            if datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) >= agora - timedelta(hours=2):
                continue
            vistos.add(p.get("evento_id"))
            try:
                if analista.resultado_espn(p):
                    n += 1
            except Exception:
                pass
        return n
    except Exception as e:
        print(f"pré-jogo (conferir resultados): {e}", flush=True)
        return 0


def republicar(sh, motivo):
    """Republica o site (modo leve: sem odds pagas e sem IA; liquida o pré-jogo pela ESPN), no máximo a cada 10 min."""
    global _ULT_PUB
    if time.monotonic() - _ULT_PUB > 10 * 60:
        # o GitHub guarda só 1 rodada na fila: pedir outra cancelaria a que espera, que pode ser a busca pré-jogo das 6h ou das 12h
        f = sh("gh", "run", "list", "--workflow", "bot.yml", "-L", "10", "--json", "status", "-q", ".[].status")
        if f.returncode == 0 and any(x in ("pending", "queued", "waiting", "requested") for x in f.stdout.split()):
            print(f"republicar site ({motivo}): já há rodada na fila", flush=True)
            return
        r = sh("gh", "workflow", "run", "bot.yml", "-f", "so_publicar=true")
        print(f"republicar site ({motivo}):", "ok" if r.returncode == 0 else r.stderr.strip()[:200], flush=True)
        _ULT_PUB = time.monotonic()


_ULT_PUB = -1e9


_NBA_HORAS = {"t": -1e9, "h": []}


def horas_nba(agora):
    """Horários dos jogos da NBA de hoje (ESPN, relidos a cada 30 min)."""
    if time.monotonic() - _NBA_HORAS["t"] > 30 * 60:
        _NBA_HORAS["t"] = time.monotonic()
        import analista
        from datetime import timedelta
        novas = coletor._novas()
        if novas and novas.BASQ_ATUAL[0]:  # basquete no modelo atual, sem ESPN: a agenda da Unibet, que já é lida a cada 3 h
            coletor.jogo_perto("basketball/nba")
            _NBA_HORAS["h"] = list(coletor._COM_JOGO.get("basketball/nba", (0, []))[1])
            return _NBA_HORAS["h"]
        _NBA_HORAS["h"] = [j["datetime"] for j in novas._nba() if j.get("datetime")] if novas else analista.jogos_nba(agora - timedelta(hours=9))
    return _NBA_HORAS["h"]


def revisar_escalacao(cfg, avisados, sh=None, agora=None):
    """20 min antes de cada jogo com aposta pré-jogo pendente, pede a revisão da IA com a escalação (a da NBA sai ~30 min
    antes) e, na NBA, a busca pós-escalação (bot.pos_escalacao, com ou sem aposta pendente). Uma vez por horário de jogo; se já há rodada na fila, tenta de novo na próxima volta."""
    import os
    import subprocess
    if sh is None and not os.environ.get("GITHUB_ACTIONS"):
        return False
    antes = cfg.get("escalacao_min_antes", 20)
    agora = agora or datetime.now(timezone.utc)
    ini = lambda h: datetime.fromisoformat(h.replace("Z", "+00:00"))
    falta = lambda p: (ini(p["inicio"]) - agora).total_seconds() / 60
    horas = {p["inicio"] for p in bot.ler_planilha() if antes and p["resultado"] == "pendente" and 4 <= falta(p) <= antes}
    if antes and cfg.get("nba_pos_escalacao", True):
        try:
            horas |= {h for h in horas_nba(agora) if 4 <= falta({"inicio": h}) <= antes}
        except Exception as e:
            print(f"jogos da NBA: {e}", flush=True)
    feitas = [ini(x.split("|", 1)[1]) for x in avisados if x.startswith("escalacao|")]
    # as fontes divergem uns minutos no horário do mesmo jogo: 12 min de folga para não pedir duas vezes
    novas = [h for h in sorted(horas) if not any(abs((ini(h) - f).total_seconds()) <= 12 * 60 for f in feitas)]
    if not novas:
        return False
    sh = sh or (lambda *a: subprocess.run(a, cwd=RAIZ, capture_output=True, text=True, timeout=60))
    f = sh("gh", "run", "list", "--workflow", "bot.yml", "-L", "10", "--json", "status", "-q", ".[].status")
    if f.returncode == 0 and any(x in ("pending", "queued", "waiting", "requested") for x in f.stdout.split()):
        return False
    r = sh("gh", "workflow", "run", "bot.yml", "-f", "escalacao=true")
    print("revisão da escalação:", "pedida" if r.returncode == 0 else r.stderr.strip()[:200], flush=True)
    if r.returncode == 0:
        avisados += [f"escalacao|{h}" for h in novas]
        AVISADOS.write_text(json.dumps(avisados[-2000:]), encoding="utf-8")
    return r.returncode == 0


def avisar_fontes():
    """E-mail só ao dono (não vai ao grupo do Telegram) quando a ESPN ou a balldontlie param e quando voltam."""
    try:
        if aviso_dono.ligado():
            import api_futebol
            for fonte in (espn, balldontlie, api_futebol):
                fonte.avisar(aviso_dono.enviar)
    except Exception as e:
        print(f"aviso das fontes: {type(e).__name__}", flush=True)


def salvar_saude():
    try:
        espn.medir()
        coletor.guardar_saude(SAUDE)
    except Exception as e:
        print(f"saúde das fontes: {e}", flush=True)
    try:
        economia.gravar()
        sombra_espn.gravar()
        gatilho.gravar()
        fonte_stats.gravar()
        gols_fontes.gravar()
    except Exception as e:
        print(f"economia (sombra): {e}", flush=True)


def pausa(cfg):
    """Segundos até a próxima volta: rápido só com jogo em andamento; se a Kambi ou a Pinnacle falhou, volta ao ritmo normal
    (não insiste em fonte que pode estar limitando)."""
    normal = cfg.get("aovivo_pausa_seg", 60)
    if coletor.RITMO["jogos"] and not coletor.RITMO["falha"]:
        import el_vivo
        import fontes
        import nba_creditos
        if coletor._novas() and fontes.janela_canto():      # canto limite: a linha fecha antes da placa
            return cfg.get("canto_pausa_seg", 15)
        if time.monotonic() - el_vivo.NA_JANELA[0] < 45 or fontes.NBA_CREDITOS[0] and any(nba_creditos.HANDICAP[0] <= v[1] <= nba_creditos.HANDICAP[1] for v in nba_creditos.VIVOS):
            return cfg.get("nba_pausa_seg", 15)             # a odd que envelhece é o que mais come o lucro (usuário, 30/12/2026: "reduzir esse tempo")
        return max(20, min(normal, cfg.get("aovivo_pausa_jogo_seg", 30)))
    return normal


_FALHOU = set()      # alertas cujo envio falhou e que já ganharam a segunda chance


def despachar(cfg, al, avisados):
    """Envia os alertas ao vivo e anota na planilha, respeitando lado oposto, limite de linhas e tetos de exposição.
    Devolve as linhas que saíram."""
    if not al:
        return []
    pedidas = [x[0] for x in al]
    if not cfg.get("futebol_under_vivo", True):   # última porta: under no futebol só no pré-jogo (pedido do usuário, 01/01/2027)
        al = [x for x in al if not (x[0].get("esporte") == "Futebol" and re.search(r"\bUnder\b", x[0]["selecao"]))]
    al, altas = odd_alta.separar(cfg, al)
    for linha, _ in altas:
        print(f"{odd_alta.FILTRO}, sem alerta: {linha['jogo']} {linha['selecao']} @ {linha['odd']}", flush=True)
        try:
            aovivo_nba.quase(avisados, f"alta|{linha['evento_id']}|{linha['mercado']}|{linha['selecao']}", linha, odd_alta.FILTRO)
        except Exception as ex:
            print(f"quase entrada: {ex}", flush=True)
    plan, pre, enviadas = _ler(PLAN_AV, []) + _ler(PLAN_SO, []), bot.ler_planilha(), []
    falhou = []
    # basquete tem só 2 vagas por jogo no ao vivo: bot.escolher_basquete decide quais. Pré-jogo e ao vivo contam SEPARADOS
    # (usuário, 23/12/2026): aposta de pontos no pré-jogo não impede outra no ao vivo. (futebol e canto limite seguem na ordem em que vieram)
    basq = sorted((x for x in al if x[0].get("esporte") == "Basquete"), key=lambda x: -x[0]["ev"])
    vagas = bot.escolher_basquete(cfg, [x[0] for x in basq], plan, pode=lambda p, ac: not bot.contra_aberta(p, pre + plan + ac) and bot.contra_pontos_pre(cfg, p, pre)[1])
    bot.dividir_basquete(cfg, vagas)
    na_vaga = {id(p) for p in vagas}
    fut = [x for x in al if x[0].get("esporte") == "Futebol"]
    al = prioridade.ordenar(fut) + [x for x in al if x[0].get("esporte") not in ("Basquete", "Futebol")] + sorted((x for x in basq if id(x[0]) in na_vaga), key=lambda x: not any("⭐" in t for t, _ in x[1])) + [x for x in basq if id(x[0]) not in na_vaga]
    for linha, linhas in al:
        # coerência (pedido do usuário, 22/12): não alerta o lado OPOSTO de uma aposta ainda aberta no mesmo jogo
        # (pré-jogo ou ao vivo; ex.: 76ers -4.5 no Q1 e Hornets -3.5 no Q3). Vai para quase entradas, para medir no dia 30.
        contra = bot.contra_aberta(linha, pre + plan)
        if contra:
            print(f"contra aposta aberta ({contra['selecao']}), sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            try:
                aovivo_nba.quase(avisados, f"contra|{linha['evento_id']}|{linha['mercado']}|{linha['selecao']}", linha,
                                 "contra aposta aberta")
            except Exception as ex:
                print(f"quase entrada: {ex}", flush=True)
            continue
        if bot.over15_antes(linha, pre + plan):
            print(f"over limite com Over 1.5 já recomendado, sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            try:
                aovivo_nba.quase(avisados, f"limite15|{linha['evento_id']}|{linha['selecao']}", linha, "já tem Over 1.5 no jogo")
            except Exception as ex:
                print(f"quase entrada: {ex}", flush=True)
            continue
        contra, forte = bot.contra_pontos_pre(cfg, linha, pre)
        if contra and not forte:
            print(f"pontos contra o pré-jogo ({contra['selecao']}), folga de {linha['folga']}, sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            try:
                aovivo_nba.quase(avisados, f"contrapre|{linha['evento_id']}|{linha['mercado']}|{linha['selecao']}", linha,
                                 "pontos contra o pré-jogo, folga pequena" if linha["folga"] < cfg.get("aovivo_contra_pre_folga", 5)
                                 else "pontos contra o pré-jogo, folga boa (sombra)")
            except Exception as ex:
                print(f"quase entrada: {ex}", flush=True)
            continue
        if linha.get("esporte") == "Basquete" and id(linha) not in na_vaga:
            motivo = "limite de apostas por jogo" if bot.cheio_basquete(cfg, linha, plan) else "mesmo tipo já apostado no jogo"
            print(f"{motivo}, sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            try:  # anota em silêncio, para medir se o limite ajuda
                aovivo_nba.quase(avisados, f"limite|{linha['evento_id']}|{linha['mercado']}|{linha['selecao']}", linha, motivo)
            except Exception as ex:
                print(f"quase entrada: {ex}", flush=True)
            continue
        # regra do projeto: a mesma aposta em no máximo N linhas (padrão 2 no basquete)
        n_max = bot.limite_linhas(cfg, linha)
        if n_max is not None and sum(bot.posicao(p) == bot.posicao(linha) for p in plan) >= n_max:
            print(f"limite de {n_max} linhas, sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            continue
        # equilíbrio de capital: pré-jogo + ao vivo do mesmo jogo somados não passam do teto por jogo
        livre, qual = bot.livre_aovivo(cfg, linha, pre, plan if linha.get("sport_key") in cfg.get("so_telegram", ()) else [p for p in plan if not p.get("so_telegram")])
        if livre < cfg.get("unidade", 100) * 0.2:
            print(f"teto {qual} atingido, sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            if linha.get("esporte") == "Futebol":
                try:  # antes sumia sem registro: agora dá para medir o que o teto custou
                    aovivo_nba.quase(avisados, f"teto|{linha['evento_id']}|{linha['mercado']}|{linha['selecao']}", linha, prioridade.FILTRO_TETO)
                except Exception as ex:
                    print(f"quase entrada: {ex}", flush=True)
            continue
        if linha.get("stake_inteiro"):
            un = linha["stake"] / cfg.get("unidade", 100)
            linhas = [(re.sub(r"· [^·]*R\$ ?[\d.,]+.*$", f"· {un:.2g} un = R$ {linha['stake']:.0f} (valor dividido: 2 do mesmo tipo no jogo)", t), b)
                      if "R$" in t and t.startswith("EV") else (t, b) for t, b in linhas]
        if linha["stake"] > livre:
            linha["stake_kelly"], linha["stake"] = linha["stake"], livre
            linha["stake_pct"] = round(livre / cfg["banca"], 4)
            linhas = [(re.sub(r"· [^·]*R\$ ?[\d.,]+.*$", f"· {livre / cfg['banca'] * 100:.1f}% da banca = R$ {livre:.0f} (teto de exposição)", t), b)
                      if "R$" in t and t.startswith("EV") else (t, b) for t, b in linhas]
        if contra:  # contrária ao pré-jogo com a projeção bem a favor: sai com aviso e fica marcada para medir
            linha["contra_pre"] = f"{contra['mercado']} {contra['selecao']}"
            if linhas:
                linhas = list(linhas) + [(bot.aviso_contra_pre(linha, contra), False)]
        if linhas:  # linhas extras do mesmo mercado vão só para a planilha (já citadas no alerta principal)
            linhas = movi.confirmar(cfg, linha, linhas)   # NBA e EuroLeague: a bet365 confirma? Só avisa, não segura
            linhas = pinnradar.confirma_gols(cfg, linha, linhas)   # gols ao vivo: a Pinnacle confirma? Só avisa, não segura
            try:
                bot.enviar(cfg, linhas, push=4)
            except Exception as ex:       # uma falha no envio não pode levar junto os outros alertas da volta nem a anotação dos que já saíram
                print(f"envio falhou, fora da planilha: {linha['jogo']} {linha['selecao']}: {ex}", flush=True)
                falhou.append((linha, linhas))
                continue
        if linha.get("esporte") == "Futebol":
            prioridade.marcar(linha, plan)
        if linha.get("sport_key") in cfg.get("so_telegram", ()):
            linha["so_telegram"] = True
        plan.append(linha)
        enviadas.append(linha)
        coletor.somar("alertas", f"{linha.get('esporte', 'outro')}, " + ("confirmação paga" if linha.get("confirmada") else "preço novo" if linha.get("idade_justa") is not None else "sem Pinnacle"))
        print(f"alerta com a odd da bet365: {linha['jogo']} {linha['selecao']}" if linha.get("odd_minima") else " | ".join(t for t, _ in linhas if t), flush=True)   # o log é público
    saiu = {(p["evento_id"], p["mercado"], p["selecao"]) for p in enviadas}
    de_novo = [x for x in falhou if (k := (x[0]["evento_id"], x[0]["mercado"], x[0]["selecao"])) not in _FALHOU and not _FALHOU.add(k)]
    if de_novo:                           # uma segunda chance, com a conta refeita na próxima volta; só uma, para não repetir o push do celular
        sincronia.liberar(avisados, 0, [x for x in de_novo if x[0]["evento_id"] not in {p["evento_id"] for p in plan}])
    devolver_vez(avisados, [p for p in pedidas if (p["evento_id"], p["mercado"], p["selecao"]) not in saiu], enviadas)
    salvar_av([p for p in plan if not p.get("so_telegram")])
    if any(p.get("so_telegram") for p in enviadas):
        PLAN_SO.write_text(json.dumps([p for p in plan if p.get("so_telegram")], ensure_ascii=False, indent=1), encoding="utf-8")
    AVISADOS.write_text(json.dumps(avisados[-2000:]), encoding="utf-8")
    if any(p.get("movi") for p in enviadas):   # com tudo já enviado e salvo
        movi.depois(cfg, enviadas)
        salvar_movi([p for p in enviadas if "outras" in p.get("movi", {})])
    return enviadas


def salvar_movi(mudou, campo="movi"):
    """Grava o que as consultas depois do envio disseram, sem mexer no resto da linha (o resultado pode ter entrado no meio)."""
    chave = lambda p: (p["evento_id"], p["mercado"], p["selecao"], p.get("detectada"))
    novos = {chave(p): p[campo] for p in mudou}
    for arq, gravar in ((PLAN_AV, salvar_av), (PLAN_SO, lambda x: PLAN_SO.write_text(json.dumps(x, ensure_ascii=False, indent=1), encoding="utf-8"))):
        plan = _ler(arq, []) if novos else []
        if any(chave(p) in novos for p in plan):
            gravar([{**p, campo: novos[chave(p)]} if chave(p) in novos else p for p in plan])


def tirar_cantos_regra_antiga():
    """Escanteios do time alertados em 26/12/2026 antes da chance mínima de 55%: saem da planilha (pedido do usuário) e ficam nas quase entradas,
    com resultado, para medir. Também o Hull City x Liverpool, que saiu sem as stats logo depois de um reinício (pedido do usuário, 26/12/2026).
    Roda ao ligar o monitor; depois da primeira vez não acha mais nada."""
    plan = _ler(PLAN_AV, [])
    hull = lambda p: p.get("evento_id") == "k1028072757" and p["selecao"] == "Hull City Over 3.5"
    sai = [p for p in plan if p.get("tipo") == escanteio_time.TIPO and (hull(p) or p["detectada"] < "2026-12-26T17:30" and 1 / p["odd_justa"] < 0.549)]
    if not sai:
        return 0
    qe = _ler(PLAN_QUASE, [])
    ja = {(p.get("evento_id"), p.get("selecao"), p.get("detectada")) for p in qe}
    qe += [dict(p, filtro="escanteios do time: saiu sem as stats, após reinício" if hull(p) else "escanteios do time: regra antiga, chance abaixo de 55%") for p in sai if (p["evento_id"], p["selecao"], p["detectada"]) not in ja]
    PLAN_QUASE.write_text(json.dumps(qe, ensure_ascii=False, indent=1), encoding="utf-8")
    salvar_av([p for p in plan if p not in sai])
    print(f"escanteios do time da regra antiga: {len(sai)} fora da planilha", flush=True)
    return len(sai)


def _vagas_nba(por_jogo):
    """Vagas usadas = o que está na planilha (vale entre turnos; alerta barrado não ocupa vaga)."""
    por_jogo.clear()
    for p in _ler(PLAN_AV, []) + _ler(PLAN_SO, []):
        if p.get("esporte") == "Basquete" and str(p.get("evento_id", ""))[1:].isdigit():
            i = int(p["evento_id"][1:])
            por_jogo[i] = por_jogo.get(i, 0) + 1


_FRENTE = {"n": 0, "nba": 0.0, "fila": 0.0, "maior": 0.0, "log": None}


def nba_na_frente(cfg, avisados, por_jogo):
    """NBA conferida e enviada no começo da volta, antes das tarefas de rotina e de todo o futebol (usuário, 31/12/2026: "não tem como chegar mais rápido?"). Mesma regra, mesma odd mínima.
    30 s de atraso levam 40% do lucro do total (+64,4 -> +39,0 un em 725 jogos; nba-calibragem/total_cedo.py). Devolve as apostas enviadas, ou None = não conferiu: vale o lugar de sempre."""
    import nba_creditos
    if not cfg.get("nba_frente", False) or not cfg.get("aovivo_nba", True) or not nba_creditos.VIVOS:      # VIVOS = rolando na volta passada
        return None
    t, antes = time.monotonic(), len(avisados)
    try:
        _vagas_nba(por_jogo)
        al = aovivo_nba.checar(cfg, avisados, por_jogo)
        _FRENTE.update(n=_FRENTE["n"] + 1, nba=_FRENTE["nba"] + time.monotonic() - t)
        if not al:
            return []
        planilha = [p for p in _ler(PLAN_AV, []) if p.get("confirmada")]
        al = [x for x in al if not confirmar.repetida(x[0], planilha)]
        try:
            al, segura = sincronia.reconferir(cfg, al)
            if segura:
                sincronia.liberar(avisados, antes, segura)
                sincronia.anotar_seguradas(avisados, segura, quase)
        except Exception as ex:
            print(f"reconferência Unibet: {type(ex).__name__}", flush=True)
        saiu = despachar(cfg, al, avisados)
    except Exception as ex:
        print(f"NBA na frente: {type(ex).__name__}, vai no lugar de sempre", flush=True)
        return None
    try:
        for m in (economia, sombra_espn, gatilho):     # só anotam: depois do envio
            m.conferir([x[0] for x in al])
    except Exception as ex:
        print(f"NBA na frente, anotação: {type(ex).__name__}", flush=True)
    return saiu


def _ganho_frente(fila):
    """fila = segundos entre o fim da conta da NBA e a hora em que ela sairia no lugar antigo. No log, a cada 10 min."""
    _FRENTE.update(fila=_FRENTE["fila"] + fila, maior=max(_FRENTE["maior"], fila))
    coletor.somar("nba_frente", next((f"até {s} s" for s in (1, 2, 3, 5, 8, 12, 20, 30, 60) if fila <= s), "mais de 60 s"))      # saude_aovivo.json: dá para ler com o turno rodando
    if _FRENTE["log"] is None:
        _FRENTE["log"] = time.monotonic()
    elif time.monotonic() - _FRENTE["log"] > 600 and _FRENTE["n"]:
        n = _FRENTE["n"]
        print(f"NBA na frente: {n} voltas, conta em {_FRENTE['nba'] / n:.1f} s; a fila de antes custaria {_FRENTE['fila'] / n:.1f} s a mais (maior {_FRENTE['maior']:.0f} s)", flush=True)
        _FRENTE.update(n=0, nba=0.0, fila=0.0, maior=0.0, log=time.monotonic())


def main(minutos):
    sys.stdout.reconfigure(encoding="utf-8")
    if pausa_robos.resta(15):
        return print("robôs em pausa programada: turno não começa", flush=True)
    ate = pausa_robos.ate_inicio()
    minutos = min(minutos, ate / 60) if ate else minutos  # turno que pega o começo da pausa termina nela
    cfg = bot.carregar_config()
    ferias.ATIVO[0] = ferias.GRAVA[0] = cfg.get("ferias_ligas", True)
    coletor.SO_MERCADOS[0] = tuple(cfg.get("vivo_so_mercados", ()))
    fav, avisados = _ler(FAVORITOS, {}), _ler(AVISADOS, [])
    canto_limite.FAV, canto_limite.PERFIL[0] = fav, perfil_times
    por_jogo_nba = {}
    comeco = time.monotonic()
    fim = comeco + minutos * 60
    try:
        tirar_cantos_regra_antiga()
    except Exception as ex:
        print(f"tirar cantos da regra antiga: {type(ex).__name__} {ex}", flush=True)
    ult_fav = ult_liq = ult_rap = ult_git = ult_fech = ult_disp = -1e9  # roda tudo já na 1ª volta (o relógio do runner começa perto de zero)
    ritmo_ant, pressa, dur, ult_tenis = None, False, 30.0, -1e9  # pressa: a Pinnacle acabou de renovar, a volta vai direto comparar (sincronia.py)
    while time.monotonic() < fim:
        coletor.RITMO.update(jogos=0, falha=False)
        sincronia.nova_volta()
        turno.comecar()
        frente = nba_na_frente(cfg, avisados, por_jogo_nba)     # None = não conferiu
        t_frente = time.monotonic()
        if not pressa and time.monotonic() - ult_liq > 15 * 60:
            try:
                n = liquidar_av()
                try:
                    liquidar_quase()
                    liquidar_av(PLAN_SO)
                    liquidar_av(barradas.ARQ)
                    canto_limite.liquidar()
                    sem_preco.liquidar()
                    liquidar_av(sombra_nba.ARQ)
                    placa.liquidar()
                except Exception as ex:
                    print(f"quase: {ex}", flush=True)
                if n:
                    print(f"planilha ao vivo: {n} resultado(s)", flush=True)
                try:
                    if tenis.liquidar((tenis.PLAN_AV,)):
                        print("tênis ao vivo: resultados conferidos", flush=True)
                except Exception as ex:
                    print(f"tênis liquidar: {ex}", flush=True)
            except Exception as e:
                print(f"liquidar ao vivo: {e}", flush=True)
            ult_liq = ult_rap = time.monotonic()
        if not pressa and time.monotonic() - ult_rap > cfg.get("resultado_rapido_seg", 55):   # green/red logo depois do fim do jogo
            try:
                n = liquidar_av(rapido=True) + (liquidar_av(PLAN_SO, rapido=True) or 0)
                if n:
                    print(f"{datetime.now(timezone.utc):%H:%M} conferência rápida: {n} resultado(s)", flush=True)
            except Exception as e:
                print(f"conferência rápida: {type(e).__name__} {e}", flush=True)
            ult_rap = time.monotonic()
        if not pressa and time.monotonic() - ult_fav > 15 * 60:
            atualizar_favoritos(fav, cfg)
            for x in coletor.LIGAS_BASQ:  # agenda da NBA e da EuroLeague (1 consulta a cada 3 h por liga)
                coletor.jogo_perto(x[2])
            ult_fav = time.monotonic()
            print(f"{datetime.now(timezone.utc):%H:%M} favoritos conhecidos: {len(fav)}", flush=True)
        try:
            if not pressa:
                revisar_escalacao(cfg, avisados)
        except Exception as e:
            print(f"revisão da escalação: {e}", flush=True)
        try:  # buscas, revisões e varredura na hora certa (o cron do GitHub atrasa ~45 min)
            if not pressa:
                relogio.bater(cfg)
        except Exception as e:
            print(f"relógio: {type(e).__name__} {e}", flush=True)
        if not pressa and time.monotonic() - ult_fech > 5 * 60:
            try:
                capturar_fechamento()
            except Exception as e:
                print(f"fechamento (CLV): {e}", flush=True)
            ult_fech = time.monotonic()
        if not pressa and time.monotonic() - ult_disp > 60:
            try:
                conferir_disponibilidade()
            except Exception as e:
                print(f"disponibilidade Unibet: {e}", flush=True)
            ult_disp = time.monotonic()
        if not pressa and hora_de_salvar(cfg, time.monotonic() - ult_git):
            salvar_saude()
            avisar_fontes()
            guardar_no_github()
            ult_git = time.monotonic()
        enviadas_volta = list(frente or [])
        t_volta, n_avisados = time.monotonic(), len(avisados)
        try:
            barradas.CANDS.clear()
            _listas_juntas(cfg)
            al = checar(cfg, fav, avisados)
            acompanhar.marcar(al)
            if cfg.get("aovivo_nba", True):
                try:
                    _vagas_nba(por_jogo_nba)
                    coletor.CHEIOS.clear()
                    coletor.CHEIOS.update(str(i) for i, n in por_jogo_nba.items() if n >= int(cfg.get("basquete_max_jogo", 2)))
                    if frente is None:
                        al += aovivo_nba.checar(cfg, avisados, por_jogo_nba)
                    if cfg.get("aovivo_euroleague", True):
                        al += aovivo_nba.checar(cfg, avisados, por_jogo_nba, "euroleague")
                        al += el_gatilho.checar(cfg, aovivo_nba._ULTIMA.get("euroleague"), avisados, _ler(PLAN_AV, []))  # handicap pela nossa conta, dos 30 aos 37 min
                    acompanhar.marcar(al)
                except Exception as ex:
                    print(f"nba ao vivo: {ex}", flush=True)
                    turno.falhou()
            try:  # preço velho: as melhores ganham uma segunda chance com o preço de agora (até N por dia)
                planilha = _ler(PLAN_AV, []) if al or barradas.CANDS else []
                al = [x for x in al if not confirmar.repetida(x[0], [p for p in planilha if p.get("confirmada")])]
                novas = confirmar.tentar(cfg, barradas.CANDS, planilha + [x[0] for x in al],
                                         bot.ler_planilha() if barradas.CANDS else [])
                for linha, _ in novas:
                    barradas.FILA[:] = [p for p in barradas.FILA if (p["evento_id"], p["mercado"], p["selecao"], p["detectada"])
                                        != (linha["evento_id"], linha["mercado"], linha["selecao"], linha["detectada"])]
                    if linha["esporte"] == "Basquete":
                        i = int(linha["evento_id"][1:])
                        por_jogo_nba[i] = por_jogo_nba.get(i, 0) + 1
                al += novas
                economia.conferir([x[0] for x in al])
                sombra_espn.conferir([x[0] for x in al])
                gatilho.conferir([x[0] for x in al])
            except Exception as ex:
                print(f"confirmação ao vivo: {type(ex).__name__}", flush=True)
            try:
                if barradas.gravar():
                    print("barradas pela trava do preço velho: anotadas em silêncio", flush=True)
            except Exception as ex:
                print(f"barradas: {ex}", flush=True)
            if al:  # relê a Unibet antes de enviar (e antes do tênis, que não usa a Pinnacle)
                try:
                    al, segura = sincronia.reconferir(cfg, al)
                    if segura:
                        sincronia.liberar(avisados, n_avisados, segura)
                        sincronia.anotar_seguradas(avisados, segura, quase)
                except Exception as ex:
                    print(f"reconferência Unibet: {type(ex).__name__} {ex}", flush=True)
                try:
                    al, duvida = fonte_stats.confirmar(cfg, al, corrigir_stats)
                    if duvida:
                        sincronia.liberar(avisados, n_avisados, duvida)
                        for p, _ in duvida:
                            quase(avisados, f"stats|{p['evento_id']}|{p['mercado']}|{p['selecao']}|{p.get('placar_alerta')}", p, fonte_stats.FILTRO)
                except Exception as ex:
                    print(f"dúvida nas stats: {type(ex).__name__} {ex}", flush=True)
            if frente is not None:
                _ganho_frente(time.monotonic() - t_frente)
            enviadas_volta += despachar(cfg, al, avisados)
            if cfg.get("tenis_ativo", True) and time.monotonic() - ult_tenis > 25:  # ritmo de sempre, mesmo nas olhadas rápidas
                ult_tenis = time.monotonic()
                try:
                    if tenis.rodar_aovivo(cfg, avisados):
                        AVISADOS.write_text(json.dumps(avisados[-2000:]), encoding="utf-8")
                except Exception as ex:
                    print(f"tênis ao vivo: {ex}", flush=True)
        except Exception as e:
            print(f"erro: {e}", flush=True)
            turno.falhou()
        try:
            push_resultados(cfg)
        except Exception as e:  # não marca como enviado: tenta de novo na próxima volta
            print(f"push resultados: {e}", flush=True)
        try:
            telegram_resultados(cfg)
        except Exception as e:
            print(f"resultados no Telegram: {e}", flush=True)
        try:  # depois dos outros alertas, para não atrasar nenhum
            fotos_cantos.gravar(cfg, _K_VOLTA, lambda i: kambi_totais_ao_vivo(i, foto=True), momento)
        except Exception as ex:
            print(f"foto dos cantos: {ex}", flush=True)
        try:  # modo sombra: odd de mais um gol e mais um canto logo que a placa de acréscimos sobe
            placa.rodar(cfg, fotos_cantos.VISTOS, _K_VOLTA, lambda i: kambi_totais_ao_vivo(i, foto=True))
        except Exception as ex:
            print(f"placa (sombra): {type(ex).__name__} {ex}", flush=True)
        try:
            cantos = canto_limite.alertas(cfg, _msg)
            for x in cantos:
                posse.anotar(cfg, x[0], next((h for i, h in HIST.items() if f"k{i}" == x[0].get("evento_id")), None))
            economia.conferir([x[0] for x in cantos])
            sombra_espn.conferir([x[0] for x in cantos])
            gatilho.conferir([x[0] for x in cantos])
            canto_limite.marcar(despachar(cfg, cantos, avisados))
        except Exception as ex:
            cantos = []
            print(f"canto limite (alerta): {ex}", flush=True)
        try:  # teste silencioso, só depois do envio
            canto_confere.conferir(cfg, [x[0] for x in cantos])
        except Exception as ex:
            print(f"canto, conferência: {type(ex).__name__}", flush=True)
        segunda.anotar(cfg, enviadas_volta)
        salvar_movi(segunda.rodada(cfg, avisados), "segunda")  # handicap da NBA que não deu para pegar
        movi.movi_ws.ligar(cfg)       # bet365 direta (config "movi_direto"): preço, placar e relógio na hora
        salvar_movi(movi.rodada(cfg))  # a 2ª consulta à bet365 do que ela não confirmou
        pinnodds.rodar(cfg, enviadas_volta)  # Pinnacle como referência dos alertas do basquete: só anota
        caca.rodar(cfg)  # NBA: a bet365 concorda com o valor que as outras casas mostram? Só anota
        sombra_nba.rodar(cfg)  # modelo novo da NBA: só anota
        if not cfg.get("so_fontes_pagas", False):  # o CS2 só tem fonte grátis
            cs2.em_paralelo(cfg)  # modo oculto: só anota
        coletor.LIDAS.clear()
        if not pressa:
            dur = time.monotonic() - t_volta
        espera = pausa(cfg)
        if espera != ritmo_ant:
            print(f"{datetime.now(timezone.utc):%H:%M} ritmo: {espera} s ({coletor.RITMO['jogos']} jogo(s) em andamento"
                  + (", fonte de odds falhou" if coletor.RITMO["falha"] else "") + ")", flush=True)
            ritmo_ant = espera
        pressa = False
        if cfg.get("sincronia", True) and coletor.RITMO["jogos"] and not coletor.RITMO["falha"]:
            espera, pressa = sincronia.espera(cfg, espera, dur)
        if turno.trocar(cfg, (time.monotonic() - comeco) / 60):  # hora boa para passar o lugar ao próximo turno (turno.py)
            break
        movi.movi_ws.dormir(espera)      # a linha da bet365 mudou com o relógio parado: a conta é refeita já. As outras fontes têm cópia com prazo (fontes.VALE): não gasta mais
    else:
        turno.no_limite(cfg)
    salvar_saude()  # o fim do turno também entra no commit do workflow


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 350)
