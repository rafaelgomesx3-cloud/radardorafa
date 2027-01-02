"""Modelo de 30/12/2026: com "fontes_diretas": false, nenhuma consulta sai para a Unibet nem para a Pinnacle. A porta é uma só (coletor._json,
coletor.pinnacle e coletor.kambi_ofertas) e aqui ela é atendida com o API-Football e a balldontlie, já no formato de sempre (ponte.py).

Endereço que nenhuma fonte nova cobre (tênis, listas de outros esportes, Pinnacle ao vivo) é recusado aqui dentro: não sai para a internet.
Fonte fora do ar = "em descanso", como já era com a Unibet: o radar espera, e nunca volta às fontes antigas."""
import re
import time
from datetime import datetime, timedelta, timezone

import api_futebol
import balldontlie
import cantos_pre
import coletor
import fluxo
import nba_pre
import ponte
import propline

LIGADO = [False]
# BASQUETE NO MODELO ATUAL (pedido do usuário, 29/12/2026; config "basquete_atual"): NBA e EuroLeague seguem com a Unibet contra a Pinnacle, no pré e ao vivo, porque a regra
# atual dá lucro e o modelo novo ainda não provou ser melhor. O resto (futebol, tênis, ESPN) segue o modelo novo. O modelo novo da NBA só anota (sombra_nba.py).
BASQ_ATUAL = [False]
# SÓ FONTE PAGA (pedido do usuário, 29/12/2026: "não quero mais usar API grátis"; config "so_fontes_pagas"): futebol = API-Football, NBA ao vivo = balldontlie. Nenhuma das duas
# cobre a EuroLeague, que para. Desligadas: Unibet, Pinnacle, ESPN, The Odds API, OddsPapi, SportsAPI, sites da NBA e da EuroLeague.
SO_PAGAS = [False]
PRE_NBA = [False]                 # exceção pedida por ele no mesmo dia: o pré-jogo da NBA usa o OddsPapi (Pinnacle) com a balldontlie (casas). Só nba_pre.py pode consultar
EL_CREDITOS = [False]             # outra exceção pedida por ele: EuroLeague ao vivo com o placar do site oficial (gatilho) e os créditos grátis da The Odds API (odd das casas), em el_vivo.py
NBA_CREDITOS = [False]            # NBA sem o plano de odds da balldontlie: placar dela, total aos 42' com 1 crédito (nba_creditos.py), pré-jogo só com o OddsPapi
ODDS_API = [False]                # True só durante a leitura do el_vivo.py: nenhum outro programa gasta crédito
_CORTADAS = re.compile(r"^https?://[^/]*(?:the-odds-api\.com|oddspapi\.io|sportsapi\.com\.br|euroleague\.net|nba\.com|pinnacle\.com|kambicdn\.com|espn\.com)(?:[/:?]|$)")
JOGOS_BASQ = set()                # ids da Unibet que são jogos de basquete: só eles podem ser lidos direto
VALE = {"agenda": 3 * 3600, "pre": 20 * 60, "vivo": 25, "odds": 25, "canto": 10, "nba": 12, "nba_odds": 30}   # segundos de cada cópia (uma volta do monitor)
_COPIA = {}                       # chave -> (relógio, dado)
SK_PIN = {l[1]: l[3] for l in coletor.LIGAS + coletor.LIGAS_BASQ}
SK_CAM = {l[2]: l[3] for l in coletor.LIGAS + coletor.LIGAS_BASQ}
VELHA_NBA = 1200                  # odds sem mudança há 20 min (o intervalo dura 15): mercado parado. Conferir o ritmo real no teste
VISTOS_FIM = set()                # jogos que já acabaram: não entram mais no pedido ao vivo
ACABOU = ("FT", "AET", "PEN", "PST", "CANC", "ABD", "AWD", "WO")


class Odd(float):
    """Odd que sabe de qual casa veio."""
    casa = None


def ligar(cfg):
    LIGADO[0] = cfg.get("fontes_diretas", True) is False
    SO_PAGAS[0] = LIGADO[0] and bool(cfg.get("so_fontes_pagas", False))
    BASQ_ATUAL[0] = LIGADO[0] and not SO_PAGAS[0] and bool(cfg.get("basquete_atual", False))
    PRE_NBA[0] = SO_PAGAS[0] and bool(cfg.get("nba_pre_oddspapi", False))
    EL_CREDITOS[0] = SO_PAGAS[0] and bool(cfg.get("el_creditos", False))
    NBA_CREDITOS[0] = SO_PAGAS[0] and bool(cfg.get("nba_creditos", False))
    propline.LIGADA[0] = SO_PAGAS[0] and bool(cfg.get("propline", False))   # só o basquete
    propline.ANOTA[0] = bool(cfg.get("propline_sombra", False))
    propline.COM_CANDIDATAS[0] = bool(cfg.get("propline_candidatas", False))
    fluxo.LIGADO[0] = bool(cfg.get("fluxo_odds", True))
    propline.CONFERE[0] = cfg.get("sincronia_basquete_seg", 15)
    if NBA_CREDITOS[0]:
        nba_pre.CASAS_PAPI[:] = cfg.get("nba_pre_casas", nba_pre.CASAS_PAPI)
    if SO_PAGAS[0]:
        cfg["aovivo_euroleague"] = EL_CREDITOS[0]
        nba_pre.IDADE_MAX[0] = 60 * cfg.get("nba_pre_idade_max_min", 60)
    if LIGADO[0]:
        balldontlie.POR_MINUTO = cfg.get("balldontlie_por_minuto", 5)  # por programa. Plano ALL-STAR: 60 no total; 25 deixa monitor e robô juntos abaixo disso
        # NBA com a bola rolando: 4% rende mais que 6% e dá 30% mais apostas em 742 jogos (backtest/margem_basquete.py; ok do usuário em 28/12/2026)
        cfg["tenis_ativo"] = bool(cfg.get("tenis_ativo_novo", False))  # odds do tênis só vinham da Unibet e da Pinnacle: em pausa
        # os créditos grátis são todos do pré-jogo do basquete (nba_pre.py): nenhum outro programa gasta
        cfg.update(lote_ativo=False, acompanhar_ativo=False, oddspapi_varredura=False)
        if BASQ_ATUAL[0]:             # basquete como hoje: preço de agora da Pinnacle no pré (OddsPapi) e confirmação ao vivo (créditos grátis), só para ele
            cfg["aovivo_confirma_futebol"] = 0
        else:
            cfg.update(regra_nova(cfg), aovivo_confirma_dia=0, oddspapi_preco_agora=False, oddspapi_conferir=False)


def cortar(url):
    """Levanta SemLeitura se o endereço é de uma fonte grátis desligada: a consulta não sai."""
    if EL_CREDITOS[0] and ".euroleague.net/" in url or (EL_CREDITOS[0] or NBA_CREDITOS[0]) and ODDS_API[0] and "the-odds-api.com/" in url:
        return
    if SO_PAGAS[0] and _CORTADAS.search(url):
        raise coletor.SemLeitura("fonte grátis desligada")


def regra_nova(cfg):
    """O que muda na NBA ao vivo quando o preço justo é a nossa conta: valores medidos com ela, não com a Pinnacle."""
    return {"nba_ev_rolando": cfg.get("nba_ev_rolando_novo", 0.04), "nba_time_over": cfg.get("nba_time_over_novo", cfg.get("nba_time_over"))}


_PIN_BASQ = re.compile(r"/sports/4/|/leagues/(?:%s)/" % "|".join(str(l[1]) for l in coletor.LIGAS_BASQ))


def direta(url):
    """Só o basquete, e só com "basquete_atual": a consulta sai para a Pinnacle ou para a Unibet, como sempre foi."""
    if not BASQ_ATUAL[0]:
        return False
    if url.startswith(coletor.PIN):
        return bool(_PIN_BASQ.search(url))
    if m := _JOGO.search(url):
        return all(i in JOGOS_BASQ for i in m[1].split(","))
    return "/listView/basketball/" in url


def anotar_basquete(url, d):
    """Guarda os ids da lista da Unibet que acabou de ser lida."""
    if BASQ_ATUAL[0] and "/listView/basketball/" in url:
        JOGOS_BASQ.update(str(e["event"]["id"]) for e in d.get("events", []))


def _agora():
    return datetime.now(timezone.utc)


def _copia(k, vale, buscar):
    """Resposta guardada; None da fonte não apaga a cópia, mas ela não serve depois de vencida."""
    c = _COPIA.get(k)
    if c and time.monotonic() - c[0] < vale:
        return c[1]
    d = buscar()
    if d is None:
        raise coletor.EmDescanso(f"{k[0]}: fonte sem resposta agora")
    _COPIA[k] = (time.monotonic(), d)
    return d


# ---------------------------------------------------------------- futebol
def agenda(dia):
    """Jogos das nossas ligas no dia (UTC): um pedido traz o mundo inteiro."""
    return _copia(("agenda", dia), VALE["agenda"], lambda: (lambda r: None if r is None else [f for f in r if ponte.liga(f)])(
        api_futebol.pegar("fixtures", True, date=dia)))


def _dias(*difs):
    return [f"{_agora() + timedelta(days=d):%Y-%m-%d}" for d in difs]


def _inicio(f):
    return datetime.fromisoformat(f["fixture"]["date"])


def em_jogo():
    """Ids que podem estar rolando: começam em até 2 min ou começaram há menos de 3 h, e não acabaram."""
    t = _agora()
    dias = _dias(0) + ([_dias(-1)[0]] if t.hour < 4 else [])
    return [f["fixture"]["id"] for d in dias for f in agenda(d) if t - timedelta(hours=3) <= _inicio(f) <= t + timedelta(minutes=2)
            and f["fixture"]["id"] not in VISTOS_FIM and f["fixture"]["status"]["short"] not in ("PST", "CANC", "ABD", "AWD", "WO")]


def _vivos():
    ids = em_jogo()
    if not ids:
        return []
    r = _copia(("ao vivo",), VALE["canto"] if janela_canto() else VALE["vivo"], lambda: api_futebol.ao_vivo(ids))
    VISTOS_FIM.update(f["fixture"]["id"] for f in r if f["fixture"]["status"]["short"] in ACABOU)
    return r


def janela_canto():
    """Algum jogo nos minutos do canto limite? Ali placar e odds são relidos mais depressa: a linha fecha antes da placa (usuário, 29/12/2026)."""
    return any(39 <= (f["fixture"]["status"].get("elapsed") or 0) <= 43 if f["fixture"]["status"]["short"] == "1H" else
               84 <= (f["fixture"]["status"].get("elapsed") or 0) <= 88 for f in _COPIA.get(("ao vivo",), (0, []))[1] if f["fixture"]["status"]["short"] in ("1H", "2H"))


def _odds_vivo():
    r = _copia(("odds ao vivo",), VALE["canto"] if janela_canto() else VALE["odds"], lambda: api_futebol.pegar("odds/live", True))
    return {x["fixture"]["id"]: x for x in r}


def gols_guardados(i, vale, pedir=True):
    """As odds ao vivo de um jogo, aproveitando a resposta de até `vale` segundos (gol_odd.py: só anota, não precisa da leitura mais nova).
    pedir=False: só o que já foi lido, sem consulta nova."""
    r = _copia(("odds ao vivo",), vale, lambda: api_futebol.pegar("odds/live", True) if pedir else None)
    x = next((x for x in r if x["fixture"]["id"] == i), None)
    antes = ponte.CANTOS.get(i)         # odds_futebol troca os escanteios que o canto limite usa: a anotação devolve como estava
    try:
        return ponte.odds_futebol(x, _placar(i)) if x else {"betOffers": []}
    finally:
        ponte.CANTOS.pop(i, None)
        if antes is not None:
            ponte.CANTOS[i] = antes


def resultado_guardado(i, vale):
    """Vitória, empate e derrota ao vivo de um jogo na resposta já lida há até `vale` segundos. Nunca consulta."""
    c = _COPIA.get(("odds ao vivo",))
    r = c[1] if c and time.monotonic() - c[0] < vale else []
    x = next((x for x in r if x["fixture"]["id"] == i), None)
    return ponte.resultado_futebol(x, _placar(i)) if x else {}


def _placar(i):
    f = next((f for f in _COPIA.get(("ao vivo",), (0, []))[1] if f["fixture"]["id"] == i), None)
    return f and (f["goals"]["home"], f["goals"]["away"])


PRECO_EM = {}     # jogo -> hora em que a fonte leu as odds de antes do jogo (ela só relê a cada ~4 h): o CLV precisa saber


def _proximos(sk):
    t = _agora()
    out = []
    for d in _dias(0, 1):
        out += [ponte._evento(f["fixture"]["id"], f["teams"]["home"]["name"], f["teams"]["away"]["name"], f["fixture"]["date"].replace("+00:00", "Z"), sk, "NOT_STARTED")
                for f in agenda(d) if ponte.LIGAS[f["league"]["id"]] == sk and _inicio(f) > t and f["fixture"]["status"]["short"] in ("NS", "TBD")]
    return out


def _pre(sk):
    """{id do jogo: (Pinnacle, {casa: mercados})} dos jogos da liga hoje e amanhã."""
    out = {}
    for d in _dias(0, 1):
        f = next((f for f in agenda(d) if ponte.LIGAS[f["league"]["id"]] == sk and _inicio(f) > _agora()), None)
        if f:
            r = _copia(("pré", sk, d), VALE["pre"], lambda f=f, d=d: api_futebol.pegar("odds", league=f["league"]["id"], season=f["league"]["season"], date=d))
            cantos_pre.anotar(sk, r, times={j["fixture"]["id"]: [j["teams"]["home"]["name"], j["teams"]["away"]["name"]] for j in agenda(d)})
            out.update({x["fixture"]["id"]: ponte.pre_futebol(x) for x in r})
            PRECO_EM.update({x["fixture"]["id"]: x.get("update") for x in r})
    return out


def pinnacle(liga_id):
    """No lugar de coletor.pinnacle: {id do jogo: {casa, fora, inicio, h2h, totals, ...}}."""
    sk = SK_PIN.get(liga_id)
    if sk in nba_pre.LIGAS:
        return nba_pre.pinnacle(sk)
    if sk not in ponte.LIGAS.values():
        raise coletor.EmDescanso("sem fonte da Pinnacle para esta liga")
    pre = _pre(sk)
    return {e["id"]: {"casa": e["homeName"], "fora": e["awayName"], "inicio": e["start"], "em": PRECO_EM.get(e["id"]), **pre[e["id"]][0]} for e in _proximos(sk) if (pre.get(e["id"]) or (None,))[0]}


def coerente(l, ls, pin):
    """A linha asiática inteira (devolve no empate) combina com as linhas ,5 da MESMA casa? Visto na bet365 em 28/12/2026: Over 9 a 1,85 com o Over 9,5
    a 1,90, preço velho que pareceria valor. A devolução sai da Pinnacle. Sem vizinha para conferir, aceita."""
    if l % 1:
        return True
    acima = lambda d, k: coletor._shin({"o": d[k]["over"], "u": d[k]["under"]})["o"] if k in d else None
    a, b = acima(pin, l - .5), acima(pin, l + .5)
    if a is None or b is None:
        return True                                                  # sem a devolução a conta do valor já não sai (coletor._fator_ev)
    volta, aqui = a - b, acima(ls, l)
    perto = [(p, soma) for p, soma in ((acima(ls, l + .5), 0), (acima(ls, l - .5), -volta)) if p is not None]
    return all(abs((p + soma) / (1 - volta) - aqui) <= .03 for p, soma in perto)


def melhores(casas):
    """{casa: mercados} -> um só, com a maior odd de cada seleção e a casa que a paga (Odd.casa)."""
    out = {}

    def junta(alvo, d, casa):
        for k, v in d.items():
            if isinstance(v, dict):
                junta(alvo.setdefault(k, {}), v, casa)
            elif v > alvo.get(k, 0):
                alvo[k] = Odd(v)
                alvo[k].casa = casa
    for casa, m in casas.items():
        junta(out, m, casa)
    return out


def ofertas(evento):
    """No lugar de coletor.kambi_ofertas para jogo que ainda não começou."""
    if "path" not in evento:
        raise coletor.EmDescanso("odd de um jogo só não tem fonte no modelo novo")
    sk = SK_CAM["/".join(p["termKey"] for p in evento["path"])]
    if sk in nba_pre.LIGAS:
        return nba_pre.ofertas(evento, melhores)
    pin, casas = _pre(sk).get(evento["id"]) or (None, {})
    limpa = lambda ls, ref: {l: d for l, d in ls.items() if coerente(l, ls, ref)}
    ref = lambda c: (pin or {}).get(c) or {}
    m = melhores({n: {**x, **{c: limpa(x[c], ref(c)) for c in ("totals", "escanteios")},
                      "parciais": {k: limpa(v, ref("parciais").get(k) or {}) for k, v in x["parciais"].items()}} for n, x in casas.items()})
    casa, fora = evento["homeName"], evento["awayName"]
    out = {"h2h": {}, "totals": {}, "chutes_gol": {}, "finalizacoes": {}, "escanteios": {}, "spreads": {}, "parciais": {},
           "chutes_gol_time": {}, "finalizacoes_time": {}, "escanteios_time": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
    nome = {"home": casa, "draw": "Draw", "away": fora}
    lado = {"over": "Over", "under": "Under"}
    for c in ("h2h", "h2h_1t"):
        out[c] = {nome[k]: o for k, o in m.get(c, {}).items()}
    for c in ("totals", "escanteios"):
        out[c] = {l: {lado[k]: o for k, o in d.items()} for l, d in m.get(c, {}).items()}
    out["parciais"] = {k: {l: {lado[x]: o for x, o in d.items()} for l, d in v.items()} for k, v in m.get("parciais", {}).items()}
    for c in ("spreads", "spreads_1t", "btts"):
        out[c] = m.get(c, {})
    return out


# ---------------------------------------------------------------- NBA
def _nba():
    """Jogos do dia (data dos EUA) com placar e relógio."""
    dia = f"{_agora() - timedelta(hours=6):%Y-%m-%d}"
    return _copia(("NBA",), VALE["nba"], lambda: balldontlie.dia_ao_vivo(dia))


def nba_lida_ha():
    """Segundos desde a leitura do placar que está em uso."""
    c = _COPIA.get(("NBA",))
    return max(0.0, time.monotonic() - c[0]) if c else 0.0


def reler_nba():
    """Placar lido agora, para a última conferência antes de um alerta. Leitura de até 3 s atrás serve. Sem resposta: EmDescanso."""
    if nba_lida_ha() > 3:
        _COPIA.pop(("NBA",), None)
    return _nba()


_PRE_LIDA = [-1e9]
_VEZ = {}                         # jogo -> relógio da última leitura das odds


def vez_nba(jogos):
    """Quais jogos podem ler as odds nesta volta. jogos: [(id, está na janela boa?)]. No teste cabem 5 consultas por minuto: o placar usa até 3, sobram 2
    para as odds. Janela primeiro; depois, quem espera há mais tempo. No plano pago lê todos."""
    t = time.monotonic()
    prontos = {i for i, _ in jogos if ("odds NBA", i) in _COPIA and t - _COPIA["odds NBA", i][0] < VALE["nba_odds"]}
    livres = len(jogos) if balldontlie.POR_MINUTO >= 60 else max(0, balldontlie.POR_MINUTO - 3 - sum(t - x < 60 for x in _VEZ.values()))
    fila = [i for i, _ in sorted((x for x in jogos if x[0] not in prontos), key=lambda x: (not x[1], _VEZ.get(x[0], 0)))][:livres]
    _VEZ.update(dict.fromkeys(fila, t))
    return prontos | set(fila)


def pre_nba():
    """O handicap de antes do jogo (base da nossa conta do handicap ao vivo): uma leitura por jogo, nos 20 minutos antes de começar."""
    import linha_pre
    if NBA_CREDITOS[0]:               # a linha vem da PropLine: uma consulta serve a todos os jogos do horário, no máximo uma a cada 4 min
        falta = [(j, i) for j in _nba() if j.get("datetime") for i in [datetime.fromisoformat(j["datetime"].replace("Z", "+00:00"))]
                 if _agora() < i <= _agora() + timedelta(minutes=20) and linha_pre.pinnacle(j["id"]) is None]
        if falta and time.monotonic() - _PRE_LIDA[0] > 240 and propline.ativa():
            from analista import casar
            _PRE_LIDA[0] = time.monotonic()
            for p, _ in (propline.pre("basketball_nba") or {}).values():
                for j, i in falta:
                    if casar(j["home_team"]["full_name"], [p["casa"]], .6) and casar(j["visitor_team"]["full_name"], [p["fora"]], .6):
                        linha_pre.guardar(j["id"], i, p["spreads"])
        return
    t = _agora()
    for j in _nba():
        try:
            ini = datetime.fromisoformat(j["datetime"].replace("Z", "+00:00"))
        except (KeyError, ValueError, AttributeError):
            continue
        if t < ini <= t + timedelta(minutes=20) and linha_pre.pinnacle(j["id"]) is None and vez_nba([(j["id"], False)]):
            of = coletor.kambi_ofertas(ponte._evento(j["id"], j["home_team"]["full_name"], j["visitor_team"]["full_name"], j["datetime"], "basketball_nba", "NOT_STARTED"),
                                       f"{coletor.KAMBI}/betoffer/event/{j['id']}.json")
            linha_pre.guardar(j["id"], ini, of["spreads"])


def _nba_odds(i):
    return _copia(("odds NBA", i), VALE["nba_odds"], lambda: balldontlie.odds(i))


# ---------------------------------------------------------------- a porta
_LISTA = re.compile(r"/listView/(.+?)\.json")
_JOGO = re.compile(r"/betoffer/event/([\d,]+)\.json")


def responder(url):
    if m := _LISTA.search(url):
        cam = m[1]
        if "in-play" in cam:
            if cam.startswith("football/"):
                return ponte.lista_futebol(_vivos())
            if cam.startswith("basketball/nba"):
                return ponte.lista_nba(_nba())
            raise coletor.EmDescanso("lista ao vivo sem fonte no modelo novo")  # lista vazia seria lida como "não há jogo"
        sk = SK_CAM.get(cam)
        if sk in ponte.LIGAS.values():
            return {"events": [{"event": e, "betOffers": []} for e in _proximos(sk)]}
        if sk in nba_pre.LIGAS:
            return {"events": [{"event": e, "betOffers": []} for e in nba_pre.proximos(sk)]}
    elif m := _JOGO.search(url):
        out, vivas = [], None
        nba = {j["id"] for j in (_COPIA.get(("NBA",)) or (0, []))[1]}
        for i in map(int, m[1].split(",")):
            if i in nba:
                r = ponte.odds_nba(_nba_odds(i))
                idade = ponte.idade_odds(r, _agora())
                if idade is not None and idade > VELHA_NBA:
                    print(f"NBA: odds paradas há {idade:.0f} s, não usadas", flush=True)
                    continue
                out += r["betOffers"]
                continue
            vivas = _odds_vivo() if vivas is None else vivas
            out += ponte.odds_futebol(vivas[i], _placar(i))["betOffers"] if i in vivas else []
        return {"betOffers": out}
    raise coletor.EmDescanso("fonte desligada no modelo novo")
