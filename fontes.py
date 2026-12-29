"""Modelo de 30/12/2026: com "fontes_diretas": false, nenhuma consulta sai para a Unibet nem para a Pinnacle. A porta é uma só (coletor._json,
coletor.pinnacle e coletor.kambi_ofertas) e aqui ela é atendida com o API-Football e a balldontlie, já no formato de sempre (ponte.py).

Endereço que nenhuma fonte nova cobre (tênis, listas de outros esportes, Pinnacle ao vivo) é recusado aqui dentro: não sai para a internet.
Fonte fora do ar = "em descanso", como já era com a Unibet: o radar espera, e nunca volta às fontes antigas."""
import re
import time
from datetime import datetime, timedelta, timezone

import api_futebol
import balldontlie
import coletor
import ponte

LIGADO = [False]
VALE = {"agenda": 3 * 3600, "pre": 20 * 60, "vivo": 25, "odds": 25, "nba": 20, "nba_odds": 30}   # segundos de cada cópia (uma volta do monitor)
_COPIA = {}                       # chave -> (relógio, dado)
SK_PIN = {l[1]: l[3] for l in coletor.LIGAS + coletor.LIGAS_BASQ}
SK_CAM = {l[2]: l[3] for l in coletor.LIGAS + coletor.LIGAS_BASQ}
VISTOS_FIM = set()                # jogos que já acabaram: não entram mais no pedido ao vivo
ACABOU = ("FT", "AET", "PEN", "PST", "CANC", "ABD", "AWD", "WO")


class Odd(float):
    """Odd que sabe de qual casa veio."""
    casa = None


def ligar(cfg):
    LIGADO[0] = cfg.get("fontes_diretas", True) is False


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
    return _copia(("agenda", dia), VALE["agenda"], lambda: (lambda r: None if r is None else [f for f in r if f["league"]["id"] in ponte.LIGAS])(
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
    r = _copia(("ao vivo",), VALE["vivo"], lambda: api_futebol.ao_vivo(ids))
    VISTOS_FIM.update(f["fixture"]["id"] for f in r if f["fixture"]["status"]["short"] in ACABOU)
    return r


def _odds_vivo():
    r = _copia(("odds ao vivo",), VALE["odds"], lambda: api_futebol.pegar("odds/live", True))
    return {x["fixture"]["id"]: x for x in r}


def _placar(i):
    f = next((f for f in _COPIA.get(("ao vivo",), (0, []))[1] if f["fixture"]["id"] == i), None)
    return f and (f["goals"]["home"], f["goals"]["away"])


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
            out.update({x["fixture"]["id"]: ponte.pre_futebol(x) for x in r})
    return out


def pinnacle(liga_id):
    """No lugar de coletor.pinnacle: {id do jogo: {casa, fora, inicio, h2h, totals, ...}}."""
    sk = SK_PIN.get(liga_id)
    if sk not in ponte.LIGAS.values():
        raise coletor.EmDescanso("sem fonte da Pinnacle para esta liga")
    pre = _pre(sk)
    return {e["id"]: {"casa": e["homeName"], "fora": e["awayName"], "inicio": e["start"], **pre[e["id"]][0]} for e in _proximos(sk) if (pre.get(e["id"]) or (None,))[0]}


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
    """No lugar de coletor.kambi_ofertas para jogo de futebol que ainda não começou."""
    sk = SK_CAM["/".join(p["termKey"] for p in evento["path"])]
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
    elif m := _JOGO.search(url):
        out, vivas = [], None
        nba = {j["id"] for j in (_COPIA.get(("NBA",)) or (0, []))[1]}
        for i in map(int, m[1].split(",")):
            if i in nba:
                out += ponte.odds_nba(_nba_odds(i))["betOffers"]
                continue
            vivas = _odds_vivo() if vivas is None else vivas
            out += ponte.odds_futebol(vivas[i], _placar(i))["betOffers"] if i in vivas else []
        return {"betOffers": out}
    raise coletor.EmDescanso("fonte desligada no modelo novo")
