"""OddsPapi só no PRÉ-JOGO (pedido do usuário em 24/12/2026): preço de AGORA da própria Pinnacle.

Fresco: nas buscas (bot.py --analisar) troca o preço da cópia grátis pelo de agora. MUDA as apostas; sem cota ou com erro, vale a cópia.
conferir: reconfere as apostas novas que ainda saíram com o preço da cópia.

O coletor lê uma cópia grátis da Pinnacle que pode ter até 15 min; o OddsPapi vê a mudança em menos de 1 s (medido em 24/12/2026).
conferir SÓ ANOTA, em arquivo próprio: não corta aposta, não muda alerta nem planilha. Plano grátis: 250 consultas por mês (zera dia 1º, UTC), uma por até 5 ligas;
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


LIBERADO = [False]        # com "so_fontes_pagas", só o pré-jogo da NBA consulta (nba_pre.py)


def _get(caminho, **p):
    """Resposta da API ou None. O endereço leva a chave: nunca aparece no log."""
    import fontes
    if fontes.SO_PAGAS[0] and not LIBERADO[0]:
        return None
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


def _uso(d, agora):
    dia = agora.astimezone(timezone.utc).date().isoformat()
    if d["uso"].get("dia") != dia:
        d["uso"] = {"dia": dia, "usadas": 0}
    return d["uso"]


def _vale(sport_key):
    """No modelo de 30/12 só o basquete usa a cópia da Pinnacle direta; o preço do futebol já vem do API-Football."""
    import coletor
    return coletor._novas(sport_key.startswith("basketball")) is None


class Fresco:
    """Preço de agora da Pinnacle para coletor.buscar_gratis: 1 consulta por até 5 ligas com jogo na janela."""

    def __init__(self, cfg, completa, agora=None):
        self.cfg, self.agora = cfg, agora or datetime.now(timezone.utc)
        self.ligas, self.trocas, self.cabem, self.feitas = {}, [], 0, 0
        self.jogos = self.odds = self.mudaram = 0
        self.ligado = bool(cfg.get("oddspapi_preco_agora") and os.environ.get("ODDSPAPI_KEY", "").strip())
        if self.ligado:
            d = ler()
            uso = _uso(d, self.agora)
            self.cabem = livres(cfg, uso["usadas"], self.agora)
            if completa:
                uso["busca"] = True
                _gravar(d)
            elif not uso.get("busca") and self.agora.astimezone(timezone.utc).hour < 12:
                self.cabem -= int(cfg.get("oddspapi_reserva_busca", 6))  # guarda para a busca completa das 6h

    def liga(self, sport_key, proximas):
        """{id do jogo na Pinnacle: mercados} da liga, ou {} (vale a cópia)."""
        if not self.ligado or sport_key not in IDS or not _vale(sport_key):
            return {}
        if sport_key in self.ligas:
            return self.ligas[sport_key]
        if self.cabem <= 0:
            return {}
        grupo = [sport_key]
        for sk in proximas:
            if sk in IDS and _vale(sk) and sk not in self.ligas and sk not in grupo:
                grupo.append(sk)
            if len(grupo) == 5:
                break
        d = ler()
        _uso(d, self.agora)["usadas"] += 1
        _gravar(d)  # antes da resposta: consulta com erro também pode ser cobrada
        self.cabem, self.feitas = self.cabem - 1, self.feitas + 1
        r = _get("odds-by-tournaments", tournamentIds=",".join(str(IDS[k]) for k in grupo), bookmaker="pinnacle")
        time.sleep(0.6)
        if not isinstance(r, list):
            self.cabem = 0  # com erro não insiste nesta rodada
            return {}
        for sk in grupo:
            try:
                self.ligas[sk] = converter([j for j in r if j.get("tournamentId") == IDS[sk]])
            except Exception as e:
                print(f"OddsPapi {sk}: {type(e).__name__}", flush=True)
                self.ligas[sk] = {}
        return self.ligas[sport_key]

    def comparar(self, base, copia, novo, of):
        """Anota as odds que só têm valor em um dos dois preços."""
        try:
            import coletor
            from varredura import selecoes
            c, self.jogos = self.cfg, self.jogos + 1
            vale = lambda ev: c["ev_minimo"] <= ev <= c.get("ev_maximo", 0.15)
            for merc, sel, odd in selecoes(base["casa_time"], base["fora_time"], of, base["esporte"] == "Basquete"):
                p = {**base, "mercado": merc, "selecao": sel}
                if coletor.preco_de(merc, novo) != "agora":
                    continue
                a, b = coletor.prob_fechamento(p, copia), coletor.prob_fechamento(p, novo)
                if not a and not b:
                    continue
                self.odds += 1
                if a and b and abs(a - b) < 0.0005:
                    continue
                self.mudaram += 1
                antes, depois = bool(a) and vale(a * odd - 1), bool(b) and vale(b * odd - 1)
                if antes != depois and c["odd_minima"] <= odd <= c["odd_maxima"]:
                    self.trocas.append({**{k: p[k] for k in ("evento_id", "sport_key", "esporte", "liga", "jogo", "casa_time", "fora_time", "inicio", "mercado", "selecao")},
                                        "odd": odd, "tipo": "sumiu" if antes else "apareceu", "ev_copia": round(a * odd - 1, 4) if a else None,
                                        "ev_agora": round(b * odd - 1, 4) if b else None, "stake": c.get("unidade", 100), "em": self.agora.isoformat(timespec="seconds"),
                                        "placar": "", "resultado": "pendente", "lucro": 0, "lucro_unidade": 0})
        except Exception as e:
            print(f"OddsPapi comparar: {type(e).__name__} {e}", flush=True)

    def fechar(self):
        """Guarda as trocas e devolve o texto do log."""
        if not self.ligado:
            return "desligado"
        d = ler()
        tem = {chave(t) for t in d.setdefault("trocas", [])}
        d["trocas"] += [t for t in self.trocas if chave(t) not in tem]
        _gravar(d)
        n = sum(t["tipo"] == "sumiu" for t in self.trocas)
        return (f"{self.feitas} consulta(s), {self.jogos} jogo(s) com o preço de agora; {self.mudaram} de {self.odds} odds com preço justo diferente da cópia; "
                f"valor falso evitado {n}, valor novo {len(self.trocas) - n}; hoje {d['uso'].get('usadas', 0)}")


_PLACARES = {}


def placar_nba(p, agora=None):
    """Reserva da balldontlie nos resultados da NBA (ideia do usuário, 28/12/2026): {"home", "away"} com o placar por quarto, ou None.
    Só vale se os quartos fecham com o total. Gasta 1 consulta pelos jogos do dia e 1 por jogo; nunca a parte do pré-jogo de hoje."""
    from analista import casar
    agora = agora or datetime.now(timezone.utc)
    ini = _ini(p["inicio"])
    if not os.environ.get("ODDSPAPI_KEY", "").strip() or agora < ini + timedelta(hours=3, minutes=30):
        return None
    k = (p["casa_time"], p["fora_time"], p["inicio"])
    if k in _PLACARES:
        return _PLACARES[k]
    d = ler()
    uso = _uso(d, agora)
    if uso.get("placares", 0) >= 8:
        return None

    def pedir(caminho, **q):
        uso["placares"] = uso.get("placares", 0) + 1
        _gravar(d)
        time.sleep(0.6)
        return _get(caminho, **q)
    dia = f"{ini:%Y-%m-%d}"
    if dia not in _PLACARES:
        r = pedir("fixtures", tournamentId=IDS["basketball_nba"], statusId=2, **{"from": f"{ini - timedelta(hours=12):%Y-%m-%dT%H:%M:%SZ}", "to": f"{ini + timedelta(hours=12):%Y-%m-%dT%H:%M:%SZ}"})
        _PLACARES[dia] = r if isinstance(r, list) else []
    j = next((j for j in _PLACARES[dia] if abs((_ini(j["startTime"]) - ini).total_seconds()) <= 3 * 3600 and casar(p["casa_time"], [j.get("participant1Name") or ""], .7)
              and casar(p["fora_time"], [j.get("participant2Name") or ""], .7)), None)
    out = None
    if j and uso.get("placares", 0) < 8:
        s = (pedir("scores", fixtureId=j["fixtureId"]) or {}).get("scores") or {}
        try:
            tot = [int(s["0"][f"participant{n}Score"]) for n in (1, 2)]
            per = [[int(s[q][f"participant{n}Score"]) for q in sorted((x for x in s if x != "0"), key=int)] for n in (1, 2)]
            if all(len(v) >= 4 and sum(v) == t and 50 <= t <= 220 for v, t in zip(per, tot)) and tot[0] != tot[1]:
                out = {l: {"score": t, "linescores": [{"value": x} for x in v[:4]]} for l, t, v in zip(("home", "away"), tot, per)}
        except (KeyError, TypeError, ValueError):
            pass
    _PLACARES[k] = out
    return out


def liquidar_trocas(agora=None):
    import varredura
    d = ler()
    n = varredura.dar_resultado(d.get("trocas") or [], agora or datetime.now(timezone.utc))
    if n:
        _gravar(d)
    return n


def chave(p):
    return f"{p['evento_id']}|{p['mercado']}|{p['selecao']}"


def conferir(cfg, plan, pin_id, agora=None):
    """plan: planilha pré-jogo; pin_id: {evento_id: id do jogo na Pinnacle} da coleta desta rodada. Devolve o texto do log."""
    import coletor
    agora = agora or datetime.now(timezone.utc)
    if not cfg.get("oddspapi_conferir") or not os.environ.get("ODDSPAPI_KEY", "").strip():
        return "desligada"
    d = ler()
    novas = [p for p in plan if p["resultado"] == "pendente" and p.get("sport_key") in IDS and _vale(p["sport_key"]) and p["mercado"] in coletor.MERCADOS_FECH
             and not p.get("versao_modelo") and p.get("preco_pin") != "agora" and p["evento_id"] in pin_id and chave(p) not in d["apostas"] and _ini(p["inicio"]) > agora
             and agora - _ini(p.get("registrada") or p["detectada"]) <= timedelta(minutes=15)]
    if not novas:
        return "nenhuma aposta nova com o preço da cópia, nada gasto"
    _uso(d, agora)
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
    out += [("", False), ("PREÇO JUSTO DO PRÉ-JOGO, por origem (o preço de agora entrou em 24/12/2026 à noite):", True)]
    trocas = d.get("trocas") or []
    for rot, q in (("apostas com o preço de agora", [p for p in plan if p.get("preco_pin") == "agora"]),
                   ("apostas com a cópia (até 15 min) ou de antes", [p for p in plan if p.get("preco_pin") != "agora"]),
                   ("NÃO apostadas: valor só na cópia, evitadas", [t for t in trocas if t["tipo"] == "sumiu"]),
                   ("valor só com o preço de agora", [t for t in trocas if t["tipo"] == "apareceu"])):
        out.append((f"  {rot} ({len(q)} em {len({p['evento_id'] for p in q})} jogo(s)): {relatorio.resumo(q, 100)} | {relatorio.clv(q)}", False))
    return out
