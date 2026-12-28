"""Campeonatos de férias ou terminados (pedido do usuário, 26/12/2026): a lista da Unibet só volta a ser pedida 1 dia antes do primeiro jogo.

Entra em férias a liga de futebol sem jogo aberto na Unibet (lista vazia ou 404), ou com o próximo a 7 dias ou mais. A data de volta vem do
calendário da ESPN e, se a Unibet já mostra um jogo, vale o que vier antes. A data pode mudar: uma vez por dia, UMA lista da Unibet com os jogos
das próximas 47 h mostra se alguma liga voltou antes (28/12/2026, pedido do usuário; antes eram ~50 calendários da ESPN por dia). Se essa lista
falhar ou vier cortada, confere na ESPN, como antes.
Sem data na ESPN (ou se ela falhar), nada muda: a lista segue a cada 3 h. Desligar: "ferias_ligas": false."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

ARQ = Path(__file__).parent / "dados" / "ferias_ligas.json"  # caminho na Kambi -> {"volta": primeiro jogo, "unibet": o que ela mostrava, "vista": dia da conferência}
LONGE = timedelta(days=7)
ANTES = timedelta(days=1)
ATIVO = [True]
GRAVA = [False]  # só o monitor ao vivo consulta a ESPN e grava; o bot do pré-jogo apenas lê
_D = {}
_SEM = {}  # caminho -> dia em que a ESPN não tinha data (não pergunta de novo no mesmo dia)
SEM_DATA = timedelta(days=3)  # a ESPN respondeu e não tem data: só pergunta de novo depois disso (a lista da Unibet segue a cada 3 h)
JANELA = timedelta(hours=47)  # a Unibet recusa mais de 48 h
CORTE = 1900  # a Unibet corta a resposta em 2.000 ofertas sem avisar
_PERTO = {}  # dia -> ligas com jogo na janela, ou None se a lista não serviu


def _hora(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _ler():
    if "d" not in _D:
        try:
            _D["d"] = json.loads(ARQ.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _D["d"] = {}
    return _D["d"]


def _salvar():
    try:
        ARQ.write_text(json.dumps(_ler(), ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    except OSError as e:
        print(f"férias das ligas: {e}", flush=True)


def proximo_jogo(kpath, agora):
    """Início do próximo jogo pelo calendário da ESPN (este mês e os três seguintes), ou None."""
    import analista
    import coletor
    slug = next((analista.ESPN.get(x[3]) for x in coletor.LIGAS if x[2] == kpath), None)
    if not slug:
        return None
    for i in range(4):
        m = agora.year * 12 + agora.month - 1 + i
        d = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{slug}/scoreboard?dates={m // 12}{m % 12 + 1:02d}", timeout=15))
        datas = [_hora(e["date"]) for e in d.get("events", []) if ((e.get("status") or {}).get("type") or {}).get("state", "pre") == "pre"]
        datas = [x for x in datas if x > agora]
        if datas:
            return min(datas)
    return None


def com_jogo_perto(agora):
    """Caminhos na Kambi de todo o futebol com jogo nas próximas 47 h (1 consulta por dia), ou None se não dá para confiar."""
    import coletor
    hoje = f"{agora:%Y-%m-%d}"
    if hoje not in _PERTO:
        _PERTO.clear()
        q = "&".join(f"{k}={t:%Y%m%dT%H%M%S}%2B0000" for k, t in (("from", agora), ("to", agora + JANELA)))
        try:
            evs = coletor._json(f"{coletor.KAMBI}/listView/football/all/all/all/starting-within.json?lang=en_GB&market=GB&useCombined=true&{q}")["events"]
            boa = evs and sum(len(e.get("betOffers") or []) for e in evs) < CORTE
            _PERTO[hoje] = {"/".join(p["termKey"] for p in e["event"]["path"]) for e in evs} if boa else None
        except Exception as e:
            print(f"férias das ligas, lista única: {type(e).__name__}", flush=True)
            _PERTO[hoje] = None
    return _PERTO[hoje]


def _data(kpath, inicios, agora):
    """Volta da liga: o jogo mais cedo entre a Unibet e a ESPN. Só com a ESPN confirmando."""
    try:
        espn = proximo_jogo(kpath, agora)
    except Exception as e:
        print(f"férias das ligas ({kpath}): {type(e).__name__}", flush=True)
        return None
    if not espn and GRAVA[0]:
        _ler()[kpath] = {"sem_data": f"{agora:%Y-%m-%d}"}
        _salvar()
    return espn and min([espn] + inicios)


def dormindo(kpath, agora=None):
    """Início do primeiro jogo, se a liga está de férias e ainda falta mais de 1 dia; senão, None."""
    x = _ler().get(kpath) if ATIVO[0] else None
    if not x or "volta" not in x:
        return None
    agora = agora or datetime.now(timezone.utc)
    try:
        volta = _hora(x["volta"])
        if agora >= volta - ANTES:
            return None
        if GRAVA[0] and x["vista"] != f"{agora:%Y-%m-%d}":
            perto = com_jogo_perto(agora)
            if perto is not None and any(f"{p}/".startswith(f"{kpath}/") for p in perto):
                return None  # já tem jogo: lê a Unibet normalmente
            nova = volta if perto is not None else _data(kpath, [_hora(x["unibet"])] if x.get("unibet") else [], agora)
            if not nova:
                return None  # sem confirmação hoje: lê a Unibet normalmente
            if abs(nova - volta) > timedelta(minutes=1):
                print(f"férias das ligas: {kpath} mudou a volta para {nova:%d/%m/%Y}", flush=True)
            volta = nova
            x.update(volta=volta.isoformat(), vista=f"{agora:%Y-%m-%d}")
            _salvar()
        elif agora - datetime.fromisoformat(x["vista"]).replace(tzinfo=timezone.utc) > timedelta(days=3):
            return None  # o monitor não confere há dias: não confia na data
    except (KeyError, TypeError, ValueError):
        return None
    return volta if agora < volta - ANTES else None


def anotar(kpath, inicios, agora=None):
    """Depois de uma leitura boa (ou 404) da Unibet: a liga entra em férias, ou sai delas."""
    if not GRAVA[0]:
        return
    agora = agora or datetime.now(timezone.utc)
    d, futuros = _ler(), [i for i in map(_hora, inicios) if i > agora - timedelta(hours=3)]
    hoje = f"{agora:%Y-%m-%d}"
    volta = None
    longe = not futuros or min(futuros) >= agora + LONGE
    sem = (d.get(kpath) or {}).get("sem_data")
    if longe and sem and agora - datetime.fromisoformat(sem).replace(tzinfo=timezone.utc) < SEM_DATA:
        return
    if longe and _SEM.get(kpath) != hoje:
        volta = _data(kpath, futuros, agora)
        if not volta:
            _SEM[kpath] = hoje
    if volta and volta - ANTES > agora:
        d[kpath] = {"volta": volta.isoformat(), "unibet": min(futuros).isoformat() if futuros else None, "vista": hoje}
        print(f"férias das ligas: {kpath} dorme até {volta - ANTES:%d/%m/%Y}", flush=True)
        _salvar()
    elif "sem_data" not in d.get(kpath, {"sem_data": 0}) or (not longe and kpath in d):
        d.pop(kpath)
        _salvar()
