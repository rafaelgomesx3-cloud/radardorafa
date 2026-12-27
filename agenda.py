"""Agenda do monitor ao vivo (pedido do usuário, 25/12/2026: menos consultas à Unibet sem perder aposta).

Só decide de quanto em quanto tempo a LISTA de jogos ao vivo é lida quando não há jogo acompanhado em andamento:
jogo perto de começar = ritmo normal; nenhum jogo perto = a cada 30 min; agenda incompleta ou jogo que já devia ter
começado = a cada 5 min. Com jogo rolando (ou visto há menos de 20 min) nada muda. Na dúvida, consulta mais."""
import time
from datetime import datetime, timedelta, timezone

import coletor

_LIDA = {}     # esporte -> relógio monotônico da última leitura da lista que deu certo
_VIVO = {}     # esporte -> relógio da última vez com jogo acompanhado em andamento
_INICIOS = {}  # esporte -> inícios já vistos (um jogo que sai da lista ao começar continua contando por 6 h)
_RITMO = {}    # esporte -> último ritmo avisado no log
_TENIS = []    # inícios dos jogos de tênis acompanhados, da última leitura da lista
NOVA = 20 * 60


def _hora(i):
    return i if isinstance(i, datetime) else datetime.fromisoformat(i.replace("Z", "+00:00"))


def das_ligas(ligas):
    """(inícios, completa?) pelas listas de coletor.jogo_perto, guardadas por 3 h em coletor._COM_JOGO."""
    agora, inicios, completa = time.monotonic(), [], True
    for liga in ligas:
        c = coletor._COM_JOGO.get(liga[2])
        if not c or agora - c[0] > coletor.VAZIA_SEG + 1800 or liga[2] in coletor._LISTA_FALHOU:
            completa = False
        inicios += c[1] if c else []
    return inicios, completa


def intervalo(cfg, esporte, inicios, completa, agora=None):
    """Segundos entre leituras da lista sem jogo em andamento. 0 = ritmo normal do monitor."""
    agora = agora or datetime.now(timezone.utc)
    vistos = _INICIOS.setdefault(esporte, set())
    vistos.update(_hora(i) for i in inicios)
    vistos -= {i for i in vistos if i < agora - timedelta(hours=6)}
    antes = timedelta(minutes=cfg.get("agenda_antes_min", 10))
    # tênis não tem hora certa: começa quando a partida anterior acaba. Atrasado, segue no ritmo normal até começar
    normal, talvez = (timedelta(hours=6), timedelta(hours=6)) if esporte == "tênis" else (timedelta(minutes=45), timedelta(hours=3))
    if any(i - antes <= agora <= i + normal for i in vistos):
        return 0
    if not completa or any(i <= agora <= i + talvez for i in vistos) or (esporte == "tênis" and any(agora < i <= agora + timedelta(hours=24) for i in vistos)):
        return cfg.get("agenda_duvida_seg", 300)
    if esporte == "tênis":  # volta sozinho 1 dia antes do 1º jogo dos torneios cobertos; até lá só esta olhada na lista (27/12/2026)
        return cfg.get("tenis_vigia_seg", 10800)
    # nunca dorme além do momento de voltar ao ritmo normal: o monitor acorda a cada minuto e refaz esta conta
    return cfg.get("agenda_longe_seg", 1800)


def pular(cfg, esporte, inicios, completa):
    """Dá para deixar de ler a lista de jogos ao vivo nesta volta?"""
    if not cfg.get("agenda", True):
        return False
    t = time.monotonic()
    if esporte not in _LIDA or t - _VIVO.get(esporte, -1e9) < NOVA:
        return False
    try:
        cada = intervalo(cfg, esporte, inicios, completa)
    except Exception as e:  # horário em formato inesperado: segue como sempre foi
        print(f"agenda ({esporte}): {type(e).__name__} {e}", flush=True)
        return False
    if _RITMO.get(esporte) != cada:
        _RITMO[esporte] = cada
        print(f"{datetime.now(timezone.utc):%H:%M} agenda ({esporte}): " + (f"lista da Unibet a cada {cada // 60} min" if cada else "jogo perto, ritmo normal"), flush=True)
    return t - _LIDA[esporte] < cada - 5


def anotar(esporte, vivo):
    """A lista foi lida com sucesso; vivo = tinha jogo acompanhado em andamento."""
    _LIDA[esporte] = time.monotonic()
    if vivo:
        _VIVO[esporte] = _LIDA[esporte]


def pular_futebol(cfg):
    return pular(cfg, "futebol", *das_ligas(coletor.LIGAS))


def pular_basquete(cfg, caminho):
    return pular(cfg, caminho, *das_ligas([x for x in coletor.LIGAS_BASQ if x[2] == caminho]))


def pular_tenis(cfg):
    return pular(cfg, "tênis", _TENIS, True)


def anotar_tenis(eventos):
    """eventos: [(estado, início)] dos jogos de torneios acompanhados, todos na mesma lista da Unibet."""
    _TENIS[:] = [i for estado, i in eventos if estado == "NOT_STARTED"]
    _INICIOS.pop("tênis", None)  # a lista é completa a cada leitura: jogo cancelado ou adiado não fica para trás
    anotar("tênis", any(estado == "STARTED" for estado, _ in eventos))
