"""ESPN fora do modelo de 30/12/2026 (pedido do usuário, 28/12/2026: "tire a ESPN e me avise se a balldontlie falhar").

Toda consulta à ESPN passa por uma porta só (espn.pegar). Com "fontes_diretas": false ela é atendida aqui, com o API-Football (futebol) e a
balldontlie (NBA) escritos no MESMO formato da ESPN, então quem lê não muda. O que nenhuma das duas cobre é recusado: nada sai para a ESPN, nem de
reserva. Os ids levam uma letra ("a" = API-Football, "b" = balldontlie) para nunca se confundirem com os da ESPN guardados na nossa base."""
import json
import re
import time
from datetime import datetime, timedelta, timezone

import analista
import api_futebol
import balldontlie
import coletor

_COPIA = {}                       # url -> (vence, corpo)
_SITE = r"https://site\.api\.espn\.com/apis/(?:site/)?v2/sports/"
ESTATS = {"totalShots": "Total Shots", "shotsOnTarget": "Shots on Goal", "wonCorners": "Corner Kicks", "foulsCommitted": "Fouls", "possessionPct": "Ball Possession"}
FIM = {"FT": "STATUS_FULL_TIME", "AET": "STATUS_FINAL_AET", "PEN": "STATUS_FINAL_PEN"}
FORA = {"PST": "STATUS_POSTPONED", "CANC": "STATUS_CANCELED", "ABD": "STATUS_ABANDONED", "AWD": "STATUS_FORFEIT", "WO": "STATUS_FORFEIT"}
ANO_CIVIL = ("bra.", "arg.", "usa.", "conmebol.")   # temporada = ano do calendário; as outras viram em julho


def _ligas():
    """liga da ESPN ("eng.1") -> id no API-Football."""
    import ponte
    return {analista.ESPN[sk].split("/")[1]: i for i, sk in ponte.LIGAS.items() if sk in analista.ESPN}


def _temporada(slug, ano, mes):
    return ano if slug.startswith(ANO_CIVIL) or mes >= 7 else ano - 1


def _tem(r, quem):
    if r is None:
        raise coletor.EmDescanso(f"{quem} sem resposta agora")
    return r


# ---------------------------------------------------------------- futebol
def _estado(f):
    s = f["fixture"]["status"]["short"]
    return {"completed": s in FIM or s in ("AWD", "WO"), "name": FIM.get(s) or FORA.get(s) or "STATUS_SCHEDULED",
            "state": "post" if s in FIM or s in FORA else "pre" if s in ("NS", "TBD") else "in"}


def _estatisticas(f):
    """{id do time: [{"name", "displayValue"}]}. Campo vazio num jogo que TEM estatística é zero (a API escreve null), mas só se o outro time tiver o número."""
    bruto = {t["team"]["id"]: {x["type"]: x["value"] for x in t.get("statistics") or []} for t in f.get("statistics") or []}
    if len(bruto) != 2:
        return {}
    out = {i: [] for i in bruto}
    for nome, tipo in ESTATS.items():
        vs = {i: str(b[tipo]).replace("%", "") if b.get(tipo) is not None else None for i, b in bruto.items()}
        if any(v is not None for v in vs.values()):
            for i, v in vs.items():
                out[i].append({"name": nome, "displayValue": v if v is not None else "0"})
    return out


def _lances(f):
    """Gols e cartões no formato "details". O gol contra vai para o lado que fecha a conta com o placar."""
    casa, fora = f["teams"]["home"]["id"], f["teams"]["away"]["id"]
    evs, out = f.get("events") or [], []
    gols = [e for e in evs if e.get("type") == "Goal" and "missed" not in str(e.get("detail")).lower() and "shootout" not in str(e.get("comments")).lower()]
    outro = lambda i: fora if i == casa else casa
    conta = lambda troca: [sum((outro(e["team"]["id"]) if troca and e["detail"] == "Own Goal" else e["team"]["id"]) == t for e in gols) for t in (casa, fora)]
    placar = [f["goals"]["home"] or 0, f["goals"]["away"] or 0]
    troca = next((t for t in (False, True) if conta(t) == placar), None)
    rel = lambda e: {"displayValue": f"{e['time']['elapsed']}'" + (f"+{e['time']['extra']}'" if e["time"].get("extra") else "")}
    if troca is not None:         # lances que não fecham com o placar ficam de fora
        out += [{"scoringPlay": True, "team": {"id": f"a{outro(e['team']['id']) if troca and e['detail'] == 'Own Goal' else e['team']['id']}"}, "clock": rel(e)} for e in gols]
    out += [{"yellowCard": e["detail"] == "Yellow Card", "redCard": e["detail"] != "Yellow Card", "team": {"id": f"a{e['team']['id']}"}, "clock": rel(e)}
            for e in evs if e.get("type") == "Card" and e.get("team")]
    return out


def _tempos(f, lado):
    """Gols por tempo: 1º, 2º e, com prorrogação, o 3º (a ESPN escreve igual)."""
    s = f.get("score") or {}
    v = lambda k: (s.get(k) or {}).get(lado)
    if v("halftime") is None or v("fulltime") is None:
        return []
    return [{"value": x, "displayValue": str(x)} for x in [v("halftime"), v("fulltime") - v("halftime")] + ([v("extratime")] if v("extratime") is not None else [])]


def _comp(f):
    st = _estatisticas(f)
    return {"status": {"type": _estado(f)}, "attendance": 0, "details": _lances(f),
            "competitors": [{"homeAway": k, "score": str(f["goals"][k] or 0), "linescores": _tempos(f, k), "statistics": st.get(f["teams"][k]["id"], []),
                             "team": {"id": f"a{f['teams'][k]['id']}", "displayName": f["teams"][k]["name"]}} for k in ("home", "away")]}


def _evento(f):
    c = _comp(f)
    return {"id": f"a{f['fixture']['id']}", "date": f["fixture"]["date"][:16] + "Z", "status": c["status"], "competitions": [c],
            "shortName": f"{f['teams']['away']['name']} @ {f['teams']['home']['name']}"}


def _mes_futebol(slug, ano, mes, completo):
    import ponte
    liga = _ligas().get(slug)
    if not liga:
        raise coletor.EmDescanso(f"{slug}: liga sem fonte no modelo novo")
    fim = datetime(ano + mes // 12, mes % 12 + 1, 1) - timedelta(days=1)
    fs = _tem(api_futebol.pegar("fixtures", league=liga, season=_temporada(slug, ano, mes), **{"from": f"{ano}-{mes:02d}-01", "to": f"{fim:%Y-%m-%d}"}), "API-Football")
    if fs and not ponte.liga(fs[0]):
        raise coletor.EmDescanso(f"{slug}: o número {liga} é de outra liga no API-Football")
    prontos = [f["fixture"]["id"] for f in fs if f["fixture"]["status"]["short"] in FIM] if completo else []
    cheios = {f["fixture"]["id"]: f for f in _tem(api_futebol.ao_vivo(prontos), "API-Football")} if prontos else {}
    return {"events": [_evento(cheios.get(f["fixture"]["id"], f)) for f in fs]}


def _dia_futebol(slug, dia):
    import fontes
    liga = _ligas().get(slug)
    return {"events": [_evento(f) for f in fontes.agenda(f"{dia[:4]}-{dia[4:6]}-{dia[6:]}") if f["league"]["id"] == liga]}


def _ficha_futebol(i):
    f = next(iter(_tem(api_futebol.pegar("fixtures", True, id=i), "API-Football")), None)
    if not f:
        raise coletor.EmDescanso("jogo não achado no API-Football")
    c, st = {**_comp(f), "date": f["fixture"]["date"]}, _estatisticas(f)
    time_ = {f"a{f['teams'][k]['id']}": f["teams"][k]["name"] for k in ("home", "away")}
    out = {"header": {"competitions": [c]}, "commentary": [], "gameInfo": {"officials": [{"displayName": f["fixture"]["referee"].split(",")[0]}] if f["fixture"].get("referee") else []},
           "boxscore": {"teams": [{"team": {"id": f"a{t}", "displayName": time_[f"a{t}"]}, "statistics": s} for t, s in st.items()]},
           "rosters": [{"team": {"displayName": l["team"]["name"]}, "roster": [{"athlete": {"displayName": x["player"]["name"]}, "starter": True} for x in l.get("startXI") or []]}
                       for l in f.get("lineups") or []]}
    if c["status"]["type"]["state"] == "pre":      # desfalques: 1 pedido a mais, só antes do jogo
        por = {}
        for x in api_futebol.pegar("injuries", fixture=i) or []:
            sit = "Out" if x["player"].get("type") == "Missing Fixture" else "Day-To-Day"
            por.setdefault(x["team"]["name"], []).append({"athlete": {"displayName": x["player"]["name"]}, "status": sit, "details": {"type": x["player"].get("reason")}})
        out["injuries"] = [{"team": {"displayName": t}, "injuries": v} for t, v in por.items()]
    return out


def _tabela_futebol(slug):
    liga, t = _ligas().get(slug), datetime.now(timezone.utc)
    if not liga:
        raise coletor.EmDescanso(f"{slug}: liga sem fonte no modelo novo")
    r = _tem(api_futebol.pegar("standings", league=liga, season=_temporada(slug, t.year, t.month)), "API-Football")
    grupos = r[0]["league"]["standings"] if r else []
    return {"children": [{"standings": {"entries": [{
        "team": {"displayName": e["team"]["name"]}, "note": {"description": e.get("description") or ""},
        "stats": [{"name": n, "value": v} for n, v in (("rank", e["rank"]), ("points", e["points"]), ("gamesPlayed", e["all"]["played"]),
                                                       ("pointsFor", e["all"]["goals"]["for"]), ("pointsAgainst", e["all"]["goals"]["against"]))]} for e in g]}} for g in grupos]}


# ---------------------------------------------------------------- NBA
def _evento_nba(j):
    fim = balldontlie._fim(j)
    lado = lambda k, l: {"homeAway": k, "score": str(j.get(f"{l}_team_score") or 0), "team": {"id": f"b{j[f'{l}_team']['id']}", "displayName": j[f"{l}_team"]["full_name"]},
                         "linescores": [{"value": j[c], "displayValue": str(j[c])} for c in [f"{l}_q{i}" for i in range(1, 5)] + [f"{l}_ot{i}" for i in range(1, 4)] if j.get(c) is not None]}
    st = {"type": {"completed": fim, "name": "STATUS_FINAL" if fim else "STATUS_SCHEDULED", "state": "post" if fim else "in" if j.get("period") else "pre"}}
    return {"id": f"b{j['id']}", "date": j["datetime"][:16] + "Z", "season": {"type": 3 if j.get("postseason") else 2}, "status": st,
            "shortName": f"{j['visitor_team']['full_name']} @ {j['home_team']['full_name']}", "competitions": [{"status": st, "competitors": [lado("home", "home"), lado("away", "visitor")]}]}


def _placar_nba(dates):
    if len(dates) == 8:
        a = b = f"{dates[:4]}-{dates[4:6]}-{dates[6:]}"
    else:
        ano, mes = int(dates[:4]), int(dates[4:6])
        a, b = f"{ano}-{mes:02d}-01", f"{datetime(ano + mes // 12, mes % 12 + 1, 1) - timedelta(days=1):%Y-%m-%d}"
    js = _tem(balldontlie.tudo(f"/v1/games?start_date={a}&end_date={b}"), "balldontlie")
    return {"events": [_evento_nba(j) for j in js if j.get("datetime") and not j.get("postponed")]}


def _ficha_nba(i):
    """Números de cada time somados pelos jogadores."""
    por = {}
    for x in _tem(balldontlie.tudo(f"/v1/stats?game_ids[]={i}"), "balldontlie"):
        t = por.setdefault(x["team"]["id"], {})
        for k in ("fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "reb", "ast", "turnover"):
            t[k] = t.get(k, 0) + (x.get(k) or 0)
    est = lambda t: [("fieldGoalsMade-fieldGoalsAttempted", f"{t['fgm']}-{t['fga']}"), ("threePointFieldGoalsMade-threePointFieldGoalsAttempted", f"{t['fg3m']}-{t['fg3a']}"),
                     ("freeThrowsMade-freeThrowsAttempted", f"{t['ftm']}-{t['fta']}"), ("offensiveRebounds", str(t["oreb"])), ("totalRebounds", str(t["reb"])),
                     ("assists", str(t["ast"])), ("turnovers", str(t["turnover"]))]
    return {"boxscore": {"teams": [{"team": {"id": f"b{i}"}, "statistics": [{"name": n, "displayValue": v} for n, v in est(t)]} for i, t in por.items()]}}


def _tabela_nba():
    t = datetime.now(timezone.utc)
    ent = {"East": [], "West": []}
    for x in _tem(balldontlie.tudo(f"/v1/standings?season={t.year if t.month >= 9 else t.year - 1}"), "balldontlie"):
        ent.setdefault(x["team"]["conference"], []).append({"team": {"displayName": x["team"]["full_name"]}, "stats": [
            {"name": n, "value": v} for n, v in (("playoffSeed", x["conference_rank"]), ("wins", x["wins"]), ("losses", x["losses"]))]})
    return {"children": [{"name": {"East": "Eastern Conference", "West": "Western Conference"}.get(c, c), "standings": {"entries": e}} for c, e in ent.items() if e]}


# ---------------------------------------------------------------- a porta
def _responder(url):
    if m := re.match(_SITE + r"soccer/([\w.]+)/(\w+)(?:\?(.*))?$", url):
        slug, pagina, q = m[1], m[2], m[3] or ""
        if pagina == "standings":
            return _tabela_futebol(slug), 3 * 3600
        if pagina == "summary" and (i := re.search(r"event=a(\d+)", q)):
            d = _ficha_futebol(int(i[1]))
            c = d["header"]["competitions"][0]
            # jogo que acabou agora: escanteios e chutes ainda podem ser corrigidos (aovivo._numeros_firmes lê de novo)
            recente = datetime.now(timezone.utc) - datetime.fromisoformat(c["date"]) < timedelta(hours=3, minutes=15)
            return d, 1800 if c["status"]["type"]["completed"] and not recente else 50
        if pagina == "scoreboard" and (d := re.search(r"dates=(\d{8})(?:&|$)", q)):
            return _dia_futebol(slug, d[1]), 600
        if pagina == "scoreboard" and (d := re.search(r"dates=(\d{4})(\d\d)(?:&|$)", q)):
            return _mes_futebol(slug, int(d[1]), int(d[2]), "limit=1000" in q), 6 * 3600
    elif m := re.match(_SITE + r"basketball/nba/(\w+)(?:\?(.*))?$", url):
        pagina, q = m[1], m[2] or ""
        if pagina == "standings":
            return _tabela_nba(), 6 * 3600
        if pagina == "summary" and (i := re.search(r"event=b(\d+)", q)):
            return _ficha_nba(int(i[1])), 600
        if pagina == "scoreboard" and (d := re.search(r"dates=(\d{8}|\d{6})(?:&|$)", q)):
            return _placar_nba(d[1]), 600
    raise coletor.EmDescanso("ESPN desligada no modelo novo")


def pegar(url):
    """No lugar de espn.pegar: o corpo da página, montado com as fontes novas."""
    c = _COPIA.get(url)
    if c and time.monotonic() < c[0]:
        return c[1]
    d, vale = _responder(url)
    for k in [k for k, v in _COPIA.items() if v[0] <= time.monotonic()]:
        _COPIA.pop(k, None)
    corpo = json.dumps(d).encode()
    _COPIA[url] = (time.monotonic() + vale, corpo)
    return corpo


def falhando():
    """Alguma fonte nova está parada? Quem confere resultado espera, em vez de marcar "sem placar"."""
    return api_futebol.em_descanso() or api_futebol._EST["seguidas"] > 0 or balldontlie._EST["seguidas"] > 0
