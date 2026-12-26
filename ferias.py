"""Campeonatos de férias ou terminados (pedido do usuário, 26/12/2026): a lista da Unibet só volta a ser pedida 1 dia antes do primeiro jogo.

Entra em férias a liga de futebol sem jogo aberto na Unibet (lista vazia ou 404), ou com o próximo a 7 dias ou mais. A data de volta vem do
calendário da ESPN e, se a Unibet já mostra um jogo, vale o que vier antes. A data é conferida na ESPN uma vez por dia, porque pode mudar.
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


def _data(kpath, inicios, agora):
    """Volta da liga: o jogo mais cedo entre a Unibet e a ESPN. Só com a ESPN confirmando."""
    try:
        espn = proximo_jogo(kpath, agora)
    except Exception as e:
        print(f"férias das ligas ({kpath}): {type(e).__name__}", flush=True)
        return None
    return espn and min([espn] + inicios)


def dormindo(kpath, agora=None):
    """Início do primeiro jogo, se a liga está de férias e ainda falta mais de 1 dia; senão, None."""
    x = _ler().get(kpath) if ATIVO[0] else None
    if not x:
        return None
    agora = agora or datetime.now(timezone.utc)
    try:
        volta = _hora(x["volta"])
        if agora >= volta - ANTES:
            return None
        if GRAVA[0] and x["vista"] != f"{agora:%Y-%m-%d}":
            nova = _data(kpath, [_hora(x["unibet"])] if x.get("unibet") else [], agora)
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
    if (not futuros or min(futuros) >= agora + LONGE) and _SEM.get(kpath) != hoje:
        volta = _data(kpath, futuros, agora)
        if not volta:
            _SEM[kpath] = hoje
    if volta and volta - ANTES > agora:
        d[kpath] = {"volta": volta.isoformat(), "unibet": min(futuros).isoformat() if futuros else None, "vista": hoje}
        print(f"férias das ligas: {kpath} dorme até {volta - ANTES:%d/%m/%Y}", flush=True)
        _salvar()
    elif d.pop(kpath, None):
        _salvar()
