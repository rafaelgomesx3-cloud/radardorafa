"""OddsPapi só no PRÉ-JOGO (pedido do usuário em 24/12/2026): reconfere o preço da própria Pinnacle nas apostas novas.

O coletor lê uma cópia grátis da Pinnacle que pode ter até 15 min; o OddsPapi vê a mudança em menos de 1 s (medido em 24/12/2026).
Para cada aposta que acabou de entrar na planilha, anota se o valor continua com o preço de agora. SÓ ANOTA, em arquivo próprio:
não corta aposta, não muda alerta nem planilha. Plano grátis: 250 consultas por mês (zera dia 1º, UTC), uma por até 5 ligas;
sem aposta nova não gasta. Sem chave, sem cota ou com erro, o radar segue igual."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://api.oddspapi.io/v4"
RAIZ = Path(__file__).resolve().parent
ARQ = RAIZ / "dados" / "conferencia_pinnacle.json"  # {"uso": {...}, "apostas": {chave: conferência}}
MERCADOS = RAIZ / "oddspapi_mercados.json"  # id do mercado -> [campo, (período, lado), linha, {id do resultado: lado}]
# campeonatos (ids de 24/12/2026); Brasileirão, MLS, Argentina, Libertadores e Conference estavam sem jogos e ficam sem conferência.
# Para atualizar: workflow "Teste do OddsPapi" com casa = catalogo
IDS = {"soccer_epl": 17, "soccer_efl_champ": 18, "soccer_spain_la_liga": 8, "soccer_italy_serie_a": 23, "soccer_germany_bundesliga": 35,
       "soccer_france_ligue_one": 34, "soccer_netherlands_eredivisie": 37, "soccer_portugal_primeira_liga": 238, "soccer_belgium_first_div": 38,
       "soccer_turkey_super_league": 52, "soccer_spl": 36, "soccer_mexico_ligamx": 27464, "soccer_uefa_champs_league": 7,
       "soccer_uefa_europa_league": 679, "soccer_germany_bundesliga2": 44, "soccer_fa_cup": 19, "soccer_england_efl_cup": 21,
       "soccer_spain_copa_del_rey": 329, "soccer_italy_coppa_italia": 328, "soccer_germany_dfb_pokal": 217,
       "soccer_france_coupe_de_france": 335, "soccer_portugal_taca": 336, "soccer_netherlands_knvb_beker": 330,
       "soccer_brazil_copa_do_brasil": 373, "soccer_belgium_cup": 326, "soccer_turkey_cup": 96,
       "basketball_nba": 132, "basketball_euroleague": 138}


def _ini(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _get(caminho, **p):
    """Resposta da API ou None. O endereço leva a chave: nunca aparece no log."""
    p["apiKey"] = os.environ.get("ODDSPAPI_KEY", "").strip()
    req = urllib.request.Request(f"{API}/{caminho}?{urllib.parse.urlencode(p, safe=',')}",
                                 headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        print(f"OddsPapi {caminho}: HTTP {e.code}", flush=True)
    except Exception as e:
        print(f"OddsPapi {caminho}: {type(e).__name__}", flush=True)
    return None


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"uso": {}, "apostas": {}}


def _gravar(d):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def livres(cfg, usadas_hoje, agora):
    """Consultas que cabem agora: o que resta no mês dividido pelos dias até zerar (a sobra passa adiante), com teto por dia."""
    import calendar
    s = next((x for x in (_get("account") or {}).get("subscriptions") or [] if x.get("is_active")), {})  # não é cobrada
    resta = max(0, int(s.get("request_limit") or 0) - int(s.get("request_count") or 0))
    d = agora.astimezone(timezone.utc)
    dias = calendar.monthrange(d.year, d.month)[1] - d.day + 1
    return max(0, min(resta, min((resta + usadas_hoje) // dias, int(cfg.get("oddspapi_dia_max", 30))) - usadas_hoje))


def converter(jogos, por_fixture=False):
    """Resposta de odds-by-tournaments no formato de coletor.pinnacle: {id do jogo na Pinnacle (ou no OddsPapi): mercados}."""
    mapa, out = json.loads(MERCADOS.read_text(encoding="utf-8")), {}
    for j in jogos:
        b = next(iter((j.get("bookmakerOdds") or {}).values()), None)
        if not b or b.get("suspended") or b.get("bookmakerIsActive") is False:
            continue
        g = {c: {} for c in ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")}
        for mid, m in (b.get("markets") or {}).items():
            if mid not in mapa or m.get("marketActive") is False:
                continue
            campo, chave, linha, lados = mapa[mid]
            d = {}
            for oid, o in (m.get("outcomes") or {}).items():
                p = (o.get("players") or {}).get("0") or {}
                if oid in lados and p.get("active") and (p.get("price") or 0) > 1:
                    d[lados[oid]] = p["price"]
            if len(d) != len(lados):
                continue  # sem todos os lados não dá para tirar a margem
            if campo in ("h2h", "h2h_1t", "btts"):
                g[campo] = d
            elif campo == "parciais":
                g[campo].setdefault((chave[0], chave[1]), {})[float(linha)] = d
            else:
                g[campo][float(linha) + 0.0] = d
        out[j.get("fixtureId") if por_fixture else str(b.get("bookmakerFixtureId"))] = g
    return out


def chave(p):
    return f"{p['evento_id']}|{p['mercado']}|{p['selecao']}"


def conferir(cfg, plan, pin_id, agora=None):
    """plan: planilha pré-jogo; pin_id: {evento_id: id do jogo na Pinnacle} da coleta desta rodada. Devolve o texto do log."""
    import coletor
    agora = agora or datetime.now(timezone.utc)
    if not cfg.get("oddspapi_conferir") or not os.environ.get("ODDSPAPI_KEY", "").strip():
        return "desligada"
    d = ler()
    novas = [p for p in plan if p["resultado"] == "pendente" and p.get("sport_key") in IDS and p["mercado"] in coletor.MERCADOS_FECH
             and not p.get("versao_modelo") and p["evento_id"] in pin_id and chave(p) not in d["apostas"] and _ini(p["inicio"]) > agora
             and agora - _ini(p.get("registrada") or p["detectada"]) <= timedelta(minutes=15)]
    if not novas:
        return "nenhuma aposta nova, nada gasto"
    dia = agora.astimezone(timezone.utc).date().isoformat()
    if d["uso"].get("dia") != dia:
        d["uso"] = {"dia": dia, "usadas": 0}
    ligas = sorted({p["sport_key"] for p in novas}, key=lambda k: min(p["inicio"] for p in novas if p["sport_key"] == k))
    grupos, cabem, feitas, durou, sumiu = [ligas[i:i + 5] for i in range(0, len(ligas), 5)], livres(cfg, d["uso"]["usadas"], agora), 0, 0, 0
    for g in grupos[:cabem]:
        d["uso"]["usadas"] += 1
        feitas += 1
        _gravar(d)  # antes da resposta: consulta com erro também pode ser cobrada
        r = _get("odds-by-tournaments", tournamentIds=",".join(str(IDS[k]) for k in g), bookmaker="pinnacle")
        if not isinstance(r, list):
            break
        jogos = converter(r)
        for p in (x for x in novas if x["sport_key"] in g):
            try:
                pr = coletor.prob_fechamento(p, jogos[str(pin_id[p["evento_id"]])])
            except Exception:
                pr = None
            antes = p["ev_pinnacle"] if p.get("ev_pinnacle") is not None else p["ev"]
            d["apostas"][chave(p)] = {"em": agora.isoformat(timespec="seconds"), "ev_antes": round(antes, 4),
                                      **({"ev_agora": round(pr * p["odd"] - 1, 4), "durou": pr * p["odd"] > 1} if pr else {"ev_agora": None, "durou": None})}
            durou, sumiu = durou + bool(pr and pr * p["odd"] > 1), sumiu + bool(pr and pr * p["odd"] <= 1)
        _gravar(d)
        time.sleep(0.6)  # limite deles: 0,5 s entre consultas
    return f"{len(novas)} aposta(s) nova(s): valor continua em {durou}, sumiu em {sumiu}, sem a linha {len(novas) - durou - sumiu}; {feitas} consulta(s), hoje {d['uso']['usadas']}"


def resumo(plan):
    """Linhas do relatório local: as apostas cujo valor sumiu com o preço de agora dão mesmo menos lucro?"""
    import relatorio
    d = ler()
    com = [(p, d["apostas"][chave(p)]) for p in plan if chave(p) in d["apostas"]]
    out = [("", False), (f"PREÇO DA PINNACLE RECONFERIDO na hora da aposta ({len(com)} no pré-jogo; só anotação):", True)]
    for rot, v in (("valor continuava", True), ("valor tinha sumido", False), ("linha fora do ar", None)):
        q = [p for p, c in com if c["durou"] is v]
        out.append((f"  {rot} ({len(q)} em {len({p['evento_id'] for p in q})} jogo(s)): {relatorio.resumo(q, 100)} | {relatorio.clv(q)}", False))
    return out
