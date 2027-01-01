"""Trava das 1.000 consultas por dia da PropLine (usuário, 29/12/2026). O dia dela vira às 21h de Brasília: a NBA da noite e a EuroLeague da tarde SEGUINTE
dividem a mesma cota. Regras, refeitas a cada volta com o que a PropLine diz que resta:
1. a parte da EuroLeague fica guardada (25 por jogo que ainda falta antes da virada + 20 do pré-jogo; 55 por horário para a NBA poder ir no máximo);
2. a NBA vai no ritmo MÁXIMO; só desce um degrau (DEGRAUS) quando a cota não dá para o resto da noite;
3. com pouca cota, espaça primeiro fora da reta final (até 4 min) e só depois a reta (dos 35 aos 44 min, até 60 s);
4. sobrando só a parte guardada, a NBA passa para os créditos grátis da The Odds API (nba_creditos.MARCAS) e, sem eles, para a odd mínima da nossa conta.
Nada aqui consulta a internet."""
import math
from datetime import datetime, timedelta, timezone

import propline

POR_JOGO_EL, MAX_EL, PRE = 25, 55, 20     # MAX_EL: dos 30 aos 37 min são ~17 min de relógio, uma consulta a cada ~18 s; jogos no mesmo horário dividem a mesma
FORA, FORA_MAX, RETA, RETA_MAX = 55, 240, 20, 60      # segundos entre consultas: ritmo normal
# MÁXIMO (usuário, 30/12/2026: "reduzir esse tempo", "calcular no momento quase que exato", "se são 1000 consultas não tem por que espaçar"): uma consulta por volta do monitor
# (~18 s) no jogo inteiro, contra ~66 s e ~33 s na reta de antes. Só se as 1.000 não dão para o resto da noite desce um degrau, sempre poupando a reta final.
# Cada degrau: (segundos fora da reta, na reta), e o que isso vira na prática com voltas de 18 s.
DEGRAUS = (((15, 15), (18, 18)), ((30, 15), (36, 18)), ((FORA, 15), (72, 18)))
RAPIDO = DEGRAUS[0][0]
_DITO = [None]
_DIA = [None]                      # dia (UTC) da última volta


def _agora():
    return datetime.now(timezone.utc)


def renovar():
    """Cota nova: esquece o saldo velho. Sem isto, um turno que zerava a PropLine antes das 21h seguia com "restam 1" até acabar e nunca mais perguntava (31/12/2026, Kings x Nets,
    o 2º tempo inteiro sem ela). Nos créditos da The Odds API é igual na virada do mês. Dois minutos de folga para o relógio deles."""
    d = (_agora() - timedelta(minutes=2)).date()
    antes, _DIA[0] = _DIA[0], d
    if antes is None or antes == d:
        return
    propline._EST.update(resta=None, ate=0.0)
    if (antes.year, antes.month) != (d.year, d.month):
        import el_vivo
        el_vivo._ODDS["resta"] = None
    print("cota nova da PropLine: saldo de ontem esquecido", flush=True)


def virada(agora):
    """Próximo 00:00 UTC (21h de Brasília)."""
    return agora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def guardado(jogos_el, feitos, agora):
    """Consultas que a NBA não pode usar. jogos_el = el_vivo._AGENDA["jogos"]; feitos = el_vivo._FEITAS."""
    n = len(_faltam_el(jogos_el, feitos, agora))
    return n * POR_JOGO_EL + PRE if n else 0


def _faltam_el(jogos_el, feitos, agora):
    return [j[2] for j in jogos_el if agora - timedelta(hours=2, minutes=30) <= j[2] < virada(agora) and (j[0], "fim") not in feitos]


def guardado_max(jogos_el, feitos, agora):
    """O que a EuroLeague gasta no ritmo máximo."""
    n = len(set(_faltam_el(jogos_el, feitos, agora)))
    return n * MAX_EL + PRE if n else 0


def ritmo_el(jogos_el, feitos):
    """Segundos entre consultas da EuroLeague na janela: o máximo, se a cota dá para os jogos que faltam até a virada; senão, o ritmo econômico."""
    r = propline._EST["resta"]
    return 15 if r is None or r - propline.RESERVA >= len(set(_faltam_el(jogos_el, feitos, _agora()))) * MAX_EL else 40


def relogio(dec):
    """Minuto de jogo da NBA -> minutos de relógio desde o começo (intervalo de 15 min)."""
    return dec * 58 / 24 if dec <= 24 else 73 + (dec - 24) * 67 / 24


def falta(comecos, agora, de, reta, ate, vira=None):
    """(minutos de relógio fora da reta final, minutos na reta) até a virada, com qualquer jogo rolando. comecos = [início estimado de cada jogo]."""
    fim = min(1440, int(((vira or virada(agora)) - agora).total_seconds() // 60))
    a, b, c, rolando, reta_ = relogio(de), relogio(reta), relogio(ate), set(), set()
    for i in comecos:
        idade = (agora - i).total_seconds() / 60
        ate_ = min(fim, math.floor(c - idade) + 1)
        rolando.update(range(max(0, math.ceil(a - idade)), ate_))
        reta_.update(range(max(0, math.ceil(b - idade)), ate_))
    return len(rolando - reta_), len(reta_)


def passos(resta, guarda, fora, na_reta, guarda_max=None):
    """(segundos fora da reta, segundos na reta), ou None = a NBA não usa mais a PropLine hoje. resta None = ainda não se sabe: ritmo normal."""
    if resta is None:
        return FORA, RETA
    livres = resta - propline.RESERVA - guarda
    if livres <= 0:
        return None
    for p, (a, b) in DEGRAUS:
        if resta - propline.RESERVA - max(guarda, guarda_max or 0) >= fora * 60 / a + na_reta * 60 / b:
            return p
    sobra = livres - na_reta * 60 / RETA
    pf = FORA if not fora or sobra >= fora * 60 / FORA else min(FORA_MAX, fora * 60 / max(sobra, 1))
    sobra = livres - fora * 60 / pf
    pr = RETA if sobra >= na_reta * 60 / RETA else min(RETA_MAX, na_reta * 60 / max(sobra, 1))
    return round(pf), round(pr)


def freio(resta, fora, na_reta, base):
    """NÃO PODE FALTAR (usuário, 30/12/2026: "um aperto não tem problema, não pode faltar"). (segundos fora da reta, na reta): o menor intervalo permitido agora, para as fontes de
    cota pequena (bet365 e PinnOdds). base = intervalo garantido até o fim do último jogo de hoje. Sobrando mais que isso: (0, 0), sem freio. Faltando: espaça por igual o que resta."""
    precisa = fora * 60 / base[0] + na_reta * 60 / base[1]
    if resta > precisa + 1:
        return 0, 0
    aperto = max(1, precisa / max(resta, .5))
    return base[0] * aperto, base[1] * aperto


def resta_hoje(faixa, vira=None):
    """falta() com os jogos da NBA de hoje, pelo placar que o monitor já leu (nenhuma consulta)."""
    import fontes
    import nba_creditos
    agora = _agora()
    jogos = (fontes._COPIA.get(("NBA",)) or (0, []))[1]
    return falta(comecos_nba(jogos, {v[0]["id"]: v[1] for v in nba_creditos.VIVOS}, agora), agora, *faixa, vira)


def minutos_el():
    """Minutos de relógio da janela da EuroLeague (30 a 37 min) que ainda faltam hoje: ~17 por horário."""
    import el_vivo
    return 17 * len(set(_faltam_el(el_vivo._AGENDA["jogos"], el_vivo._FEITAS, _agora())))


def nba(jogos, vivos, faixa):
    """_nba, sem nunca derrubar o monitor: com erro na conta, ritmo normal."""
    try:
        return _nba(jogos, vivos, faixa)
    except Exception as ex:
        print(f"cota da PropLine: {type(ex).__name__}, ritmo normal", flush=True)
        return FORA, RETA


def comecos_nba(jogos, vivos, agora):
    """Início estimado de cada jogo que ainda rola ou vai começar."""
    comecos = []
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
    return comecos


def _nba(jogos, vivos, faixa):
    """passos() desta volta. jogos = lista crua do dia; vivos = {id: minuto de jogo}; faixa = (de, reta, até) em minutos de jogo."""
    import el_vivo
    agora = _agora()
    comecos = comecos_nba(jogos, vivos, agora)
    guarda = guardado(el_vivo._AGENDA["jogos"], el_vivo._FEITAS, agora)
    p = passos(propline._EST["resta"], guarda, *falta(comecos, agora, *faixa), guardado_max(el_vivo._AGENDA["jogos"], el_vivo._FEITAS, agora))
    estado = f"degrau {p}" if p in [x[0] for x in DEGRAUS] else "normal" if p == (FORA, RETA) else "créditos" if p is None else "devagar"
    if vivos and estado != _DITO[0]:
        _DITO[0] = estado
        print(f"cota da PropLine: restam {propline._EST['resta']}, guardadas {guarda} para a EuroLeague; NBA "
              + ("nos créditos da The Odds API" if p is None else f"a cada {p[0]} s, reta final {p[1]} s"), flush=True)
    return p
