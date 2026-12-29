"""Trava das 1.000 consultas por dia da PropLine (usuário, 29/12/2026). O dia dela vira às 21h de Brasília: a NBA da noite e a EuroLeague da tarde SEGUINTE
dividem a mesma cota. Regras, refeitas a cada volta com o que a PropLine diz que resta:
1. a parte da EuroLeague fica guardada (25 por jogo que ainda falta antes da virada + 20 do pré-jogo);
2. com folga, o ritmo da NBA não muda;
3. com pouca cota, espaça primeiro fora da reta final (até 4 min) e só depois a reta (dos 35 aos 44 min, até 60 s);
4. sobrando só a parte guardada, a NBA passa para os créditos grátis da The Odds API (nba_creditos.MARCAS) e, sem eles, para a odd mínima da nossa conta.
Nada aqui consulta a internet."""
import math
from datetime import datetime, timedelta, timezone

import propline

POR_JOGO_EL, PRE = 25, 20
FORA, FORA_MAX, RETA, RETA_MAX = 55, 240, 20, 60      # segundos entre consultas
_DITO = [None]


def _agora():
    return datetime.now(timezone.utc)


def virada(agora):
    """Próximo 00:00 UTC (21h de Brasília)."""
    return agora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def guardado(jogos_el, feitos, agora):
    """Consultas que a NBA não pode usar. jogos_el = el_vivo._AGENDA["jogos"]; feitos = el_vivo._FEITAS."""
    n = sum(1 for j in jogos_el if agora - timedelta(hours=2, minutes=30) <= j[2] < virada(agora) and (j[0], "fim") not in feitos)
    return n * POR_JOGO_EL + PRE if n else 0


def relogio(dec):
    """Minuto de jogo da NBA -> minutos de relógio desde o começo (intervalo de 15 min)."""
    return dec * 58 / 24 if dec <= 24 else 73 + (dec - 24) * 67 / 24


def falta(comecos, agora, de, reta, ate):
    """(minutos de relógio fora da reta final, minutos na reta) até a virada, com qualquer jogo rolando. comecos = [início estimado de cada jogo]."""
    fim = min(1440, int((virada(agora) - agora).total_seconds() // 60))
    a, b, c, rolando, reta_ = relogio(de), relogio(reta), relogio(ate), set(), set()
    for i in comecos:
        idade = (agora - i).total_seconds() / 60
        ate_ = min(fim, math.floor(c - idade) + 1)
        rolando.update(range(max(0, math.ceil(a - idade)), ate_))
        reta_.update(range(max(0, math.ceil(b - idade)), ate_))
    return len(rolando - reta_), len(reta_)


def passos(resta, guarda, fora, na_reta):
    """(segundos fora da reta, segundos na reta), ou None = a NBA não usa mais a PropLine hoje. resta None = ainda não se sabe: ritmo normal."""
    if resta is None:
        return FORA, RETA
    livres = resta - propline.RESERVA - guarda
    if livres <= 0:
        return None
    sobra = livres - na_reta * 60 / RETA
    pf = FORA if not fora or sobra >= fora * 60 / FORA else min(FORA_MAX, fora * 60 / max(sobra, 1))
    sobra = livres - fora * 60 / pf
    pr = RETA if sobra >= na_reta * 60 / RETA else min(RETA_MAX, na_reta * 60 / max(sobra, 1))
    return round(pf), round(pr)


def nba(jogos, vivos, faixa):
    """_nba, sem nunca derrubar o monitor: com erro na conta, ritmo normal."""
    try:
        return _nba(jogos, vivos, faixa)
    except Exception as ex:
        print(f"cota da PropLine: {type(ex).__name__}, ritmo normal", flush=True)
        return FORA, RETA


def _nba(jogos, vivos, faixa):
    """passos() desta volta. jogos = lista crua do dia; vivos = {id: minuto de jogo}; faixa = (de, reta, até) em minutos de jogo."""
    import el_vivo
    agora, comecos = _agora(), []
    for j in jogos or []:
        if j.get("id") in vivos:
            comecos.append(agora - timedelta(minutes=relogio(vivos[j["id"]])))
            continue
        try:
            ini = datetime.fromisoformat(j["datetime"].replace("Z", "+00:00"))
        except (KeyError, ValueError, AttributeError):
            continue
        if j.get("status_state") == "in":            # rolando, mas parado no intervalo: vale o horário marcado
            comecos.append(ini)
        elif ini > agora - timedelta(minutes=20):    # ainda não começou (ou está atrasado)
            comecos.append(max(ini, agora))
    guarda = guardado(el_vivo._AGENDA["jogos"], el_vivo._FEITAS, agora)
    p = passos(propline._EST["resta"], guarda, *falta(comecos, agora, *faixa))
    estado = "normal" if p == (FORA, RETA) else "créditos" if p is None else "devagar"
    if vivos and estado != _DITO[0]:
        _DITO[0] = estado
        print(f"cota da PropLine: restam {propline._EST['resta']}, guardadas {guarda} para a EuroLeague; NBA "
              + ("nos créditos da The Odds API" if p is None else f"a cada {p[0]} s, reta final {p[1]} s"), flush=True)
    return p
