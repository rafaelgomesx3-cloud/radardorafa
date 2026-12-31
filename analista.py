"""Analista automático (custo zero), roda no GitHub Actions depois da busca de odds.

1. MERCADO   prob. justa pelo método de Shin (Pinnacle, ou melhores odds) — penaltyblog
2. MODELO    Dixon-Coles com os resultados da temporada (football-data.co.uk) — penaltyblog, só futebol
3. COLETA    ESPN (forma, tabela, lesões, escalações), football-data (xG recente),
             Google Notícias filtrado por fontes de alta credibilidade, Club Elo
4. REFINO    dedup, só últimos dias, ranking por credibilidade da fonte e relevância
5. PARECER   Gemini (grátis) recebe cada dado com o grau de confiança da fonte e dá o veredito;
             se o Gemini falhar, GitHub Models (grátis no Actions)
"""
import csv
import difflib
import io
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}
AGORA = datetime.now(timezone.utc)
INICIO = time.monotonic()
LIMITE_SEG = 15 * 60  # o analista inteiro nunca passa de ~15 min

# The Odds API -> ESPN e football-data.co.uk
ESPN = {"soccer_epl": "soccer/eng.1", "soccer_efl_champ": "soccer/eng.2", "soccer_spain_la_liga": "soccer/esp.1",
        "soccer_italy_serie_a": "soccer/ita.1", "soccer_germany_bundesliga": "soccer/ger.1",
        "soccer_france_ligue_one": "soccer/fra.1", "soccer_portugal_primeira_liga": "soccer/por.1",
        "soccer_netherlands_eredivisie": "soccer/ned.1", "soccer_turkey_super_league": "soccer/tur.1",
        "soccer_belgium_first_div": "soccer/bel.1", "soccer_uefa_champs_league": "soccer/uefa.champions",
        "soccer_uefa_europa_league": "soccer/uefa.europa", "soccer_brazil_campeonato": "soccer/bra.1",
        "soccer_brazil_serie_b": "soccer/bra.2", "soccer_conmebol_copa_libertadores": "soccer/conmebol.libertadores",
        "soccer_spl": "soccer/sco.1", "soccer_usa_mls": "soccer/usa.1", "soccer_argentina_primera_division": "soccer/arg.1",
        "soccer_germany_bundesliga2": "soccer/ger.2", "soccer_fa_cup": "soccer/eng.fa", "soccer_england_efl_cup": "soccer/eng.league_cup",
        "soccer_spain_copa_del_rey": "soccer/esp.copa_del_rey", "soccer_italy_coppa_italia": "soccer/ita.coppa_italia",
        "soccer_germany_dfb_pokal": "soccer/ger.dfb_pokal", "soccer_france_coupe_de_france": "soccer/fra.coupe_de_france",
        "soccer_portugal_taca": "soccer/por.taca.portugal", "soccer_netherlands_knvb_beker": "soccer/ned.cup",
        "soccer_brazil_copa_do_brasil": "soccer/bra.copa_do_brazil",  # copas da Bélgica e da Turquia: a ESPN não tem
        "soccer_mexico_ligamx": "soccer/mex.1", "soccer_uefa_europa_conference_league": "soccer/uefa.europa.conf",
        "soccer_saudi_arabia_pro_league": "soccer/ksa.1",
        "basketball_nba": "basketball/nba", "mma_mixed_martial_arts": "mma/ufc"}
FD = {"soccer_epl": "E0", "soccer_efl_champ": "E1", "soccer_spain_la_liga": "SP1", "soccer_italy_serie_a": "I1",
      "soccer_germany_bundesliga": "D1", "soccer_france_ligue_one": "F1", "soccer_portugal_primeira_liga": "P1",
      "soccer_netherlands_eredivisie": "N1", "soccer_turkey_super_league": "T1", "soccer_belgium_first_div": "B1"}

# Fontes de notícia de maior credibilidade (domínio -> peso). Fora desta lista, a notícia é descartada.
FONTES = {"reuters.com": 10, "apnews.com": 10, "bbc.co.uk": 10, "bbc.com": 10, "theathletic.com": 10,
          "nytimes.com": 9, "espn.com": 9, "espn.co.uk": 9, "espn.com.br": 9, "skysports.com": 9,
          "theguardian.com": 9, "ge.globo.com": 9, "globo.com": 8, "uol.com.br": 7, "lance.com.br": 7,
          "marca.com": 8, "as.com": 8, "mundodeportivo.com": 7, "sport.es": 7, "gazzetta.it": 8,
          "corrieredellosport.it": 7, "tuttosport.com": 6, "lequipe.fr": 8, "rmcsport.bfmtv.com": 7, "kicker.de": 8,
          "sportschau.de": 8, "transfermarkt.com": 6, "record.pt": 7, "abola.pt": 7, "ojogo.pt": 6,
          "nba.com": 9, "cbssports.com": 7, "si.com": 7, "sports.yahoo.com": 7, "independent.co.uk": 7,
          "telegraph.co.uk": 7, "football.london": 6, "manchestereveningnews.co.uk": 6, "liverpoolecho.co.uk": 6,
          "ufc.com": 8, "mmafighting.com": 7, "atptour.com": 9, "wtatennis.com": 9, "tennis.com": 7}
CHAVES = re.compile(r"injur|ruled out|doubt|fitness|suspen|ban\b|return|lineup|line-up|team news|sacked|"
                    r"manager|coach|les[aã]o|lesionad|desfalque|suspens|fora d|d[uú]vida|escala[cç]|t[eé]cnico|demiti|"
                    r"lesi[oó]n|baja|infortun|squalific|verletz|gesperrt|blessure", re.I)
STOP = {"fc", "cf", "afc", "sc", "ac", "as", "ss", "sv", "fk", "cd", "ud", "rc", "club", "de", "the", "and", "&", "cfc",
        "1.", "1", "calcio", "sad", "hotspur", "albion", "wanderers", "athletic", "united", "city"}
ALIAS = {"manchester united": "man united", "manchester city": "man city", "nottingham forest": "nott'm forest",
         "wolverhampton wanderers": "wolves", "paris saint germain": "paris sg", "inter milan": "inter",
         "ac milan": "milan", "atletico madrid": "ath madrid", "athletic bilbao": "ath bilbao",
         "borussia monchengladbach": "m'gladbach", "eintracht frankfurt": "ein frankfurt", "sporting lisbon": "sp lisbon",
         "sheffield wednesday": "sheffield weds", "queens park rangers": "qpr", "west bromwich albion": "west brom",
         "saski baskonia": "baskonia", "los angeles clippers": "la clippers"}  # Pinnacle: "Baskonia Vitoria Gasteiz"


def _get(url, timeout=25, headers=None):
    import espn
    if espn.eh(url):  # cópia, ritmo e descanso contra bloqueio
        return espn.pegar(url, lambda u: _abrir(u, timeout, headers))
    return _abrir(url, timeout, headers)


def _abrir(url, timeout=25, headers=None):
    import fontes
    fontes.cortar(url)
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace("-", " ")
    return re.sub(r"[^a-z0-9' ]", " ", s).strip()


def _jog(s):
    """Nome de jogador para comparar entre fontes: sem acento e sem Jr., III..."""
    return re.sub(r" (?:jr|sr|ii|iii|iv)$", "", " ".join(_norm(s).split()))


def casar(nome, opcoes, minimo=0.6):
    """Acha o nome equivalente em outra fonte (nomes de times variam entre sites)."""
    if not opcoes:
        return None
    import nomes as nomes_
    if (certo := nomes_.saudita(nome, opcoes)) is not False:
        return certo
    alvo = ALIAS.get(_norm(nome), _norm(nome))
    tok = lambda s: {t for t in _norm(s).split() if t not in STOP} or set(_norm(s).split())
    melhor, nota = None, 0.0
    for o in opcoes:
        a = difflib.SequenceMatcher(None, alvo, _norm(o)).ratio()
        ta, to = tok(alvo), tok(o)
        b = len(ta & to) / max(1, min(len(ta), len(to)))
        n = max(a, 0.5 * a + 0.5 * b)
        no = _norm(o)  # nome idêntico, mesmo apelido ou par aprendido (nomes.py): certeza
        if no and (no == _norm(nome) or ALIAS.get(no, no) == alvo or nomes_.par(_norm(nome), no)):
            n = 1.0
        if n > nota:
            melhor, nota = o, n
    return melhor if nota >= minimo else None


# ---------------------------------------------------------------- 1. mercado (Shin)
def prob_shin(odds_por_lado):
    """{lado: odd} -> {lado: prob} sem margem pelo método de Shin (corrige o viés das zebras)."""
    lados = [k for k, v in odds_por_lado.items() if v and v > 1]
    if len(lados) < 2:
        return {}
    try:
        from penaltyblog.implied import calculate_implied
        r = calculate_implied([odds_por_lado[k] for k in lados], method="shin")
        return dict(zip(lados, r.probabilities))
    except Exception:
        inv = {k: 1 / odds_por_lado[k] for k in lados}
        t = sum(inv.values())
        return {k: v / t for k, v in inv.items()}


# ---------------------------------------------------------------- 2. modelo (Dixon-Coles)
_jogos, _modelos = {}, {}


def _temporadas():
    a = AGORA.year % 100 if AGORA.month >= 7 else AGORA.year % 100 - 1
    return [f"{a:02d}{a + 1:02d}", f"{a - 1:02d}{a:02d}"]


def jogos_fd(sport_key):
    """Resultados (e xG) da temporada atual e da anterior no football-data.co.uk."""
    if sport_key in _jogos:
        return _jogos[sport_key]
    linhas = []
    for t in _temporadas():
        try:
            txt = _get(f"https://www.football-data.co.uk/mmz4281/{t}/{FD[sport_key]}.csv").decode("utf-8-sig", "replace")
            for r in csv.DictReader(io.StringIO(txt)):
                if r.get("FTHG") in (None, "") or not r.get("HomeTeam"):
                    continue
                d = datetime.strptime(r["Date"], "%d/%m/%Y" if len(r["Date"]) == 10 else "%d/%m/%y").replace(tzinfo=timezone.utc)
                linhas.append({"data": d, "casa": r["HomeTeam"], "fora": r["AwayTeam"], "gc": int(r["FTHG"]), "gf": int(r["FTAG"]),
                               "xgc": float(r["HxG"]) if r.get("HxG") else None, "xgf": float(r["AxG"]) if r.get("AxG") else None})
        except Exception as e:
            print(f"  football-data {sport_key} {t}: {e}")
    _jogos[sport_key] = sorted(linhas, key=lambda x: x["data"])
    return _jogos[sport_key]


def modelo(sport_key):
    if sport_key in _modelos:
        return _modelos[sport_key]
    _modelos[sport_key] = None
    j = jogos_fd(sport_key) if sport_key in FD else []
    if len(j) < 80:
        return None
    try:
        import penaltyblog as pb
        w = pb.models.dixon_coles_weights([x["data"].replace(tzinfo=None) for x in j], xi=0.0018)
        m = pb.models.DixonColesGoalModel([x["gc"] for x in j], [x["gf"] for x in j],
                                          [x["casa"] for x in j], [x["fora"] for x in j], w)
        m.fit()
        _modelos[sport_key] = m
    except Exception as e:
        print(f"  modelo {sport_key}: {e}")
    return _modelos[sport_key]


def prob_modelo(a):
    """Probabilidade do modelo para a seleção apostada (vencedor ou total de gols)."""
    m = modelo(a.get("sport_key", ""))
    if not m:
        return None, None
    times = sorted({x["casa"] for x in jogos_fd(a["sport_key"])} | {x["fora"] for x in jogos_fd(a["sport_key"])})
    h, f = casar(a["casa_time"], times), casar(a["fora_time"], times)
    if not h or not f or h == f:
        return None, None
    g = m.predict(h, f)
    sel = a["selecao"]
    if a["mercado"] == "h2h":
        ph, pd_, pa = g.home_draw_away
        return {a["casa_time"]: ph, "Draw": pd_, a["fora_time"]: pa}.get(sel), (h, f)
    if a["mercado"] == "totals":
        lado, linha = sel.rsplit(" ", 1)
        return g.total_goals("over" if lado == "Over" else "under", float(linha)), (h, f)
    return None, (h, f)


# ---------------------------------------------------------------- 3. coleta
def espn_evento(a):
    liga = ESPN.get(a.get("sport_key", ""))
    if not liga:
        return None, None
    ini = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00"))
    for d in {ini.strftime("%Y%m%d"), (ini - timedelta(hours=6)).strftime("%Y%m%d")}:
        try:
            sb = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/scoreboard?dates={d}"))
        except Exception:
            continue
        for ev in sb.get("events", []):
            comp = ev.get("competitions", [{}])[0].get("competitors", [])
            nomes = [c.get("team", {}).get("displayName", "") for c in comp]
            if casar(a["casa_time"], nomes, 0.7) and casar(a["fora_time"], nomes, 0.7):
                return liga, ev["id"]
            # 2ª chance: mesmo horário (±90 min), um time casa bem e o outro divide uma palavra forte
            # (ex.: "Nacional Madeira" x "C.D. Nacional")
            try:
                hora_ok = abs((datetime.fromisoformat(ev["date"].replace("Z", "+00:00")) - ini).total_seconds()) <= 5400
            except Exception:
                hora_ok = False
            if hora_ok and len(nomes) == 2:
                tok = lambda x: {t for t in re.sub(r"[^a-z ]", " ", unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().lower()).split() if len(t) >= 4}
                for a1, a2 in ((a["casa_time"], a["fora_time"]), (a["fora_time"], a["casa_time"])):
                    k = casar(a1, nomes, 0.7)
                    outro = nomes[1] if k == nomes[0] else nomes[0] if k == nomes[1] else None
                    if outro and tok(a2) & tok(outro):
                        return liga, ev["id"]
    return liga, None


def coletar_espn(a):
    liga, eid = espn_evento(a)
    if not eid:
        return {}
    try:
        s = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
    except Exception:
        return {}
    out = {"fonte": f"API-Football ({liga})" if __import__("coletor")._novas() else f"ESPN ({liga})"}
    forma = []
    for t in s.get("lastFiveGames", []):
        jogos = [f"{e.get('gameDate', '')[:10]} {e.get('gameResult', '?')} {e.get('score', '')} "
                 f"{'fora' if e.get('atVs') == '@' else 'casa'} vs {(e.get('opponent') or {}).get('displayName', '?')}"
                 for e in t.get("events", [])]
        forma.append(f"{t.get('team', {}).get('displayName')}: " + "; ".join(jogos))
    out["ultimos_5"] = forma
    tab = []
    for grp in s.get("standings", {}).get("groups", []):
        for e in grp.get("standings", {}).get("entries", []):
            nome = e.get("team", "") if isinstance(e.get("team"), str) else (e.get("team") or {}).get("displayName", "")
            if casar(a["casa_time"], [nome], 0.7) or casar(a["fora_time"], [nome], 0.7):
                st = {x.get("name"): x.get("displayValue") for x in e.get("stats", [])}
                tab.append(f"{nome}: {st.get('rank', '?')}º, {st.get('points', '?')} pts em {st.get('gamesPlayed', '?')} jogos, saldo {st.get('pointDifferential', '?')}")
    out["tabela"] = tab
    les = []
    for t in s.get("injuries", []):
        for i in t.get("injuries", []):
            les.append(f"{t.get('team', {}).get('displayName')}: {i.get('athlete', {}).get('displayName')} - {i.get('status')}"
                       + (f" ({i.get('details', {}).get('type')})" if i.get("details", {}).get("type") else ""))
    out["lesoes"] = les[:20]
    esc = []
    for r in s.get("rosters", []):
        tit = [p.get("athlete", {}).get("displayName") for p in r.get("roster", []) if p.get("starter")]
        if tit:
            esc.append(f"{r.get('team', {}).get('displayName')} (titulares confirmados): " + ", ".join(tit))
    out["escalacoes"] = esc
    return out


_tab_nba = {}


NBA_SIGLA = dict(x.split("=") for x in ("ATL=Hawks|BOS=Celtics|CLE=Cavaliers|NOP=Pelicans|CHI=Bulls|DAL=Mavericks|DEN=Nuggets|GSW=Warriors|HOU=Rockets|"
                 "LAC=Clippers|LAL=Lakers|MIA=Heat|MIL=Bucks|MIN=Timberwolves|BKN=Nets|NYK=Knicks|ORL=Magic|IND=Pacers|PHI=76ers|PHX=Suns|POR=Trail Blazers|"
                 "SAC=Kings|SAS=Spurs|OKC=Thunder|TOR=Raptors|UTA=Jazz|MEM=Grizzlies|WAS=Wizards|DET=Pistons|CHA=Hornets").split("|"))
_LISTA_NBA = {}


def lista_nba(inicio):
    """Lista oficial da NBA do dia do jogo: {apelido do time: {"titulares", "confirmado", "ativos", "fora"}}. Os inativos e os
    titulares confirmados saem cerca de 30 min antes do jogo."""
    dia = (datetime.fromisoformat(inicio.replace("Z", "+00:00")) - timedelta(hours=5)).strftime("%Y%m%d")
    if dia not in _LISTA_NBA:
        d = json.loads(_get(f"https://stats.nba.com/js/data/leaders/00_daily_lineups_{dia}.json", 15, {"Referer": "https://www.nba.com/"}))
        out = {}
        for g in d.get("games", []):
            for lado in ("homeTeam", "awayTeam"):
                ps = (g.get(lado) or {}).get("players") or []
                conf = [p for p in ps if p.get("lineupStatus") == "Confirmed"]
                tit = [p["playerName"] for p in conf if p.get("position")]
                out[NBA_SIGLA.get(g[lado].get("teamAbbreviation"), "?")] = {
                    "confirmado": len(tit) >= 5, "titulares": tit if len(tit) >= 5 else [p["playerName"] for p in ps if p.get("position")],
                    "ativos": [p["playerName"] for p in conf if p.get("rosterStatus") == "Active"],
                    "fora": [p["playerName"] for p in conf if p.get("rosterStatus") == "Inactive"]}
        _LISTA_NBA[dia] = out
    return _LISTA_NBA[dia]


def jogos_nba(dia):
    """Horários (UTC) dos jogos da NBA do dia (data de Nova York), pela ESPN."""
    d = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dia:%Y%m%d}", 15))
    return [e["date"] for e in d.get("events", [])]


def aplicar_lista_nba(info, a, lista):
    """Escalação oficial no lugar da dúvida da ESPN: quem está inativo vira "Out" e quem foi liberado deixa de ser dúvida. Só
    acrescenta inativo que a ESPN não citou se for líder do time (os outros são reservas e contratos de duas vias)."""
    les, esc = list(info.get("lesoes") or []), []
    lideres = " ".join(_jog(re.sub(r" \([^)]*\)", "", y)) for x in info.get("basq_principais") or [] for y in x.partition(": ")[2].split(", "))
    for nome in (a["casa_time"], a["fora_time"]):
        t = next((v for k, v in lista.items() if nome.endswith(k)), None)
        if not t:
            continue
        if t["titulares"]:
            esc.append(f"{nome} (titulares {'confirmados' if t['confirmado'] else 'prováveis'}, NBA): " + ", ".join(t["titulares"]))
        fora, ativos, vistos = {_jog(x): x for x in t["fora"]}, {_jog(x) for x in t["ativos"]}, set()
        for i, l in enumerate(les):
            time_, _, resto = l.partition(": ")
            jog = _jog(resto.rpartition(" - ")[0])
            if casar(nome, [time_], 0.7) and jog in fora:
                vistos.add(jog)
                les[i] = f"{time_}: {fora[jog]} - Out (confirmado na lista oficial da NBA)"
            elif casar(nome, [time_], 0.7) and jog in ativos:
                les[i] = f"{time_}: {resto.rpartition(' - ')[0]} - Liberado para jogar (lista oficial da NBA)"
        les += [f"{nome}: {x} - Out (confirmado na lista oficial da NBA)" for k, x in fora.items() if k not in vistos and k in lideres]
    info["lesoes"] = les
    if esc:
        info["escalacoes"] = esc


def principais_nba(liga, tid, nome, ano):
    """"Time: Jogador (28.0 pontos), ..." com os líderes da temporada: 2 maiores pontuadores, 1º em assistências e 1º em rebotes."""
    try:
        d = json.loads(_get(f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/{liga.split('/')[1]}/seasons/{ano}/types/2/teams/{tid}/leaders?limit=6"))
        el = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/teams/{tid}/roster"))
        ids = {str(x.get("id")): x.get("displayName") for x in el.get("athletes", [])}
        cat, js = {c.get("name"): c["leaders"] for c in d["categories"]}, {}
        for campo, rot, n in (("pointsPerGame", "pontos", 2), ("assistsPerGame", "assistências", 1), ("reboundsPerGame", "rebotes", 1)):
            for l in cat[campo][:n]:
                jog = ids.get(re.search(r"/athletes/(\d+)", l["athlete"]["$ref"]).group(1))
                if jog:
                    js.setdefault(jog, []).append(f"{l.get('displayValue')} {rot}")
        return f"{nome}: " + ", ".join(f"{j} ({'; '.join(v)})" for j, v in js.items()) if js else None
    except Exception:
        return None


def basquete_espn(a):
    """Basquete (grátis, ESPN): eficiência por posse estimada, ritmo, descanso/back-to-back, casa x fora,
    projeção do modelo BPI da ESPN e confronto da temporada."""
    liga, eid = espn_evento(a)
    if not eid or not liga.startswith("basketball"):
        return {}
    s = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
    comp = s.get("header", {}).get("competitions", [{}])[0]
    ini = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00"))
    if liga not in _tab_nba:
        try:
            st = json.loads(_get(f"https://site.api.espn.com/apis/v2/sports/{liga}/standings"))
            _tab_nba[liga] = {e["team"]["displayName"]: {x["name"]: x.get("displayValue") for x in e["stats"]}
                              for c in st.get("children", []) for e in c["standings"]["entries"]}
        except Exception:
            _tab_nba[liga] = {}
    tab = _tab_nba[liga]
    ultimos = {t.get("team", {}).get("displayName"): t.get("events", []) for t in s.get("lastFiveGames", [])}
    eficiencia, descanso, contexto, num = [], [], [], {}
    for c in comp.get("competitors", []):
        nome, tid, lado = c["team"]["displayName"], c["team"]["id"], c.get("homeAway")
        try:
            est = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/teams/{tid}/statistics"))
            v = {x["name"]: float(x["displayValue"]) for cat in est["results"]["stats"]["categories"]
                 for x in cat.get("stats", []) if str(x.get("displayValue", "")).replace(".", "").replace("-", "").isdigit()}
            poss = v["avgFieldGoalsAttempted"] - v["avgOffensiveRebounds"] + v["avgTurnovers"] + 0.44 * v["avgFreeThrowsAttempted"]
            sofre = float((tab.get(nome) or {}).get("avgPointsAgainst") or "nan")
            efg = (v["avgFieldGoalsMade"] + 0.5 * v["avgThreePointFieldGoalsMade"]) / v["avgFieldGoalsAttempted"]
            ts = v["avgPoints"] / (2 * (v["avgFieldGoalsAttempted"] + 0.44 * v["avgFreeThrowsAttempted"]))
            linha = (f"{nome}: ritmo ~{poss:.1f} posses/jogo | ataque {v['avgPoints'] / poss * 100:.1f} pts/100 posses"
                     + (f" | defesa {sofre / poss * 100:.1f} sofridos/100 | saldo {(v['avgPoints'] - sofre) / poss * 100:+.1f}/100" if sofre == sofre else "")
                     + f" | eFG {efg:.1%} | TS {ts:.1%} | 3PT {v.get('threePointPct', 0):.1f}% | perdas {v['avgTurnovers'] / poss:.1%} das posses"
                     + f" | reb. ofensivos {v['avgOffensiveRebounds']:.1f} | lances livres tentados {v['avgFreeThrowsAttempted']:.1f}/jogo")
            eficiencia.append(linha)
            num[lado] = {"nome": nome, "poss": poss, "ortg": v["avgPoints"] / poss * 100,
                         "drtg": (sofre / poss * 100) if sofre == sofre else None}
        except Exception:
            pass
        datas = sorted(datetime.fromisoformat(e["gameDate"].replace("Z", "+00:00")) for e in ultimos.get(nome, []) if e.get("gameDate"))
        antes = [d for d in datas if d < ini - timedelta(hours=3)]
        if antes:
            dias = (ini - antes[-1]).total_seconds() / 86400
            sete = sum(1 for d in datas if ini - timedelta(days=7) <= d < ini)
            descanso.append(f"{nome}: último jogo há {dias:.1f} dia(s)" + (" -> BACK-TO-BACK (jogou ontem)" if dias < 1.6 else "")
                            + f" | {sete} jogo(s) nos últimos 7 dias")
        t = tab.get(nome) or {}
        if t:
            contexto.append(f"{nome} ({'mandante' if lado == 'home' else 'visitante'}): {t.get('overall')} | em casa {t.get('Home')} | fora {t.get('Road')}"
                            f" | últimos 10 {t.get('Last Ten Games')} | sequência {t.get('streak')} | {t.get('avgPointsFor')} feitos x {t.get('avgPointsAgainst')} sofridos"
                            f" | posição para playoffs {t.get('playoffSeed')}")
    if "home" in num and "away" in num and num["home"]["drtg"] and num["away"]["drtg"]:
        h, w = num["home"], num["away"]
        posses = (h["poss"] + w["poss"]) / 2
        pts_h = posses * (h["ortg"] + w["drtg"]) / 2 / 100
        pts_w = posses * (w["ortg"] + h["drtg"]) / 2 / 100
        eficiencia.append(f"PACE do jogo: ~{posses:.1f} posses projetadas ({h['nome']} {h['poss']:.1f} x {w['nome']} {w['poss']:.1f}; "
                          f"{'jogo rápido' if posses >= 101 else 'jogo lento' if posses <= 97 else 'ritmo médio'}) -> "
                          f"projeção {h['nome']} {pts_h:.0f} x {pts_w:.0f} {w['nome']} = {pts_h + pts_w:.0f} pts (ataque de um x defesa do outro, por posse)")
    ano = (s.get("header", {}).get("season") or {}).get("year")
    princ = [principais_nba(liga, c["team"]["id"], c["team"]["displayName"], ano) for c in comp.get("competitors", [])] if ano else []
    out = {"basq_eficiencia": eficiencia, "basq_descanso": descanso, "basq_contexto": contexto, "basq_principais": [x for x in princ if x]}
    pr = s.get("predictor") or {}
    if pr.get("homeTeam"):
        out["basq_bpi"] = [f"Modelo BPI da ESPN: mandante {pr['homeTeam'].get('gameProjection')}% x visitante {pr.get('awayTeam', {}).get('gameProjection')}% de vitória"]
    serie = []
    for ser in s.get("seasonseries", [])[:1]:
        serie.append(f"Série da temporada: {ser.get('summary') or ser.get('seriesScore')} ({ser.get('totalCompetitions')} jogos previstos)")
        for e in ser.get("events", []):
            if e.get("statusType", {}).get("completed") or e.get("status") == "post":
                pl = " x ".join(f"{c.get('team', {}).get('displayName')} {c.get('score')}" for c in e.get("competitors", []))
                serie.append(f"{e.get('date', '')[:10]}: {pl}")
    out["basq_h2h"] = serie
    try:
        import nba_perfil
        out["basq_quartos"] = [x for x in (nba_perfil.perfil_txt(a["casa_time"], "casa"), nba_perfil.perfil_txt(a["fora_time"], "fora")) if x]
    except Exception:
        out["basq_quartos"] = []
    return out


def xg_recente(a, pares):
    """Média de gols e xG nos últimos 6 jogos de cada time (football-data)."""
    if not pares:
        return []
    j, res = jogos_fd(a["sport_key"]), []
    for t in pares:
        ult = [x for x in j if t in (x["casa"], x["fora"])][-6:]
        if not ult:
            continue
        gp = sum(x["gc"] if x["casa"] == t else x["gf"] for x in ult) / len(ult)
        gs = sum(x["gf"] if x["casa"] == t else x["gc"] for x in ult) / len(ult)
        xs = [(x["xgc"] if x["casa"] == t else x["xgf"], x["xgf"] if x["casa"] == t else x["xgc"]) for x in ult if x["xgc"] is not None]
        txt = f"{t} (últimos {len(ult)} jogos): {gp:.2f} gols pró e {gs:.2f} contra por jogo"
        if xs:
            txt += f"; xG {sum(p for p, _ in xs) / len(xs):.2f} pró e {sum(c for _, c in xs) / len(xs):.2f} contra"
        res.append(txt)
    return res


def noticias(a, dias=4, por_time=5):
    """Google Notícias, só de fontes da lista FONTES, dos últimos dias, sem repetidas, ordenadas por relevância."""
    br = a.get("sport_key", "").startswith(("soccer_brazil", "soccer_conmebol"))
    idiomas = [("pt-BR", "BR", "BR:pt-419")] if br else [("en-GB", "GB", "GB:en"), ("pt-BR", "BR", "BR:pt-419")]
    vistos, todas = [], []
    for time_ in (a["casa_time"], a["fora_time"]):
        itens = []
        for hl, gl, ceid in idiomas:
            esporte = "futebol" if hl == "pt-BR" and a.get("sport_key", "").startswith("soccer") else ""
            q = urllib.parse.quote(f'"{time_}" {esporte} when:{dias}d'.replace("  ", " "))
            try:
                xml = _get(f"https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}")
                raiz = ET.fromstring(xml)
            except Exception:
                continue
            for it in raiz.iter("item"):
                src = it.find("source")
                dom = urllib.parse.urlparse(src.get("url", "") if src is not None else "").netloc.replace("www.", "")
                peso = next((p for d, p in FONTES.items() if dom == d or dom.endswith("." + d)), 0)
                if not peso:
                    continue
                titulo = re.sub(r"\s+-\s+[^-]+$", "", it.findtext("title", "")).strip()
                marca = [t for t in _norm(time_).split() if t not in STOP and len(t) > 2] or _norm(time_).split()
                if not any(t in _norm(titulo).split() for t in marca):
                    continue  # título não cita o time: provavelmente outro assunto
                if re.search(r"\bwomen|\bwsl\b|feminin|femenin|\bu-?1\d|\bu-?2[13]\b|sub-?\d\d|juvenil|academy", titulo, re.I):
                    continue  # feminino/base: outro time
                try:
                    quando = parsedate_to_datetime(it.findtext("pubDate"))
                except Exception:
                    continue
                if AGORA - quando > timedelta(days=dias):
                    continue
                if any(difflib.SequenceMatcher(None, _norm(titulo), v).ratio() > 0.8 for v in vistos):
                    continue
                vistos.append(_norm(titulo))
                horas = (AGORA - quando).total_seconds() / 3600
                nota = peso + (6 if CHAVES.search(titulo) else 0) - horas / 24
                grau = "alta" if peso >= 9 else "média" if peso >= 7 else "baixa"
                itens.append((nota, f"[{grau}] [{quando:%d/%m} | {src.text if src is not None else dom}] {titulo}"))
        todas += [t for _, t in sorted(itens, reverse=True)[:por_time]]
    return todas


_elo = None


def elo(a):
    global _elo
    if not a.get("sport_key", "").startswith("soccer"):
        return []
    if _elo is None:
        _elo = {}
        try:
            txt = _get(f"http://api.clubelo.com/{AGORA:%Y-%m-%d}", timeout=15).decode()
            _elo = {r["Club"]: (r["Elo"], r["Rank"]) for r in csv.DictReader(io.StringIO(txt))}
        except Exception:
            pass
    out = []
    for t in (a["casa_time"], a["fora_time"]):
        k = casar(t, list(_elo))
        if k:
            out.append(f"{t}: Elo {float(_elo[k][0]):.0f} (ranking mundial {_elo[k][1]})")
    return out


# ---------------------------------------------------------------- 5. parecer (Gemini / GitHub Models)
INSTRUCOES = """Você é um analista de apostas esportivas (sharp). Objetivo: EV+ real. "NÃO APOSTAR" é resposta válida.
Cada informação abaixo já vem com o GRAU DE CONFIANÇA da fonte:
- [alta]  dados oficiais (ESPN, football-data, odds da Pinnacle) e veículos de referência (Reuters, BBC, ESPN, Sky, Globo...): use como fato.
- [média] imprensa esportiva grande: use, com peso menor.
- [baixa] fontes menores ou modelo estatístico com pouca amostra: só como indício.
Não precisa checar nem reescrever as informações: confie no grau dado e vá direto à análise.
Não invente nada que não esteja abaixo.
Parta da probabilidade de MERCADO (Shin) e ajuste só por fatos de confiança alta/média que mudem o jogo (time reserva ou
misto, vários desfalques no mesmo time, técnico novo; um desfalque isolado ajusta pouco, a Pinnacle já o considera). EV = prob_final x odd - 1.
Mando de campo pesa: use os números do mandante EM CASA e do visitante FORA (não só a média geral); torcida grande
empurra o mandante. Árbitro que apita muito (mais faltas/paradas) tende a jogo picado, com menos tempo de bola rolando.
Time que faz muitos gols depois dos 75' (acréscimos incluídos) costuma decidir no fim.
Ambas marcam (método): confirme mandante que marca em casa, visitante ofensivo que sofre na mesma proporção, e pese
desfalques na defesa/ataque, time reserva/poupado e clima ruim (chuva forte/vento reduzem gols).
Contexto do campeonato pesa: time que precisa vencer (título, vaga, fuga do rebaixamento/eliminação) se expõe mais
(mais chutes, gols dos dois lados); time sem objetivo ou já classificado tende a poupar e render menos; empate que serve
aos dois favorece jogo travado (Under). Cruze isso com a odd antes de decidir.
Mercados de chutes, finalizações e escanteios: avalie estilo de jogo (quanto cada time finaliza e cede), mando e momento
(últimos 5 x temporada); jogo decisivo, time poupando titulares ou com goleador fora mudam o volume de chutes.
Perfil do apostador: MODERADO (1/4 de Kelly, odds de 1,50 a 3,50). O MÉTODO VEM PRIMEIRO. Decida cada linha nesta ordem:
1) Defina a prob_final: parta da "combinada" da linha e só mude por fato do jogo. Se um fato pesa, ele TEM que mudar a prob_final;
   se você não mudou a prob_final, o fato não pesou e não pode reprovar a linha.
2) Calcule EV = prob_final x odd - 1.
3) EV de 2% ou mais: APOSTAR, mesmo com desfalque; cite a ressalva no resumo e baixe a confiança se for o caso.
4) EV abaixo de 2% porque um FATO CONCRETO de confiança alta ou média (time reserva/misto, desfalques em número suficiente pela
   regra abaixo, adiamento, clima, troca de técnico) baixou a prob_final: NAO APOSTAR, com o fato e a fonte em "fato_contra".
5) EV abaixo de 2% já pela "combinada", sem fato novo: linha SEM VALOR. Use "NAO APOSTAR" ou "APOSTAR SE A ODD FOR >= X", deixe
   "fato_contra" VAZIO e escreva "sem valor nesta odd" no resumo. Não procure desfalque nem outra desculpa: a falta de valor já basta.
Exemplos:
- Over do time a 1.96, combinada 53,5% (EV +4,9%), só o craque do time fora -> APOSTAR, confiança media, fato_contra "".
- Over do jogo a 1.71, combinada 56,9% (EV -2,7%), dois jogadores fora -> NAO APOSTAR, fato_contra "", resumo "sem valor nesta odd".
- Over do time a 2.00, combinada 52%, 4 titulares do time fora, prob_final baixada para 47% (EV -6%) -> NAO APOSTAR, fato_contra
  com os 4 nomes e a fonte.
DESFALQUES: UM jogador fora, mesmo craque, NUNCA é motivo para "NAO APOSTAR" (nem dois ou três, se não forem líderes de estatísticas do time): aprove, cite no resumo e baixe a
confiança se for o caso. Só derruba a aposta por elenco quando o time vai com RESERVAS/MISTO (titulares poupados, confirmado)
ou está CHEIO DE DESFALQUES: 4 ou mais titulares ou jogadores importantes da rotação do MESMO time confirmados fora, ou 2 ou
mais dos PRINCIPAIS do time (líderes de estatísticas: pontos, assistências, rebotes; no futebol, gols e assistências), e isso
vai contra a linha (time enfraquecido pode até ajudar um Under dele ou o adversário). Nesse caso cite os nomes no fato.
PESO DO ELENCO: antes de decidir por desfalques, pese juntos:
1) quem está fora: principal pontuador/armador, goleiro, artilheiro ou vários do mesmo setor pesam muito; peça de rotação pesa
   pouco. Veja também se o time já vem jogando (e como) sem eles.
2) diferença técnica (Elo, eficiência por posse, tabela, projeção): time bem superior aguenta mais desfalques; em jogo parelho,
   ou no time mais fraco, eles pesam mais.
3) importância do jogo (necessidade na tabela, mata-mata, clássico): em jogo decisivo os titulares disponíveis jogam mais e há
   menos rodízio; em jogo sem objetivo cresce a chance de poupar e render menos.
A Pinnacle já considera a força dos times e a tabela: não desconte isso de novo, use só para medir o efeito dos desfalques.
Sem dado para algum item, diga "sem dado"; não suponha. Resuma em "peso_elenco": "leve" quando o conjunto muda pouco o jogo.
PESO DA ODD: antes de reprovar por elenco, baixe a prob_final pelo efeito dos desfalques e refaça prob_final x odd - 1. Se a
odd ainda paga o risco (EV de 2% ou mais), aprove; só reprove se nem a odd compensa. Diga isso no resumo.
Em "desfalques" liste só titulares e jogadores importantes da rotação CONFIRMADOS fora (Out, suspenso, poupado); não liste
dúvida, Day-To-Day, reserva pouco usado nem quem está fora há meses. "principal" é true só para os líderes de estatísticas do time. Lesão antiga e fase ruim já estão no preço da Pinnacle: não servem.
Dúvida, dado faltando, "mercado eficiente" ou opinião geral também não servem: com EV de 2% ou mais, aprove e baixe a confiança.
EV, EV ajustado, probabilidade e preço justo NÃO são fatos: o método já fez essa conta, nunca os use em "fato_contra".
CONFIANÇA de cada linha: é o quanto você confia no MÉTODO que achou o valor e nos dados, não a chance de a aposta ganhar.
Parta da "Força do método" informada na linha e ajuste:
- alta: método forte, dados do jogo completos (lesões, momento) e nenhum fato relevante contra.
- media: método médio, ou método forte com algum dado faltando ou fato contrário pequeno.
- baixa: método fraco, dados essenciais faltando, titular importante em dúvida que mude a linha, ou fatos que se contradizem.
Não dê "alta" por padrão. A confiança aparece no aviso ao apostador; ela não barra a aposta.
O jogo pode ter várias linhas em análise: avalie CADA UMA (linhas mais altas/baixas do mesmo mercado têm probabilidades
diferentes) e devolva um item em "linhas" para cada id, sem pular nenhum.
Responda APENAS com JSON válido, em português do Brasil:
{"fatos_chave":["até 3 fatos do jogo que pesaram, com fonte"],
 "analise":"2 a 4 frases objetivas sobre o jogo",
 "desfalques":[{"time":"nome do time","jogador":"nome","principal":true}],
 "peso_elenco":{"desfalques":"nenhum|leve|medio|pesado","diferenca_tecnica":"pequena|media|grande|sem dado","superior":"nome do time ou vazio",
                "importancia":"baixa|media|alta|sem dado"},
 "linhas":[{"id":1,
            "prob_final":0.00,
            "veredito":"APOSTAR|APOSTAR SE A ODD FOR >= X|NAO APOSTAR",
            "odd_minima":0.00,
            "fato_contra":"fato concreto e fonte, só se ele derrubou uma linha com valor; sem valor na odd = vazio",
            "confianca":"alta|media|baixa",
            "resumo":"1 frase para notificação no celular"}]}"""


def _json_da_resposta(txt):
    txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
    i, f = txt.find("{"), txt.rfind("}")
    return json.loads(txt[i:f + 1])


_sem_cota = set()


def gemini(prompt):
    chave = os.environ.get("GEMINI_API_KEY")
    if not chave:
        raise RuntimeError("sem GEMINI_API_KEY")
    corpo = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}).encode()
    modelos = [m for m in os.environ.get("GEMINI_MODEL", "gemini-3.8-flash,gemini-3.6-flash,gemini-3.5-flash,gemini-3.5-flash-lite").split(",") if m]
    ultimo = None
    for modelo_ in modelos:
        if modelo_ in _sem_cota:
            continue
        for tentativa in range(2):
            if time.monotonic() - INICIO > LIMITE_SEG:
                raise RuntimeError("tempo do analista esgotado")
            req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{modelo_}:generateContent",
                                         corpo, {"x-goog-api-key": chave, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=75) as r:
                    d = json.load(r)
                txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
                return _json_da_resposta(txt), f"Gemini ({modelo_})"
            except urllib.error.HTTPError as e:
                ultimo = e
                print(f"    {modelo_}: HTTP {e.code}", flush=True)
                if e.code in (404, 429):
                    _sem_cota.add(modelo_)  # cota do dia/minuto ou modelo indisponível: não insiste nesta rodada
                if e.code in (500, 502, 503, 504):  # sobrecarregado
                    if modelo_ != modelos[-1]:
                        _sem_cota.add(modelo_)  # fica de fora pelo resto da rodada; na próxima volta a ser testado
                        break
                    if tentativa == 0:  # o último da fila é a reserva: espera e tenta de novo
                        time.sleep(8)
                    continue
                break  # 429 (cota) ou 404: passa para o próximo modelo
            except Exception as e:  # timeout: servidor travado, tenta o próximo modelo
                ultimo = e
                print(f"    {modelo_}: {type(e).__name__}", flush=True)
                if isinstance(e, (TimeoutError, urllib.error.URLError)) and modelo_ != modelos[-1]:
                    _sem_cota.add(modelo_)  # demorou demais: também fica de fora pelo resto da rodada
                break
    raise RuntimeError(f"Gemini falhou: {ultimo}")


def groq(prompt):
    """GPT-OSS (modelo aberto da OpenAI) no Groq, plano grátis: ~100 pedidos/dia e 8 mil tokens/min por modelo."""
    chave = os.environ.get("GROQ_API_KEY")
    if not chave:
        raise RuntimeError("sem GROQ_API_KEY")
    modelo_ = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    corpo = {"model": modelo_, "temperature": 0.2, "messages": [{"role": "user", "content": prompt}],
             "response_format": {"type": "json_object"}}
    req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions", json.dumps(corpo).encode(),
                                 {"Authorization": f"Bearer {chave}", "Content-Type": "application/json", "User-Agent": "radar-analista"})
    try:
        with urllib.request.urlopen(req, timeout=75) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code != 400:
            raise
        try:                      # só o código do motivo: o corpo traz o texto da resposta
            motivo = str(json.loads(e.read())["error"].get("code"))[:40]
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            motivo = "motivo não informado"
        raise RuntimeError(f"HTTP 400 ({motivo})") from None
    return _json_da_resposta(d["choices"][0]["message"]["content"]), f"Groq ({modelo_})"


_ia_falhou = set()
_IA_ATE = {}  # IA -> monotonic até quando esperar (limite por minuto do Groq: volta sozinha, não sai da rodada)
USO_IA = Path(__file__).resolve().parent / "dados" / "uso_ia.json"


def anotar_uso(nome, ok, detalhe=""):
    """Conta pareceres e falhas de cada IA por dia (relatório diário mostra o uso das duas)."""
    try:
        u = json.loads(USO_IA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        u = {}
    dia = datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
    d = u.setdefault(dia, {}).setdefault(nome, {"ok": 0, "erro": 0, "modelos": {}})
    d["ok" if ok else "erro"] += 1
    if ok and detalhe:
        d["modelos"][detalhe] = d["modelos"].get(detalhe, 0) + 1
    elif detalhe:
        d["ultimo_erro"] = detalhe[:100]
    u = {k: v for k, v in sorted(u.items())[-40:]}
    USO_IA.parent.mkdir(exist_ok=True)
    USO_IA.write_text(json.dumps(u, ensure_ascii=False, indent=1), encoding="utf-8")


def parecer(prompt):
    """GPT no Groq primeiro, Gemini se falhar (o GPT do GitHub saiu em 26/12/2026: falhou em todas as chamadas)."""
    erros = []
    for nome, f in (("groq", groq), ("gemini", gemini)):
        if nome in _ia_falhou:
            continue
        espera = _IA_ATE.get(nome, 0) - time.monotonic()
        if 0 < espera <= 20 and time.monotonic() - INICIO + espera < LIMITE_SEG:
            time.sleep(espera)  # falta pouco para o minuto do Groq liberar: vale esperar
        elif espera > 0:
            continue  # ainda no limite: este jogo vai para a próxima IA
        try:
            r = f(prompt)
            anotar_uso(nome, True, r[1])
            return r
        except Exception as e:
            erros.append(f"{nome}: {str(e)[:120]}")
            if not str(e).startswith("sem "):  # chave não cadastrada não conta como falha
                anotar_uso(nome, False, str(e))
            if nome == "groq" and "429" in str(e):
                h = getattr(e, "headers", None)
                try:
                    seg = float((h.get("retry-after") if h else None) or 60)
                except ValueError:
                    seg = 60
                _IA_ATE[nome] = time.monotonic() + min(seg, 4 * 3600)  # limite do minuto (ou do dia): espera e volta
                continue
            if "sem " in str(e) or "413" in str(e) or "429" in str(e) or "tempo do analista" in str(e):
                _ia_falhou.add(nome)  # cota acabou: não insiste nesta rodada
    raise RuntimeError("; ".join(erros))


INSTRUCOES_BASQ = """Análise de BASQUETE (estilo analista quantitativo). Use eficiência por posse, não médias brutas:
- Ritmo (posses) dos dois times -> posses projetadas do jogo -> efeito no total de pontos.
- Ataque e defesa por 100 posses, saldo por 100 posses, eFG%, TS%, perdas e rebote ofensivo (four factors).
- Quarto e tempo mais fortes de cada time (em casa/fora): pesam nos totais de 1º tempo, de quarto e por time.
- Pace: posses projetadas do jogo = média do ritmo dos dois; jogo rápido infla totais, lento derruba.
- Cansaço: BACK-TO-BACK e muitos jogos em poucos dias pesam (menos eficiência, rotação curta), sobretudo fora de casa.
- Desfalques: siga a regra de DESFALQUES acima. Um titular fora já está na linha da Pinnacle; "Questionable"/"Day-To-Day" é dúvida,
  só baixa a confiança.
- Casa x fora, últimos 10 e sequência; regressão à média quando a fase recente destoa muito da temporada.
- Use a projeção do modelo BPI da ESPN como 2ª opinião no vencedor (confiança média).
- Necessidade na tabela: briga por playoffs/play-in aumenta a intensidade; time fora da briga no fim da temporada
  (tanking) ou já classificado tende a poupar titulares e render abaixo da média.
Handicap: a aposta "Time -X" ganha se vencer por mais de X; "Time +X" ganha se não perder por mais de X.
Classifique a força da aposta no "resumo" pela probabilidade final: Elite (70%+), Forte (65-69%), Boa (60-64%),
Marginal (55-59%) ou Sem valor (<55%), mas o veredito depende do EV, não só da probabilidade."""


def forca_metodo(a):
    """(nível, explicação) do método que achou a aposta: é o ponto de partida da confiança da IA."""
    m = a["mercado"]
    if a.get("por_modelo") or a.get("versao_modelo") or m.startswith(("chutes", "finalizacoes", "escanteios_time")):
        return "fraca/média", "modelo próprio de chutes/escanteios, sem preço da Pinnacle; no backtest ficou só um pouco melhor que a média da liga (confiança máxima: media)"
    if m == "btts":
        return "média", "preço justo da Pinnacle + cenário do método Ambas Marcam; backtest de 1.230 jogos: 56,7% de acerto x 55,9% esperado, vantagem não provada"
    if m in ("h2h", "totals", "spreads"):
        return "forte", "preço justo da Pinnacle em mercado principal, de alta liquidez"
    return "média", "preço justo da Pinnacle em mercado secundário (time, tempo, quarto ou escanteios), de menor liquidez"


def _linha_txt(i, a, info):
    mi = a.get("mercado_info") or {}
    t = [f"[id {i}] {a['mercado']} | {a['selecao']} @ {a['odd']} na {a['casa']}",
         f"  Pinnacle (casa sharp): {mi.get('odds_referencia') or 'odds não disponíveis'}",
         f"  [alta] Prob. de mercado (Shin): {info['p_mercado']:.1%}"
         + (f" | [média] modelo {'Dixon-Coles' if a['esporte'] == 'Futebol' else 'próprio'}: {info['p_modelo']:.1%}" if info.get("p_modelo") is not None else "")
         + f" | combinada: {info['p_final']:.1%} -> EV ajustado {info['ev_ajustado']:+.1%}"]
    t.append("  Força do método: %s (%s)" % forca_metodo(a))
    if mi.get("metodo_btts"):
        t.append(f"  [alta] Cenário do método Ambas Marcam: {mi['metodo_btts']}")
    if mi.get("prob_modelo") is not None:
        t.append(f"  [média] Modelo de chutes/escanteios: {mi['prob_modelo']:.1%} | mercado (casa sem margem): {mi.get('prob_mercado') or 0:.1%}")
    return t


def _confianca(txt, a=None):
    """Normaliza para alta/media/baixa ("" se a IA não informou); aposta de modelo próprio nunca passa de media."""
    c = unicodedata.normalize("NFKD", str(txt or "")).encode("ascii", "ignore").decode().lower().strip()
    c = c if c in ("alta", "media", "baixa") else ""
    return "media" if c == "alta" and a and forca_metodo(a)[0].startswith("fraca") else c


def conferir_desfalques(lista, lesoes=(), basquete=False):
    """Desfalques citados pela IA -> {time: [jogadores]}, só os confirmados. Quem a ESPN dá como dúvida (Day-To-Day) não conta;
    na NBA a lista da ESPN é completa, então precisa estar nela como fora (a EuroLeague não tem lista)."""
    from bot import FORA_ESPN
    nomes = {}
    for l in lesoes or []:
        time_, _, resto = l.partition(": ")
        jog, _, sit = resto.rpartition(" - ")
        nomes[_jog(jog)] = (time_, bool(FORA_ESPN.match(sit)))
    out = {}
    for d in lista if isinstance(lista, list) else []:
        jog, time_ = (d.get("jogador"), d.get("time")) if isinstance(d, dict) else (None, None)
        if not jog or not time_:
            continue
        espn = nomes.get(_jog(str(jog)))
        if (espn and not espn[1]) or (basquete and nomes and not espn):
            continue
        v = out.setdefault(espn[0] if espn else str(time_), [])
        if _jog(str(jog)) not in map(_jog, v):
            v.append(str(jog))
    return out


def desfalques_principais(lista, desfalques, principais=()):
    """Dos desfalques já conferidos, quais são dos principais do time: na NBA, os líderes de estatísticas (ESPN); sem essa lista
    para o time (futebol, EuroLeague), vale a indicação da IA."""
    top = {_norm(l.partition(": ")[0]): {_jog(re.sub(r" \([^)]*\)$", "", x)) for x in l.partition(": ")[2].split(", ")} for l in principais or []}
    ia = {_jog(str(d.get("jogador"))) for d in lista if isinstance(d, dict) and d.get("principal") is True} if isinstance(lista, list) else set()
    out = {t: [j for j in js if _jog(j) in top.get(_norm(t), ia)] for t, js in desfalques.items()}
    return {t: js for t, js in out.items() if js}


def separar_pareceres(resposta, n, apostas=(), lesoes=(), principais=()):
    """Resposta da IA para o jogo -> {id da linha: parecer no formato de sempre}. Linha sem veredito fica de fora."""
    geral = {c: resposta.get(c) for c in ("fatos_chave", "analise")}
    geral["desfalques"] = conferir_desfalques(resposta.get("desfalques"), lesoes, bool(apostas) and apostas[0].get("esporte") == "Basquete")
    geral["desfalques_principais"] = desfalques_principais(resposta.get("desfalques"), geral["desfalques"], principais)
    peso = resposta.get("peso_elenco")
    geral["peso_elenco"] = {k: unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower().strip()[:40]
                            for k, v in peso.items() if k in ("desfalques", "diferenca_tecnica", "superior", "importancia")} if isinstance(peso, dict) else {}
    out = {}
    for l in resposta.get("linhas") or []:
        try:
            i = int(l.get("id"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= i <= n and str(l.get("veredito") or "").strip():
            out[i] = {**geral, "odd_analisada": apostas[i - 1].get("odd") if len(apostas) >= i else None, **{c: l.get(c) for c in ("prob_final", "veredito", "odd_minima", "resumo", "fato_contra")},
                      "confianca": _confianca(l.get("confianca") or resposta.get("confianca"), apostas[i - 1] if len(apostas) >= i else None)}
    if not out:
        raise RuntimeError("resposta sem veredito por linha")
    return out


def montar_prompt(linhas_jogo, dados):
    """linhas_jogo: [(aposta, info)] do mesmo jogo; dados: o que foi coletado do jogo (ESPN, notícias...)."""
    a, info = linhas_jogo[0][0], dados
    linhas = [INSTRUCOES, "", "=== JOGO ===",
              f"Agora: {AGORA:%d/%m/%Y %H:%M} UTC | Jogo: {a['jogo']} | {a['esporte']} - {a['liga']} | início {a['inicio']} (UTC)",
              "", f"=== LINHAS EM ANÁLISE ({len(linhas_jogo)}) ===",
              *[t for i, (x, y) in enumerate(linhas_jogo, 1) for t in _linha_txt(i, x, y)], "",
              "=== DADOS COLETADOS ==="]
    if a.get("esporte") == "Basquete":
        linhas[1:1] = ["", INSTRUCOES_BASQ]
        for titulo, chave in (("[alta] Eficiência da temporada (ESPN; posses estimadas pela fórmula FGA-ORB+TOV+0,44xFTA)", "basq_eficiencia"),
                              ("[alta] Pontos por quarto na temporada, no mando de hoje (placares ESPN / API oficial da EuroLeague)", "basq_quartos"),
                              ("[alta] EuroLeague (API oficial): campanha em casa x fora, últimos 5 e árbitros", "basq_euroleague"),
                              ("[alta] Principais jogadores: líderes de estatísticas da temporada (ESPN)", "basq_principais"),
                              ("[alta] Descanso e sequência de jogos (calendário ESPN)", "basq_descanso"),
                              ("[alta] Campanha, casa x fora e momento (ESPN)", "basq_contexto"),
                              ("[média] Projeção de modelo", "basq_bpi"), ("[alta] Confronto direto na temporada (ESPN)", "basq_h2h")):
            v = info.get(chave) or []
            linhas.append(f"{titulo}:" + ("".join(f"\n- {x}" for x in v) if v else " nenhum dado"))
    perfil = list(dict.fromkeys(c for x, _ in linhas_jogo for c in (x.get("mercado_info") or {}).get("contexto") or []))
    if perfil:  # mercados de chutes/escanteios: perfil dos times (estilo de jogo e momento)
        linhas.append("[alta] Perfil de chutes/escanteios (football-data.co.uk):" + "".join(f"\n- {x}" for x in perfil))
    if info.get("base_stats"):
        linhas.append("[alta] Base própria, forma recente (feito x sofrido por jogo; ESPN conferida):" + "".join(f"\n- {x}" for x in info["base_stats"]))
    for titulo, chave in (("[alta] Necessidade no campeonato (tabela ESPN: título, vaga, rebaixamento/eliminação, sem objetivo)", "contexto_tabela"),
                          ("[alta] Mando de campo: em casa x fora, gols depois dos 75' e público (ESPN)", "mando"),
                          ("[alta] Árbitro (football-data; faltas/cartões por jogo = jogo picado ou corrido)", "arbitro"),
                          ("[alta] Últimos 5 jogos (ESPN)", "ultimos_5"), ("[alta] Tabela (ESPN)", "tabela"),
                          ("[alta] Lesões (ESPN)", "lesoes"), ("[alta] Escalações (confirmadas, ou prováveis se indicado)", "escalacoes"),
                          ("[alta] Gols e xG recentes (football-data.co.uk)", "xg"), ("[média] Força Elo (clubelo.com)", "elo"),
                          ("Notícias (grau de confiança de cada fonte entre colchetes)", "noticias")):
        if a.get("esporte") == "Basquete" and chave in ("tabela", "xg", "elo", "mando", "arbitro"):
            continue  # só valem para futebol (a campanha do basquete já vem acima)
        v = info.get(chave) or []
        linhas.append(f"{titulo}:" + ("".join(f"\n- {x}" for x in v) if v else " nenhum dado"))
    return "\n".join(linhas)


# ---------------------------------------------------------------- orquestração
def fila_de_jogos(resumo, unicas, cfg, revisao, chave_jogo, escalacao=False, na_planilha=(), cortadas=()):
    """Jogos para a IA analisar agora (uma análise por jogo, com todas as linhas dele), em ordem de prioridade.
    na_planilha: linhas que já estão na planilha sem parecer: passam na frente e não ficam de fora pelo limite da rodada (até analises_teto).
    cortadas: linhas que os filtros vão tirar da planilha de qualquer jeito: só usam vaga que sobrar (usuário, 29/12/2026: "melhore o fluxo entre planilha e IA")."""
    jogos = {}
    for k in resumo:
        jogos.setdefault(chave_jogo(unicas[k]), []).append(k)
    itens = []
    for ks in jogos.values():
        h = (datetime.fromisoformat(unicas[ks[0]]["inicio"].replace("Z", "+00:00")) - AGORA).total_seconds() / 3600
        if h <= 0:
            continue
        ks.sort(key=lambda k: (resumo[k]["selo"] != "confirmada", -resumo[k]["ev_ajustado"]))
        ks = ks[:int(cfg.get("analista_linhas_por_jogo", 14))]
        falta = any(not resumo[k].get("parecer") for k in ks)
        feitos = [resumo[k]["analisado_em"] for k in ks if resumo[k].get("analisado_em")]
        idade = (AGORA - datetime.fromisoformat(max(feitos))).total_seconds() / 3600 if feitos else 99
        perto = h <= float(cfg.get("revisao_janela_horas", 6))
        # reanálise perto do jogo (escalação/lesões): só se o parecer tem mais de 3 h e ainda não viu a escalação
        rever = perto and idade >= 3 and not any(resumo[k].get("com_escalacao") for k in ks)
        if not falta and not rever and not escalacao:
            continue
        util = any(not resumo[k].get("parecer") and k not in cortadas for k in ks)
        espera = any(k in na_planilha and not resumo[k].get("parecer") for k in ks)
        itens.append(((not espera, not util, not falta, not perto, resumo[ks[0]]["selo"] != "confirmada", -resumo[ks[0]]["ev_ajustado"]), ks))
    itens.sort(key=lambda t: t[0])
    n = int(cfg.get("analises_por_revisao", 5) if revisao else cfg.get("analises_por_busca", 6))
    n = max(n, min(sum(not o[0] for o, _ in itens), int(cfg.get("analises_teto", 12))))
    return [ks for _, ks in itens[:n]]


def enriquecer(res, cfg, revisao=False, pendentes=(), escalacao=False, cortadas=(), so_estas=False):
    """Calcula mercado/modelo para todas as apostas e pede parecer da IA para as melhores.
    revisao=True: roda ao longo do dia, sem buscar odds; reanalisa jogos das próximas horas (escalação/lesões).
    escalacao=True: 20 min antes do jogo, reanalisa tudo o que recebeu (só os jogos com aposta pendente).
    pendentes: apostas da planilha ainda sem parecer que já saíram da busca; recebem o parecer em p["analise"].
    cortadas: [(jogo, mercado, seleção)] que não vão para a planilha: ficam no fim da fila."""
    from bot import chave_jogo
    antigos = {(a["jogo"], a["mercado"], a["selecao"]): a.get("analise") or {} for a in res["apostas"]}
    unicas = {}
    for a in res["apostas"]:
        k = (a["jogo"], a["mercado"], a["selecao"])
        if k not in unicas or a["odd"] > unicas[k]["odd"]:
            unicas[k] = a
    da_busca = {(chave_jogo(a), a["mercado"], a["selecao"]) for a in unicas.values()}
    avulsas, esperam = {}, {(chave_jogo(p), p["mercado"], p["selecao"]) for p in pendentes}
    for p in pendentes:
        if (chave_jogo(p), p["mercado"], p["selecao"]) not in da_busca:
            k = (p["jogo"], p["mercado"], p["selecao"])
            avulsas[k] = unicas[k] = p
    resumo = {}
    for k, a in unicas.items():
        mi = a.get("mercado_info") or {}
        base = mi.get("odds_referencia") or {n: m["odd"] for n, m in (mi.get("melhores") or {}).items()}
        p_merc = a["prob"] if a.get("por_modelo") else (prob_shin(base).get(a["selecao"]) or a["prob"])
        try:
            p_mod, pares = prob_modelo(a)
        except Exception as e:
            print(f"  modelo {a['jogo']}: {e}")
            p_mod, pares = None, None
        p_fin = 0.7 * p_merc + 0.3 * p_mod if p_mod is not None else p_merc
        ev = (p_fin * a["odd"] - 1) * mi.get("fator_ev", 1)  # linhas que devolvem parte da aposta valem menos
        resumo[k] = {"p_mercado": round(p_merc, 4), "p_modelo": round(p_mod, 4) if p_mod is not None else None,
                     "p_final": round(p_fin, 4), "ev_ajustado": round(ev, 4), "pares": pares,
                     "selo": "confirmada" if ev >= cfg["ev_minimo"] else "descartada"}
    # parecer da IA só para as melhores confirmadas (cota grátis é pequena)
    # mantém o parecer anterior de quem não for reanalisado agora
    for k, info in resumo.items():
        for c in ("parecer", "ia", "analisado_em", "com_escalacao", "ultimos_5", "tabela", "lesoes", "escalacoes", "xg", "elo", "noticias",
                  "basq_eficiencia", "basq_principais", "basq_descanso", "basq_contexto", "basq_bpi", "basq_h2h", "contexto_tabela", "basq_quartos", "mando", "arbitro", "basq_euroleague", "base_stats"):
            if c in antigos.get(k, {}):
                info[c] = antigos[k][c]
    fila = fila_de_jogos(resumo, unicas, cfg, revisao, chave_jogo, escalacao, {k for k, a in unicas.items() if (chave_jogo(a), a["mercado"], a["selecao"]) in esperam}, set(cortadas))
    if so_estas:                  # só os jogos com aposta da planilha esperando parecer
        fila = [ks for ks in fila if any((chave_jogo(unicas[k]), unicas[k]["mercado"], unicas[k]["selecao"]) in esperam and not resumo[k].get("parecer") for k in ks)]
    n = len(fila)
    for i, ks in enumerate(fila):
        if time.monotonic() - INICIO > LIMITE_SEG:
            print("  tempo do analista esgotado; o resto fica sem parecer")
            break
        a = unicas[ks[0]]
        info = {"pares": resumo[ks[0]].get("pares")}  # dados do jogo, iguais para todas as linhas
        print(f"  analisando {a['jogo']} ({len(ks)} linha(s)) ...", flush=True)
        import coletor
        nba_nova = a.get("sport_key") == "basketball_nba" and bool(coletor._novas())
        if nba_nova:  # modelo de 30/12: desfalques do relatório oficial da NBA e da balldontlie, líderes da nossa base; sem ESPN
            import base_stats
            import lesoes_nba
            lesoes, fonte = lesoes_nba.desfalques((a["casa_time"], a["fora_time"]), a["inicio"])
            info.update(fonte=fonte, lesoes=lesoes if lesoes is not None else [], basq_principais=base_stats.lideres(a))
            if lesoes is None:
                print("    desfalques: nem o relatório oficial nem a balldontlie responderam", flush=True)
        try:
            info.update({} if nba_nova else coletar_espn(a))
        except Exception as e:
            print(f"    ESPN: {e}")
        if a.get("esporte") == "Futebol":
            try:
                import contexto
                info["contexto_tabela"] = [x["txt"] for x in (contexto.necessidade(a.get("sport_key"), a["casa_time"]),
                                                               contexto.necessidade(a.get("sport_key"), a["fora_time"])) if x]
                import futebol_perfil
                lg = ESPN.get(a.get("sport_key", ""))
                info["mando"] = [x for x in (futebol_perfil.mando_txt(lg, a["casa_time"], "casa"),
                                             futebol_perfil.mando_txt(lg, a["fora_time"], "fora")) if x] if lg else []
                _, eid = espn_evento(a)
                arb = futebol_perfil.arbitro_do_jogo(lg, eid) if eid else None
                fd = next((l[4] for l in __import__("coletor").LIGAS if l[3] == a.get("sport_key")), None)
                info["arbitro"] = [futebol_perfil.arbitro_txt(fd, arb) or f"Árbitro: {arb} (sem histórico grátis desta liga)"] if arb else []
            except Exception as e:
                print(f"    contexto: {e}")
        if a.get("sport_key") == "basketball_euroleague":
            try:
                import contexto
                info["contexto_tabela"] = [x["txt"] for x in (contexto.necessidade_euroleague(a["casa_time"]),
                                                               contexto.necessidade_euroleague(a["fora_time"])) if x]
                info.update(euroleague_info(a))
            except Exception as e:
                print(f"    EuroLeague: {e}")
        elif a.get("esporte") == "Basquete":
            try:
                import contexto
                info["contexto_tabela"] = [x["txt"] for x in (contexto.necessidade_nba(a["casa_time"]), contexto.necessidade_nba(a["fora_time"])) if x]
            except Exception as e:
                print(f"    contexto nba: {e}")
            try:
                info.update({} if nba_nova else basquete_espn(a))
                if nba_nova:
                    import nba_perfil
                    info["basq_quartos"] = [x for x in (nba_perfil.perfil_txt(a["casa_time"], "casa"), nba_perfil.perfil_txt(a["fora_time"], "fora")) if x]
            except Exception as e:
                print(f"    ESPN basquete: {e}")
            try:
                aplicar_lista_nba(info, a, lista_nba(a["inicio"]))
            except Exception as e:  # sem a lista oficial, vale a lista de lesões da ESPN
                print(f"    lista oficial da NBA: {e}")
        try:
            import base_stats
            info["base_stats"] = base_stats.linhas_ia(a)
        except Exception as e:
            info["base_stats"] = []
            print(f"    base de stats: {type(e).__name__} {e}")
        info["xg"] = xg_recente(a, info.get("pares"))
        info["elo"] = elo(a)
        try:
            info["noticias"] = noticias(a)
        except Exception as e:
            info["noticias"] = []
            print(f"    notícias: {e}")
        try:
            t0 = time.monotonic()
            resposta, fonte_ia = parecer(montar_prompt([(unicas[k], resumo[k]) for k in ks], info))
            por_linha = separar_pareceres(resposta, len(ks), [unicas[k] for k in ks], info.get("lesoes"), info.get("basq_principais"))
            for j, k in enumerate(ks, 1):
                resumo[k].update({c: v for c, v in info.items() if c != "pares"})
                if j not in por_linha:
                    continue
                velho = (resumo[k].get("parecer") or {}).get("veredito")
                resumo[k].pop("mudou_de", None)
                if velho and velho != por_linha[j]["veredito"]:
                    resumo[k]["mudou_de"] = velho
                resumo[k].update({"parecer": por_linha[j], "ia": fonte_ia, "analisado_em": datetime.now(timezone.utc).isoformat(),
                                  "com_escalacao": any("confirmados" in x for x in info.get("escalacoes") or [])})
            try:  # guarda cada sugestão para medir a assertividade da IA; se falhar, não atrapalha a análise
                import historico_ia
                historico_ia.guardar([historico_ia.registro(unicas[k], resumo[k]) for j, k in enumerate(ks, 1) if j in por_linha])
            except Exception as e:
                print(f"    histórico da IA: {e}")
            v = [x["veredito"] for x in por_linha.values()]
            print(f"    {fonte_ia} em {time.monotonic() - t0:.0f}s: {len(v)}/{len(ks)} linha(s), {sum('NAO' in x.upper().replace('Ã', 'A') for x in v)} reprovada(s) | "
                  f"notícias {len(info.get('noticias') or [])}, lesões {len(info.get('lesoes') or [])}")
        except Exception as e:
            for k in ks:
                resumo[k]["parecer_erro"] = str(e)[:300]
            print(f"    IA: {e}")
        if i < n - 1:
            time.sleep(13)  # respeita o limite por minuto do plano grátis
    for k, p in avulsas.items():
        if resumo[k].get("parecer"):
            p["analise"] = {c: resumo[k][c] for c in ("parecer", "ia", "analisado_em")}
    for a in res["apostas"]:
        info = resumo.get((a["jogo"], a["mercado"], a["selecao"]))
        if info:
            a["analise"] = {k: v for k, v in info.items() if k != "pares"}
    res["analista"] = {"rodou": AGORA.isoformat(), "revisao": revisao, "analisadas": sum(1 for v in resumo.values() if "parecer" in v),
                       "confirmadas": sum(1 for v in resumo.values() if v["selo"] == "confirmada"),
                       "descartadas": sum(1 for v in resumo.values() if v["selo"] == "descartada")}
    return res


# ---------------------------------------------------------------- conferência de resultados (ESPN, grátis)
ESTAT = {"finalizacoes": "totalShots", "chutes_gol": "shotsOnTarget", "escanteios": "wonCorners"}


_EL_COPIA = {}   # temporada -> (relógio, jogos): a conferência dos resultados pede a mesma tabela uma vez por aposta


def _euroleague_jogos(vale=600):
    hoje = datetime.now(timezone.utc)
    ano = hoje.year if hoje.month >= 8 else hoje.year - 1
    c = _EL_COPIA.get(ano)
    if not c or time.monotonic() - c[0] > vale:
        c = _EL_COPIA[ano] = (time.monotonic(), json.loads(_get(f"https://api-live.euroleague.net/v2/competitions/E/seasons/E{ano}/games"))["data"])
    return c[1]


def _euroleague_jogo(casa, fora, inicio):
    import contexto
    ini = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    for g in _euroleague_jogos(55):   # o resultado sai logo depois do fim do jogo
        try:
            d = datetime.fromisoformat((g.get("utcDate") or g["date"]).replace("Z", "+00:00"))
            d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if abs((d - ini).total_seconds()) > 36 * 3600:
            continue
        if (contexto.achar_el(casa, [g["local"]["club"]["name"]]) and contexto.achar_el(fora, [g["road"]["club"]["name"]])):
            return g
    return None


def euroleague_info(a):
    """Campanha casa/fora, últimos 5, árbitros (API oficial) e pontos por quarto no mando."""
    import contexto
    import nba_perfil
    jogos = [g for g in _euroleague_jogos() if g.get("played")]
    out = {"basq_quartos": [x for x in (nba_perfil.perfil_txt(a["casa_time"], "casa", "euroleague"),
                                        nba_perfil.perfil_txt(a["fora_time"], "fora", "euroleague")) if x], "basq_euroleague": []}
    for nome, lado in ((a["casa_time"], "local"), (a["fora_time"], "road")):
        k = contexto.achar_el(nome, list({g["local"]["club"]["name"] for g in jogos}))
        if not k:
            continue
        meus = sorted([g for g in jogos if k in (g["local"]["club"]["name"], g["road"]["club"]["name"])], key=lambda g: g["date"])
        res = lambda g: (g["local"]["score"] > g["road"]["score"]) == (g["local"]["club"]["name"] == k)
        mando = [g for g in meus if g[lado]["club"]["name"] == k]
        v = sum(res(g) for g in mando)
        ult = "".join("V" if res(g) else "D" for g in meus[-5:])
        out["basq_euroleague"].append(f"{k}: {v}-{len(mando) - v} {'em casa' if lado == 'local' else 'fora'} | últimos 5: {ult}")
    g = _euroleague_jogo(a["casa_time"], a["fora_time"], a["inicio"])
    if g:
        arbs = [(g.get(f"referee{i}") or {}).get("name") for i in (1, 2, 3)]
        arbs = [x for x in arbs if x]
        if arbs:
            out["basq_euroleague"].append("Árbitros: " + ", ".join(arbs))
    return out


def _res_linha(diff):
    """Resultado contra a linha. Linhas ,25/,75 (asiáticas) dividem a aposta em duas: meia vitória ou meia derrota."""
    return ("ganhou" if diff > 0.3 else "meia vitória" if diff > 0 else "anulada" if diff == 0
            else "meia derrota" if diff > -0.3 else "perdeu")


def teve_prorrogacao(s):
    """Futebol: o jogo foi além dos 90 minutos? As apostas valem só o tempo normal (com os acréscimos)."""
    c = s.get("header", {}).get("competitions", [{}])[0]
    return (c.get("status", {}).get("type", {}).get("name") in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN")
            or any(len(x.get("linescores") or []) > 2 for x in c.get("competitors", [])))


def _ficha_espn(p):
    """Resumo da ESPN do jogo encerrado, ou None (não achado ou ainda em andamento)."""
    liga, eid = espn_evento({"sport_key": p.get("sport_key", ""), "inicio": p["inicio"],
                             "casa_time": p["casa_time"], "fora_time": p["fora_time"]})
    if not eid:
        return None
    s = json.loads(_get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
    comp = s.get("header", {}).get("competitions", [{}])[0]
    if comp.get("status", {}).get("type", {}).get("completed") is not True:
        return None
    return s if {"home", "away"} <= {c.get("homeAway") for c in comp.get("competitors", [])} else None


def _futebol_reserva(p, agora=None):
    """Futebol com a ESPN falhando: o jogo visto pela Unibet, sem consulta nova (pedido do usuário, 26/12/2026: "com a regra de
    segurança"). Só vale se a ESPN está recusando (ou falhou e já se passaram 6 h do início), 2h30 depois do início, com os mesmos
    times e horário e com o fim do jogo visto pelo monitor (fotos_cantos: relógio parado depois dos 90). Na dúvida, espera a ESPN."""
    import espn
    import fotos_cantos
    passou = (agora or datetime.now(timezone.utc)) - datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
    if passou < timedelta(hours=2, minutes=30) or not (espn.falhando() or passou >= timedelta(hours=6)):
        return None
    if not fotos_cantos.mesmo_jogo(p):
        return None
    return fotos_cantos.resumo_unibet(p.get("evento_id"))


def resultado_espn(p):
    """Resultado final de uma aposta da planilha: (placar_txt, ganhou/perdeu/anulada) ou None. NBA: balldontlie, com a ESPN de reserva;
    EuroLeague: API oficial; o resto: ESPN, e no futebol a Unibet se a ESPN falhar (_futebol_reserva)."""
    import balldontlie
    nba = balldontlie.lados(p) if balldontlie.serve(p) else None
    if nba is None and p.get("sport_key") == "basketball_nba" and __import__("coletor")._novas():  # sem ESPN: a reserva é o OddsPapi
        import oddspapi
        nba = oddspapi.placar_nba(p) or False
        if nba:
            p["fonte_resultado"] = "OddsPapi"
    if nba is False:  # ainda não acabou
        return None
    if nba:
        lados, s = nba, {}
    elif p.get("sport_key") == "basketball_euroleague":  # API oficial da EuroLeague no mesmo formato
        g = _euroleague_jogo(p["casa_time"], p["fora_time"], p["inicio"])
        if not g or not g.get("played"):
            return None
        lados = {k: {"score": g[o]["score"], "linescores": [{"value": (g[o].get("partials") or {}).get(f"partials{i}") or 0} for i in range(1, 5)]}
                 for k, o in (("home", "local"), ("away", "road"))}
        s = {}
    elif p.get("sport_key", "").startswith("soccer") and p["sport_key"] not in ESPN:  # copas da Bélgica e da Turquia: placar da Unibet
        import fotos_cantos
        s = fotos_cantos.resumo_unibet(p.get("evento_id"))
        if not s:
            return None
        lados = {c["homeAway"]: c for c in s["header"]["competitions"][0]["competitors"]}
    else:
        import espn
        antes, erro = espn.FALHAS[0], None
        try:
            s = _ficha_espn(p)
        except Exception as e:
            s, erro = None, e
        if not s and p.get("sport_key", "").startswith("soccer") and (erro or espn.FALHAS[0] > antes):
            s = _futebol_reserva(p)
            if s:
                p["fonte_resultado"] = "Unibet"
        if not s:
            if erro:
                raise erro
            return None
        lados = {c["homeAway"]: c for c in s["header"]["competitions"][0]["competitors"]}
    gc, gf = float(lados["home"].get("score") or 0), float(lados["away"].get("score") or 0)
    est = {}
    for t in s.get("boxscore", {}).get("teams", []):
        lado = "home" if t.get("team", {}).get("id") == lados["home"]["team"]["id"] else "away"
        est[lado] = {x["name"]: float(x["displayValue"]) for x in t.get("statistics", [])
                     if x.get("name") in ESTAT.values() and str(x.get("displayValue", "")).replace(".", "").isdigit()}
    merc, sel = p["mercado"], p["selecao"]
    prorrogou = p.get("sport_key", "").startswith("soccer") and teve_prorrogacao(s)
    if prorrogou:  # placar dos 90 minutos; as estatísticas da ESPN somam a prorrogação, então só valem os escanteios da narração
        if any(len(lados[k].get("linescores") or []) < 2 for k in ("home", "away")):
            return None
        gc, gf = (sum(float(x.get("displayValue") or x.get("value") or 0) for x in lados[k]["linescores"][:2]) for k in ("home", "away"))
        est = {}
    placar = f"{gc:g} x {gf:g}" + (" (90 min)" if prorrogou else "")
    if merc in ("h2h_1t", "gols_1t", "spreads_1t"):  # futebol, 1º tempo: gols por tempo da ESPN
        g1 = {k: (c.get("linescores") or [None])[0] for k, c in lados.items()}
        if any(x is None or len(lados[k].get("linescores") or []) < 2 for k, x in g1.items()):
            return None
        gc, gf = (float(g1[k].get("displayValue") or g1[k].get("value") or 0) for k in ("home", "away"))
        placar += f" | 1t: {gc:g} x {gf:g}"
        merc = {"h2h_1t": "h2h", "gols_1t": "totals", "spreads_1t": "spreads"}[merc]
    if merc == "gols_time":
        resto, linha = sel.rsplit(" ", 1)
        time_, lado_txt = resto.rsplit(" ", 1)
        diff = (gc if casar(time_, [p["casa_time"], p["fora_time"]]) == p["casa_time"] else gf) - float(linha)
        return placar, _res_linha(diff if lado_txt == "Over" else -diff)
    if merc == "h2h":
        venc = p["casa_time"] if gc > gf else p["fora_time"] if gf > gc else "Draw"
        return placar, ("ganhou" if sel == venc else "perdeu")
    if merc == "btts":
        ambos = gc > 0 and gf > 0
        return placar, ("ganhou" if (sel == "Sim") == ambos else "perdeu")
    if merc == "spreads":
        time_, linha = sel.rsplit(" ", 1)
        meu, outro = (gc, gf) if time_ == p["casa_time"] else (gf, gc)
        return placar, _res_linha(meu + float(linha) - outro)
    if merc.startswith("pontos_"):  # basquete: total por time, 1º tempo e quartos (placar por quarto da ESPN)
        qs = {k: [float(x.get("displayValue") or x.get("value") or 0) for x in c.get("linescores", [])] for k, c in lados.items()}
        per = merc.replace("pontos_", "").replace("_time", "")
        idx = {"time": None, "1t": [0, 1], "q1": [0], "q2": [1], "q3": [2], "q4": [3]}.get(per, "x")
        if idx == "x" or (idx and any(len(v) < max(idx) + 1 for v in qs.values())):
            return None
        pts = {k: (sum(v[i] for i in idx) if idx else (gc if k == "home" else gf)) for k, v in qs.items()}
        resto, linha = sel.rsplit(" ", 1)
        if merc.endswith("_time") or per == "time":
            time_, lado_txt = resto.rsplit(" ", 1)
            valor = pts["home" if casar(time_, [p["casa_time"], p["fora_time"]]) == p["casa_time"] else "away"]
        else:
            lado_txt, valor = resto, pts["home"] + pts["away"]
        placar += f" | {per}: {valor:g}"
        diff = valor - float(linha)
        diff = diff if lado_txt == "Over" else -diff
        return placar, ("ganhou" if diff > 0 else "perdeu" if diff < 0 else "anulada")
    if merc == "escanteios_1t":
        import canto_limite
        valor = canto_limite.cantos_do_jogo(s)["1T"]
        if valor is None:
            import fotos_cantos
            valor = fotos_cantos.cantos_vistos(p.get("evento_id"), "1T")
        if valor is None:
            return None
        lado_txt, linha = sel.rsplit(" ", 1)
        diff = valor - float(linha)
        return placar + f" | escanteios 1t: {valor:g}", _res_linha(diff if lado_txt == "Over" else -diff)
    base = merc.replace("_time", "")
    if merc == "totals":
        valor = gc + gf
        lado_txt, linha = sel.rsplit(" ", 1)
    elif base in ESTAT:
        chave = ESTAT[base]
        if merc.endswith("_time"):
            resto, linha = sel.rsplit(" ", 1)
            time_, lado_txt = resto.rsplit(" ", 1)
            lado = "home" if casar(time_, [p["casa_time"], p["fora_time"]]) == p["casa_time"] else "away"
            valor = None if prorrogou and base == "escanteios" else est.get(lado, {}).get(chave)  # a ESPN soma a prorrogação
        else:
            lado_txt, linha = sel.rsplit(" ", 1)
            a, b = est.get("home", {}).get(chave), est.get("away", {}).get(chave)
            valor = None if a is None or b is None else a + b
            if prorrogou and base == "escanteios":
                import canto_limite
                valor = canto_limite.cantos_do_jogo(s)["FT"]
        if valor is None:
            return None
        placar += f" | {base}: {valor:g}"
    else:
        return None
    diff = valor - float(linha)
    return placar, _res_linha(diff if lado_txt == "Over" else -diff)
