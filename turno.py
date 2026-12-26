"""Troca de turno do monitor ao vivo na melhor hora (pedido do usuário, 26/12/2026). O GitHub encerra toda rodada com 6 h e a troca deixa
uns 2 minutos sem monitor; então ele mesmo escolhe quando passar o lugar:
1) a partir de turno_livre_min, sem jogo de futebol ou basquete acompanhado em andamento nem começando em 5 minutos;
2) a partir de turno_intervalo_min, com todos os jogos em andamento no intervalo (ou no comecinho, ou no fim do basquete, sem apostas);
3) senão, no limite de sempre. Só sai antes da hora com o próximo turno garantido na fila. O tênis não segura a troca.
Desligar: "turno_automatico": false."""
import os
import time
from datetime import datetime, timedelta, timezone

import agenda
import coletor
import pausa
import relogio

JOGOS = {}      # evento -> parado sem aposta possível? (só desta volta)
_PARADO = {}    # evento -> relógio de quando o intervalo foi visto pela 1ª vez
_ESTADO = {"falha": False, "livre": None, "pedido": -1e9}
ESPERA = 120    # a situação precisa durar 2 min: a lista da Unibet pisca
FOLGA = 8 * 60  # intervalo tem 15 min; depois de 8 não dá mais tempo de trocar com calma


def comecar():
    JOGOS.clear()
    _ESTADO["falha"] = False


def falhou():
    _ESTADO["falha"] = True


def _intervalo(evento, sim):
    if not sim:
        _PARADO.pop(evento, None)
        return False
    return ESPERA <= time.monotonic() - _PARADO.setdefault(evento, time.monotonic()) <= FOLGA


def futebol(evento, minuto, corre):
    JOGOS[evento] = _intervalo(evento, minuto == 45 and corre is False) or minuto <= 4


def basquete(evento, jogados, corre, tot):
    JOGOS[evento] = _intervalo(evento, abs(jogados - tot / 2) < 0.02 and corre is False) or jogados <= 3 or tot - jogados < 2


def _comeca_logo(agora):
    inicios = agenda.das_ligas(coletor.LIGAS + coletor.LIGAS_BASQ)[0]
    return any(agora - timedelta(minutes=2) <= agenda._hora(i) <= agora + timedelta(minutes=5) for i in inicios)


def momento(cfg, decorrido):
    """Motivo para trocar agora, ou None. decorrido = minutos de turno."""
    if _ESTADO["falha"] or coletor.RITMO["falha"]:
        _ESTADO["livre"] = None
        return None
    if JOGOS or _comeca_logo(datetime.now(timezone.utc)):
        _ESTADO["livre"] = None
        return "intervalo dos jogos" if JOGOS and all(JOGOS.values()) and decorrido >= cfg.get("turno_intervalo_min", 240) else None
    if _ESTADO["livre"] is None:
        _ESTADO["livre"] = time.monotonic()
    livre = time.monotonic() - _ESTADO["livre"] >= ESPERA
    return "sem jogo em andamento" if livre and decorrido >= cfg.get("turno_livre_min", 150) else None


def sucessor(sh=None):
    """Garante o próximo turno na fila: usa o que já espera (cron) ou pede um. A fila só anda quando este turno acaba."""
    sh = sh or relogio._sh
    try:
        lista = relogio.rodadas("aovivo.yml", sh)
        if lista is None:
            return False
        if any(x["status"] in relogio.NA_FILA for x in lista):
            return True
        r = sh("gh", "workflow", "run", "aovivo.yml")
        if r.returncode:
            print("turno: próximo não foi pedido:", r.stderr.strip()[:200], flush=True)
        return r.returncode == 0
    except Exception as e:
        print(f"turno: {type(e).__name__} {e}", flush=True)
        return False


def _ligado(cfg, sh):
    ate = pausa.ate_inicio()
    return cfg.get("turno_automatico", True) and (sh or os.environ.get("GITHUB_ACTIONS")) and not (ate is not None and ate < 3600)


def trocar(cfg, decorrido, sh=None):
    """Chamado no fim de cada volta. True = encerra o turno agora."""
    try:
        if not _ligado(cfg, sh) or time.monotonic() - _ESTADO["pedido"] < 600:
            return False
        motivo = momento(cfg, decorrido)
        if not motivo:
            return False
        _ESTADO["pedido"] = time.monotonic()  # se o pedido falhar, tenta de novo só em 10 min
        if not sucessor(sh):
            return False
        print(f"{datetime.now(timezone.utc):%H:%M} turno: passando para o próximo ({motivo}, {decorrido:.0f} min de turno)", flush=True)
        return True
    except Exception as e:
        print(f"turno: {type(e).__name__} {e}", flush=True)
        return False


def no_limite(cfg, sh=None):
    """O turno acabou no limite: o próximo já deve estar na fila; se o cron atrasou, pede."""
    if _ligado(cfg, sh):
        print("turno: limite de tempo;", "próximo na fila" if sucessor(sh) else "próximo fica para o cron", flush=True)
