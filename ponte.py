"""Ponte do modelo de 30/12/2026 (decisão do usuário, 28/12/2026): nada de Unibet nem Pinnacle direta. O futebol vem do API-Football e a NBA da
balldontlie, e aqui as respostas viram o MESMO formato que o radar já lê (lista ao vivo e ofertas da Kambi; jogos da Pinnacle). As regras não mudam.

Só traduz: não consulta nada e não decide nada. Quem consulta é api_futebol.py e balldontlie.py. Dado que falta fica de fora, nunca é inventado."""
import re

import coletor

# id da liga no API-Football -> chave da liga no radar (conferidos em 28/12/2026 em /leagues?current=true)
LIGAS = {39: "soccer_epl", 40: "soccer_efl_champ", 140: "soccer_spain_la_liga", 135: "soccer_italy_serie_a", 78: "soccer_germany_bundesliga",
         61: "soccer_france_ligue_one", 88: "soccer_netherlands_eredivisie", 94: "soccer_portugal_primeira_liga", 144: "soccer_belgium_first_div",
         203: "soccer_turkey_super_league", 179: "soccer_spl", 71: "soccer_brazil_campeonato", 128: "soccer_argentina_primera_division",
         253: "soccer_usa_mls", 262: "soccer_mexico_ligamx", 2: "soccer_uefa_champs_league", 3: "soccer_uefa_europa_league",
         848: "soccer_uefa_europa_conference_league", 13: "soccer_conmebol_copa_libertadores", 79: "soccer_germany_bundesliga2", 45: "soccer_fa_cup",
         48: "soccer_england_efl_cup", 143: "soccer_spain_copa_del_rey", 137: "soccer_italy_coppa_italia", 81: "soccer_germany_dfb_pokal",
         66: "soccer_france_coupe_de_france", 96: "soccer_portugal_taca", 90: "soccer_netherlands_knvb_beker", 73: "soccer_brazil_copa_do_brasil",
         147: "soccer_belgium_cup", 206: "soccer_turkey_cup", 307: "soccer_saudi_arabia_pro_league"}
PAIS = {307: "saudi"}  # número que não deu para conferir na documentação (31/12/2026): a liga só vale se o país vier igual


def liga(f):
    """A nossa liga deste jogo do API-Football, ou None."""
    l = f["league"]
    return LIGAS.get(l["id"]) if PAIS.get(l["id"], "") in str(l.get("country")).lower() else None


CAMINHO = {l[3]: l[2] for l in coletor.LIGAS + coletor.LIGAS_BASQ}
PINNACLE = "Pinnacle"
# 1xBet, Dafabet e SBO ficam fora da odd de aposta: a 1xBet oscila ou para (usuário, 28/12/2026)
CASAS_APOSTA = ("Bet365", "Betano", "Unibet", "Betfair", "William Hill", "Betway", "Superbet", "Sportingbet", "Bwin", "Marathonbet", "BetVictor")


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _evento(i, casa, fora, inicio, sk, estado):
    cam = CAMINHO[sk]
    return {"id": i, "name": f"{casa} - {fora}", "homeName": casa, "awayName": fora, "start": inicio, "state": estado,
            "sport": cam.split("/")[0].upper(), "path": [{"termKey": t} for t in cam.split("/")]}


# ---------------------------------------------------------------- futebol: lista ao vivo
ROLANDO = {"1H": ("FIRST_HALF", True), "HT": ("FIRST_HALF", False), "2H": ("SECOND_HALF", True),
           "FT": ("SECOND_HALF", False)}  # FT aparece uma vez, com o relógio parado: é o resultado visto. Prorrogação e pênaltis: fora do método
ESTATS = {"chutes": "Total Shots", "gol": "Shots on Goal", "posse": "Ball Possession", "cantos": "Corner Kicks", "faltas": "Fouls",
          "defesas": "Goalkeeper Saves", "imped": "Offsides", "amar": "Yellow Cards", "verm": "Red Cards"}


def estatisticas(fx):
    """{chutes_c, chutes_f, gol_c, ...}: só os números que vieram. Campo vazio na API (null) não vira zero."""
    out, casa = {}, fx["teams"]["home"]["id"]
    for t in fx.get("statistics") or []:
        lado = "c" if t["team"]["id"] == casa else "f"
        st = {x.get("type"): x.get("value") for x in t.get("statistics") or []}
        for k, nome in ESTATS.items():
            v = _num(str(st.get(nome)).replace("%", ""))
            if v is not None:
                out[f"{k}_{lado}"] = v
    return out


def eventos(fx):
    """[(tipo, minuto, acréscimo, lado)]: gol, amar, verm, sub, var. É a base do acréscimo previsto sem a narração da ESPN."""
    out, casa = [], fx["teams"]["home"]["id"]
    for e in fx.get("events") or []:
        t, d = str(e.get("type")).lower(), str(e.get("detail")).lower()
        tipo = ("gol" if t == "goal" and "missed" not in d else "amar" if t == "card" and d == "yellow card" else "verm" if t == "card"
                else "sub" if t == "subst" else "var" if t == "var" else None)
        x = (e.get("time") or {}).get("elapsed")
        if tipo and x is not None:
            out.append((tipo, int(x), int(e["time"].get("extra") or 0), "c" if (e.get("team") or {}).get("id") == casa else "f"))
    return out


def lista_futebol(fixtures):
    """fixtures (com lances e estatísticas) -> {"events": [...]} como a lista ao vivo da Kambi."""
    out = []
    for fx in fixtures:
        sk, st = liga(fx), fx["fixture"]["status"]
        per, g = ROLANDO.get(st.get("short")), fx.get("goals") or {}
        if not sk or not per or st.get("elapsed") is None or g.get("home") is None or g.get("away") is None:
            continue
        minuto = 45 if st["short"] == "HT" else 90 if st["short"] == "FT" else int(st["elapsed"]) + int(st.get("extra") or 0)
        s, evs = estatisticas(fx), eventos(fx)
        lado = lambda l: {"corners": s.get(f"cantos_{l}"), "yellowCards": sum(e[0] == "amar" and e[3] == l for e in evs),
                          "redCards": max(int(s.get(f"verm_{l}") or 0), sum(e[0] == "verm" and e[3] == l for e in evs))}
        out.append({"event": _evento(fx["fixture"]["id"], fx["teams"]["home"]["name"], fx["teams"]["away"]["name"], fx["fixture"]["date"].replace("+00:00", "Z"), sk, "STARTED"),
                    "liveData": {"matchClock": {"minute": minuto, "second": 0, "periodId": per[0], "running": per[1]},
                                 "score": {"home": str(g["home"]), "away": str(g["away"])}, "statistics": {"football": {"home": lado("c"), "away": lado("f")}}},
                    "betOffers": [], "_stats": s, "_lances": evs})
    return {"events": out}


# ---------------------------------------------------------------- futebol: odds ao vivo
# "Match Corners" e "Total Corners (3 way)" ficam fora: têm a opção "exatamente", e o Over delas não é o do +0,5
VIVO = {"Over/Under Line": "Total Goals", "Match Goals": "Total Goals", "Total Corners": "Total Corners", "Asian Corners": "Total Corners",
        "Over/Under Line (1st Half)": "Total Goals - 1st Half", "Over/Under (1st Half)": "Total Goals - 1st Half",
        "Asian Corners (1st Half)": "Total Corners - 1st Half", "Total Corners (1st Half)": "Total Corners - 1st Half"}


def _oferta(i, rotulo, linha, over, under):
    lados = [(t, o) for t, o in (("OT_OVER", over), ("OT_UNDER", under)) if o and o > 1]
    return {"eventId": i, "criterion": {"label": rotulo}, "outcomes": [{"type": t, "line": round(linha * 1000), "odds": round(o * 1000), "status": "OPEN"} for t, o in lados]}


CANTOS = {}     # jogo -> {"em": hora da odd na fonte, "tem": tempos com mercado de canto, "linhas": {(tempo, linha): Over}}: só o canto limite usa
TRES = {"Match Corners": "FT", "Total Corners (3 way) (1st Half)": "1T"}


def _cantos(x):
    """Over ,5 tirado dos mercados de 3 opções: "Over 6" = 7 ou mais = Over 6,5; "Exactly 7" + "Over 7" juntos = também Over 6,5."""
    g = {"em": x.get("update"), "tem": set(), "linhas": {}}
    for m in x.get("odds") or []:
        nome = m.get("name") or ""
        if "Corners" in nome and "1st Half" in nome and "Handicap" not in nome and "1x2" not in nome and not re.match("Home|Away|Extra", nome):
            g["tem"].add("1T")
        if nome not in TRES:
            continue
        por = {}
        for v in m.get("values") or []:
            l, o = _num(v.get("handicap")), _num(v.get("odd"))
            if l is not None and l % 1 == 0 and o and o > 1 and not v.get("suspended"):
                por.setdefault(l, {})[str(v.get("value")).split(" ")[0]] = o
        for l, d in por.items():
            if d.get("Over"):
                g["linhas"][TRES[nome], l + .5] = d["Over"]
        for l, d in por.items():
            if d.get("Over") and d.get("Exactly"):
                g["linhas"].setdefault((TRES[nome], l - .5), 1 / (1 / d["Over"] + 1 / d["Exactly"]))
    return g


def resultado_futebol(x, placar=None):
    """Vitória, empate e derrota (tempo normal) de um item de /odds/live: {"home", "draw", "away"}, ou {} sem os três abertos. Mesmas travas de odds_futebol."""
    st = x.get("status") or {}
    dela = tuple((x.get("teams") or {}).get(k, {}).get("goals") for k in ("home", "away"))
    if (placar and None not in dela and dela != placar) or st.get("stopped") or st.get("blocked") or st.get("finished"):
        return {}
    m = next((m for m in x.get("odds") or [] if m.get("name") == "Fulltime Result"), {})
    o = {str(v.get("value")).lower(): _num(v.get("odd")) for v in m.get("values") or [] if not v.get("suspended")}
    return {k: o[k] for k in ("home", "draw", "away")} if all((o.get(k) or 0) > 1 for k in ("home", "draw", "away")) else {}


def odds_futebol(x, placar=None):
    """Um item de /odds/live -> {"betOffers": [...]} da Kambi. Só linhas ,5 abertas com os dois lados; jogo parado ou bloqueado: nada."""
    st, i, por = x.get("status") or {}, x["fixture"]["id"], {}
    dela = tuple((x.get("teams") or {}).get(k, {}).get("goals") for k in ("home", "away"))
    CANTOS.pop(i, None)
    if placar and None not in dela and dela != placar:
        return {"betOffers": []}                 # preço de antes (ou depois) do gol: placares diferentes nas duas respostas
    if st.get("stopped") or st.get("blocked") or st.get("finished"):
        return {"betOffers": []}
    CANTOS[i] = _cantos(x)
    for m in x.get("odds") or []:
        rot, linhas = VIVO.get(m.get("name")), {}
        for v in m.get("values") or [] if rot else ():
            l, o = _num(v.get("handicap")), _num(v.get("odd"))
            if l is not None and l % 1 == .5 and o and not v.get("suspended") and v.get("value") in ("Over", "Under"):
                linhas.setdefault(l, {})[v["value"]] = o
        for l, d in linhas.items():
            if len(d) == 2:
                por.setdefault((rot, l), d)      # o primeiro mercado que trouxe a linha
    return {"betOffers": [_oferta(i, rot, l, d["Over"], d["Under"]) for (rot, l), d in sorted(por.items())]}


# ---------------------------------------------------------------- futebol: odds do pré-jogo
_LINHA = re.compile(r"^(Over|Under|Home|Away) ([+-]?\d+(?:\.\d+)?)$")


def _mercados(b):
    """Uma casa de /odds -> no formato de coletor.pinnacle. Handicap: a API escreve os DOIS lados com a linha do mandante."""
    j = {"h2h": {}, "totals": {}, "escanteios": {}, "spreads": {}, "parciais": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
    tot = {5: j["totals"], 45: j["escanteios"], 6: (1, None), 16: (0, "home"), 17: (0, "away")}
    for m in b.get("bets") or []:
        vs = {str(v["value"]): _num(v["odd"]) for v in m.get("values") or []}
        if m["id"] in (1, 13):
            d = {{"Home": "home", "Draw": "draw", "Away": "away"}.get(k): o for k, o in vs.items()}
            if len(d) == 3 and None not in d and None not in d.values():
                j["h2h" if m["id"] == 1 else "h2h_1t"] = d
        elif m["id"] == 8 and vs.get("Yes") and vs.get("No"):
            j["btts"] = {"Sim": vs["Yes"], "Não": vs["No"]}
        elif m["id"] in tot or m["id"] in (4, 19):
            por = {}
            for k, o in vs.items():
                z = _LINHA.match(k)
                if z and o:
                    por.setdefault(float(z[2]), {})[z[1].lower()] = o
            por = {l: d for l, d in por.items() if len(d) == 2}
            alvo = j["spreads"] if m["id"] == 4 else j["spreads_1t"] if m["id"] == 19 else tot[m["id"]]
            if por:
                (j["parciais"].setdefault(alvo, {}) if isinstance(alvo, tuple) else alvo).update(por)
    return j


def pre_futebol(x):
    """Um item de /odds -> (mercados da Pinnacle ou None, {casa: mercados} das casas em que se pode apostar)."""
    por = {b["name"]: _mercados(b) for b in x.get("bookmakers") or [] if b.get("name") == PINNACLE or b.get("name") in CASAS_APOSTA}
    return por.pop(PINNACLE, None), por


# ---------------------------------------------------------------- NBA
def _relogio(j):
    """(minutos jogados, rodando) do jogo da balldontlie, ou None. Relógio "Q3 5:21", "5:21" ou "Q3 0:32.4"; intervalo sem relógio."""
    q, txt = j.get("period") or 0, f"{j.get('time') or ''} {j.get('status') or ''}"
    if not 1 <= q <= 4 or "final" in txt.lower():
        return None
    if "half" in txt.lower() and "1st" not in txt.lower() and "2nd" not in txt.lower():
        return 24.0, False
    m = re.search(r"(\d{1,2}):(\d{2})(?:\.\d+)?", str(j.get("time") or ""))
    if not m:
        return (q * 12.0, False) if "end" in txt.lower() else None
    resta = int(m[1]) + int(m[2]) / 60
    return ((q - 1) * 12 + 12 - resta, resta > 0) if resta <= 12 else None


def lista_nba(jogos):
    out = []
    for j in jogos:
        r = _relogio(j)
        if r is None or j.get("home_team_score") is None or j.get("visitor_team_score") is None:
            continue
        seg = round(r[0] * 60)
        out.append({"event": _evento(j["id"], j["home_team"]["full_name"], j["visitor_team"]["full_name"], j["datetime"].replace(".000Z", "Z"), "basketball_nba", "STARTED"),
                    "liveData": {"matchClock": {"minute": seg // 60, "second": seg % 60, "periodId": f"QUARTER{j['period']}", "running": r[1]},
                                 "score": {"home": str(j["home_team_score"]), "away": str(j["visitor_team_score"])}}, "betOffers": []})
    return {"events": out}


def _dec(a):
    a = _num(a)
    return coletor._dec(a) if a and abs(a) >= 100 else None


def odds_nba(itens, casas=("betrivers",)):
    """Itens de /v2/odds de UM jogo -> {"betOffers": [...]} da primeira casa de `casas` que tiver odds."""
    for casa in casas:
        x = next((i for i in itens if i.get("vendor") == casa), None)
        if not x:
            continue
        i, out = x["game_id"], []
        for t in [x] + list(x.get("alternate_totals") or []):
            l, o, u = _num(t.get("total_value")), _dec(t.get("total_over_odds")), _dec(t.get("total_under_odds"))
            if l and o and u:
                out.append(_oferta(i, "Total Points - Including Overtime", l, o, u))
        for t in [x] + list(x.get("alternate_spreads") or []):
            l, h, a = _num(t.get("spread_home_value")), _dec(t.get("spread_home_odds")), _dec(t.get("spread_away_odds"))
            if l is not None and h and a:
                out.append({"eventId": i, "criterion": {"label": "Point Spread - Including Overtime"},
                            "outcomes": [{"type": "OT_ONE", "line": round(l * 1000), "odds": round(h * 1000), "status": "OPEN"},
                                         {"type": "OT_TWO", "line": round(-l * 1000), "odds": round(a * 1000), "status": "OPEN"}]})
        h, a = _dec(x.get("moneyline_home_odds")), _dec(x.get("moneyline_away_odds"))
        if h and a:
            out.append({"eventId": i, "criterion": {"label": "Moneyline - Including Overtime"},
                        "outcomes": [{"type": "OT_ONE", "odds": round(h * 1000), "status": "OPEN"}, {"type": "OT_TWO", "odds": round(a * 1000), "status": "OPEN"}]})
        if out:
            return {"betOffers": out, "casa": casa, "atualizada": x.get("updated_at")}
    return {"betOffers": []}


def idade_odds(resposta, agora):
    """Segundos desde que a casa mexeu nestas odds, ou None se a balldontlie não disser."""
    from datetime import datetime
    try:
        return (agora - datetime.fromisoformat(str(resposta["atualizada"]).replace("Z", "+00:00"))).total_seconds()
    except (KeyError, ValueError, TypeError):
        return None
