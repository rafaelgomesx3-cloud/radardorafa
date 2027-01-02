"""PINNACLE COMO REFERÊNCIA do preço justo no basquete ao vivo, EM SILÊNCIO (usuário, 30/12/2026: "pinacle como referencia"). pinnodds.com, plano grátis: 100 consultas por dia,
20 por minuto, sem cartão; o dia deles vira à meia-noite UTC (21h de Brasília). Uma consulta traz todos os jogos de basquete ao vivo. Serviço independente: não diz quem o opera e lê
a mesma fonte do site da Pinnacle, então pode sair do ar ou nunca confirmar a velocidade prometida. Por isso NENHUM ALERTA MUDA: só anota, no repositório privado (fluxo.py, tipo "pinn").

Onde gasta: (1) em cada alerta da NBA e da EuroLeague, logo depois do envio e de novo 1 a 3 min depois (o mesmo bilhete ainda vale?); (2) a sobra, a cada 4 min com jogo na janela,
para medir na calibragem quem erra menos: a Pinnacle daqui, a da PropLine (~28 s), a bet365 ou a nossa conta. Sem a chave PINNODDS_KEY não faz nada.
JUNTO COM A BET365 (usuário, 30/12/2026: "sincronização do moviodds e a pinnodds"; config "pinn_junto"): a consulta sai no mesmo instante da consulta à bet365, em paralelo, para as
duas odds serem do mesmo momento do jogo. Não deixa nenhuma mais nova e não gasta a mais. Ninguém espera por ela: o alerta sai igual, e a resposta é anotada no fim da volta.
NO ALERTA (usuário, 30/12/2026: "a pinnodds já põe pra trabalhar"; config "pinn_alerta"): diz na mensagem se a Pinnacle confirma o valor. Só opina: não barra nem cria alerta, e
o alerta espera por ela no máximo ESPERA segundos depois da resposta da bet365. DESLIGADO em 31/12/2026 ("não precisa de aviso de Pinnacle, preciso da precisão").
DEMONSTRAÇÃO de 3 dias, sem o limite de 100, liberada à mão por eles (usuário: "são 3 dias de full demo", "depois limita-se a requisições"): config "pinn_demo_ate" com a hora em que ela
acaba (UTC). Até lá lê a cada volta do monitor; depois volta sozinho às 100 por dia. Desligar: "pinn_sombra": false.
PINNAPI (pinnapi.com, chave grátis criada por ele em 31/12/2026): mesmo formato, 150 consultas por dia. Com a chave PINNAPI_KEY ele ENTRA NO LUGAR do pinnodds.com; as cotas não se somam.
RODADA CHEIA ("consulta inteligente, que mesmo com rodada cheia cubra toda rodada"): a rotina gasta mais na reta final e espaça o resto; faltando cota, espaça tudo por igual até o último jogo.
ONDE FALTA ODD ("atuar nos mercados carentes de odd"): a rotina só sai (1) na reta final, onde ela é a única com a linha de PONTOS DE UM TIME (gravada como "time_casa" e "time_fora");
(2) antes dela, só sem a PropLine, quando o handicap fica sem odd nenhuma; (3) na janela da EuroLeague. A linha dela entra na conta de pontos de um time (time_agora)."""
import json
import os
import threading
import time
import urllib.request
from datetime import datetime
from statistics import NormalDist

import coletor
import fluxo
import linhas_nba
import movi
import nba_creditos

NOME, ROTA, PRAZO = "PinnOdds", "/kit/v1/markets?sport_id=3&event_type=live", 4
SITES = (("PINNAPI_KEY", "https://pinnapi.com", 145), ("PINNODDS_KEY", "https://pinnodds.com", 95))      # vale o primeiro com chave; consultas por dia
ALERTAS = 45                         # consultas do dia guardadas para os alertas
DEPOIS, GERAL, VELHA = 75, 240, 60   # segundos: do alerta à 2ª consulta; entre as de rotina; idade do quadro acima da qual eles mesmos mandam não usar
RETA, FINAL = 36, 90                 # minuto da NBA em que começa a reta final; segundos entre as de rotina nela, se a cota sobra
BASE = 420, 135                      # segundos garantidos até o último jogo (fora da reta, na reta): 12 jogos em 7 horários = 148 e 176 min de relógio, 99 consultas das 100 de rotina
DEMO_DIA, DEMO_GERAL = 5000, 15      # na demonstração: teto nosso por dia, e uma consulta por volta (~18 s)
_EST = {"ate": 0.0, "t": -1e9}
ESPERA = 1.0
ESPERA_TIME, REPETE, ANTIGA = 2.0, 60, 180      # segundos: pontos de um time espera a resposta; entre consultas do mesmo jogo sem valor; leitura que ainda serve para achar candidato
_ULTIMO = [-1e9, None]               # (relógio, quadro) da última resposta boa
_PEDIU = {}
CARONA, SERVE, DESISTE = 60, 20, 12   # segundos: quanto a rotina espera por uma consulta à bet365; a mesma resposta serve aos alertas da volta; sem resposta até aqui, falhou
POUCAS = 10                          # restando isto no dia, a 2ª consulta do alerta não sai: fica para a 1ª dos próximos
_FILA = []                           # [aposta, relógio do envio, vez]
_PAR = {}                            # "x": a consulta que saiu junto com a da bet365 e ainda não foi anotada
MERC = {"totals": ("over", "under"), "spreads": ("home", "away")}


def _site():
    """(chave, endereço, consultas por dia) do serviço em uso, ou ("", "", 0)."""
    return next(((k, url, dia) for nome, url, dia in SITES if (k := os.environ.get(nome, "").strip())), ("", "", 0))


def _chave():
    return _site()[0]


def _dia():
    return _site()[2]


def usadas(mais=0):
    """Consultas do dia (UTC), guardadas junto da cota da MoviOdds para valer nos próximos turnos."""
    c, dia = movi.cota(), f"{movi._agora():%Y-%m-%d}"
    n = c["pinn"]["n"] if (c.get("pinn") or {}).get("dia") == dia else 0
    if mais:
        c["pinn"] = {"dia": dia, "n": n + mais}
        movi.ARQ.write_text(json.dumps(c), encoding="utf-8")
    return n + mais


def _abrir():
    chave, url, _ = _site()
    req = urllib.request.Request(url + ROTA, headers={"x-portal-apikey": chave, "User-Agent": "python-client"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
        return estado(json.loads(r.read()), r.headers)


def estado(d, cab):
    """(resposta, "fresh" ou outro, idade em ms). O pinnodds.com diz no cabeçalho; o pinnapi.com, no campo "stale". Sem nenhum dos dois, não vale."""
    s = cab.get("X-Data-Status") or {False: "fresh", True: "stale"}.get(d.get("stale"))
    return d, s, cab.get("X-Data-Age-Ms")


def demo(cfg):
    """A demonstração está valendo agora? Data ausente ou mal escrita = não."""
    try:
        return movi._agora() < datetime.fromisoformat(cfg["pinn_demo_ate"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def _pode(guarda, dia):
    return bool(_chave()) and time.monotonic() >= _EST["ate"] and usadas() < dia - guarda


def _carente(v):
    """Este jogo está num momento em que falta odd nas outras fontes?"""
    import propline
    return str(v[0]).startswith("el") or v[3] >= RETA or nba_creditos.VALE[0] is None or not propline.ativa()


def _na_reta():
    return any(str(v[0]).startswith("el") or v[3] >= RETA for v in _vivos())        # a janela da EuroLeague (30 a 37) já é a hora da aposta


def _geral():
    """Segundos entre as de rotina: 4 min, 90 s na reta final; mais que isso se a parte delas não chegaria ao último jogo de hoje."""
    import cota_propline as q
    import propline
    try:
        fora, reta = q.resta_hoje((nba_creditos.HANDICAP[0], RETA, nba_creditos.HANDICAP[1]))
        fora = fora if nba_creditos.VALE[0] is None or not propline.ativa() else 0      # com a PropLine de pé, fora da reta não se gasta
        i = _na_reta()
        return max((GERAL, FINAL)[i], q.freio(_dia() - ALERTAS - usadas(), fora, reta + q.minutos_el(), BASE)[i])
    except Exception as ex:
        print(f"{NOME}, freio da cota: {type(ex).__name__}", flush=True)
        return GERAL


def _buscar(x):
    """Só a rede: é a única parte que roda em paralelo. "em" é gravado por último e quer dizer "terminou"."""
    try:
        x["r"] = _abrir()
    except Exception as ex:
        x["erro"] = ex
    x["em"] = movi._agora()


def junto(cfg, alerta):
    """Chamado logo antes de uma consulta à bet365: a da Pinnacle sai agora, em paralelo, e volta na hora. alerta = tem a parte guardada; senão é a de rotina, só se já deu a hora dela."""
    try:
        if not cfg.get("pinn_junto", False) or not cfg.get("pinn_sombra", False) or not os.environ.get("LINHAS_PASTA"):
            return
        t, x, livre = time.monotonic(), _PAR.get("x"), demo(cfg)
        if x and t - x["t"] < SERVE or not alerta and t - _EST["t"] < (DEMO_GERAL if livre else _geral()) or not _pode(0 if alerta else ALERTAS, DEMO_DIA if livre else _dia()):
            return
        vivos = _vivos()
        if not alerta and not any(map(_carente, vivos)):
            return
        usadas(1)
        _EST["t"] = t
        x = _PAR["x"] = {"t": t, "vivos": vivos}
        x["linha"] = threading.Thread(target=_buscar, args=(x,), daemon=True)
        x["linha"].start()
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}", flush=True)


def opinar(cfg, linha):
    """A linha da mensagem com a opinião da Pinnacle, ou None: não respondeu a tempo, não tem o jogo ou o quadro está velho. Marca linha["pinn"] para medir depois."""
    try:
        x = _PAR.get("x")
        if not cfg.get("pinn_alerta", False) or not x or time.monotonic() - x["t"] >= SERVE:
            return None
        x["linha"].join(ESPERA)
        j = _achar(_tratar(x) or [], linha["casa_time"], linha["fora_time"]) if "em" in x else None
        c = j and j[1].get(linha["mercado"])
        if not c:
            return None
        real = fonte_real(linha)
        ok = movi.valor(movi.centro(c, real), real) >= cfg.get("movi_minimo", .03)
        linha["pinn"] = {"confirma": ok}               # sem o número: a planilha é pública
        return ("✅ A Pinnacle confirma o valor" if ok else "⚠️ A Pinnacle não confirma o valor", False)
    except Exception as ex:
        print(f"{NOME}, no alerta: {type(ex).__name__}", flush=True)
        return None


def _centros(js, casa, fora, dec):
    """(pontos do mandante, do visitante) que a Pinnacle espera no fim, sem a margem dela, ou None. No fim do jogo ela fecha os pontos de um time e deixa o total e o
    handicap: a linha sai deles (Pistons x Magic, 01/01/2027: a estimada pela outra fonte dizia ~116,7, a Pinnacle ~119,5, e o Over 116.5 pagava 1,28 com mínima de 1,68)."""
    import odd_propria
    j = _achar(js or [], casa, fora)
    if not j:
        return None
    centro = lambda c, merc: c[0] + odd_propria.margem(merc, 4 * dec / nba_creditos.TOT) * NormalDist().inv_cdf((1 / c[1]) / (1 / c[1] + 1 / c[2]))
    cs = [j[1].get(k) for k in ("time_casa", "time_fora")]
    if all(cs):
        return tuple(centro(c, "time") for c in cs)
    t, h = j[1].get("totals"), j[1].get("spreads")
    if not t or not h:
        return None
    t, h = centro(t, "total"), centro([-h[0], *h[1:]], "hcp")       # h = vantagem do mandante
    return (t + h) / 2, (t - h) / 2


def time_antes(casa, fora, dec):
    """A última leitura, de até ANTIGA segundos: só para saber se há candidato quando a PropLine não responde. Quem decide é time_agora."""
    return _centros(_ULTIMO[1], casa, fora, dec) if time.monotonic() - _ULTIMO[0] <= ANTIGA else None


def time_agora(cfg, jogo, casa, fora, dec, tem_outra):
    """PRECISÃO nos PONTOS DE UM TIME da NBA (usuário, 31/12/2026: "não precisa de aviso, preciso da precisão dela"): a linha real da Pinnacle no lugar da estimada pelo total e handicap.
    725 jogos, apostando na Unibet dos 36 aos 44 min: 155 apostas +36,5 un com a casa na conta, 168 e +45,5 com a Pinnacle (nba-calibragem/peso_pinnacle.py). No total e no handicap ela não
    melhorou a conta de hoje, por isso não entra neles. None = não respondeu: vale a estimada (tem_outra); False = não mandar agora."""
    nada = None if tem_outra else False
    try:
        if not cfg.get("pinn_time", False) or not _chave():
            return nada
        t = time.monotonic()
        if t - _ULTIMO[0] >= SERVE:
            if t - _PEDIU.get(jogo, -1e9) < REPETE and _PEDIU.get((jogo, "ok")):
                return False                    # ela acabou de responder que não há valor: não gasta outra consulta por volta
            _PEDIU[jogo], _PEDIU[jogo, "ok"] = t, False
            junto({**cfg, "pinn_junto": True}, True)
            x = _PAR.get("x")
            if not x or t - x["t"] >= SERVE:
                return nada
            x["linha"].join(ESPERA_TIME)
            if "em" not in x:
                return nada
            _tratar(x)
        c = _centros(_ULTIMO[1], casa, fora, dec) if t - _ULTIMO[0] < SERVE else None
        _PEDIU[jogo, "ok"] = bool(c)
        return c or nada
    except Exception as ex:
        print(f"{NOME}, pontos do time: {type(ex).__name__}", flush=True)
        return nada


def ler(guarda, dia):
    """[(jogo, {mercado: [linha, odd, odd]}, segundos desde a última mudança)] ou None. A chave vai no cabeçalho e nunca aparece no log."""
    if not _pode(guarda, dia):
        return None
    usadas(1)
    x = {}
    _buscar(x)
    return _tratar(x)


def _tratar(x):
    """O quadro da resposta, lido uma vez só (o alerta e a anotação usam o mesmo)."""
    if "js" not in x:
        x["js"] = _quadro(x)
        if x["js"]:
            _ULTIMO[:] = x.get("t", time.monotonic()), x["js"]
    return x["js"]


def _quadro(x):
    s = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    if "r" in x:
        d, estado, idade = x["r"]
        s["ok"] += 1
    else:
        ex = x.get("erro") or TimeoutError()
        cod = getattr(ex, "code", None)
        s["recusas" if cod in (401, 403, 429) else "falhas"] += 1
        _EST["ate"] = time.monotonic() + (1800 if cod in (401, 403, 429) else 60)
        print(f"{NOME}: {type(ex).__name__} {cod or ''}", flush=True)
        return None
    if estado != "fresh" or idade is not None and int(idade) > VELHA * 1000:
        return []
    out, agora = [], x["em"].timestamp()
    for j in d.get("events") or []:
        p = (j.get("periods") or {}).get("num_0") or {}
        if p.get("status") != "open" or j.get("special") or j.get("event_type") != "live":
            continue
        ms = {m: x for m, lados in MERC.items() if (x := linhas_nba._principal({float(l): o for l, o in (p.get(m) or {}).items()}, *lados))}
        for lado, nome in (("home", "time_casa"), ("away", "time_fora")):
            if x := linhas_nba._principal({float(l): o for l, o in ((p.get("team_totals") or {}).get(lado) or {}).items()}, "over", "under"):
                ms[nome] = x
        out.append((j, ms, round(agora - j["updated_at"] / 1000, 1) if j.get("updated_at") else None))
    return out


def _achar(js, casa, fora):
    return next((x for x in js if movi.mesmo_time(casa, x[0]["home"]) and movi.mesmo_time(fora, x[0]["away"])), None)


def _anotar(js, vivos, lido):
    """O preço de todos os jogos nossos que vieram na consulta. lido = hora da resposta (a da gravação pode ser segundos depois)."""
    regs = []
    for i, casa, fora, dec, pc, pf in vivos:
        x = _achar(js, casa, fora)
        regs += [{"tipo": "pinn", "id": str(i), "min": round(dec, 2), "placar": [pc, pf], "merc": m, "linha": p[0], "odds": p[1:], "mudou": x[2], "lido": lido} for m, p in (x[1] if x else {}).items()]
    fluxo.pinn(regs)


def _vivos():
    import el_vivo
    import propline
    out = [(e["id"], e["homeName"], e["awayName"], dec, pc, pf) for e, dec, pc, pf in nba_creditos.VIVOS if nba_creditos.HANDICAP[0] <= dec <= nba_creditos.HANDICAP[1]]
    for j in el_vivo._AGENDA["jogos"]:
        p = propline._PLACAR.get(f"el{j[0]}")
        if p and (propline._agora() - p[-1][0]).total_seconds() < 60 and el_vivo.MARCAS[0][0] - .02 <= p[-1][1] <= el_vivo.MARCAS[-1][1]:
            out.append((f"el{j[0]}", j[3], j[4], *p[-1][1:4]))
    return out


def rodar(cfg, enviadas=()):
    """Uma vez por volta do monitor, depois dos alertas. No máximo 1 consulta. Um erro aqui nunca derruba nada."""
    if not cfg.get("pinn_sombra", False) or not os.environ.get("LINHAS_PASTA") or not _chave():
        return 0
    try:
        t, livre = time.monotonic(), demo(cfg)
        _FILA.extend([p, t, 1] for p in enviadas if p.get("sport_key") in movi.LIGAS and p.get("mercado") in MERC)
        _FILA[:] = [x for x in _FILA if t - x[1] < 200]                        # passou da hora: a 2ª consulta já não serve
        if not livre and usadas() >= _dia() - POUCAS:
            _FILA[:] = [x for x in _FILA if x[2] == 1]
        par = _PAR.get("x")
        if par and "em" not in par and t - par["t"] < DESISTE:
            return 0                                                           # ainda não respondeu: fica para a próxima volta, sem esperar
        if par:                                                                # saiu junto com a da bet365
            del _PAR["x"]
            prontos = [x for x in _FILA if (par["t"] - x[1] >= DEPOIS if x[2] > 1 else x[1] - par["t"] < CARONA)]
            js, vivos, lido = _tratar(par), par["vivos"], par.get("em")
        else:
            prontos = [x for x in _FILA if x[2] == 1 or t - x[1] >= DEPOIS]
            vivos = _vivos() if prontos or t - _EST["t"] >= (DEMO_GERAL if livre else _geral() + CARONA * bool(cfg.get("pinn_junto", False))) else []
            if not prontos and not any(map(_carente, vivos)):
                return 0
            js = ler(0 if prontos else ALERTAS, DEMO_DIA if livre else _dia())
            lido = movi._agora()
        if js is None:
            return 0
        _EST["t"] = par["t"] if par else t
        lido = f"{lido:%Y-%m-%dT%H:%M:%S.%f}"[:-3] + "Z"
        _anotar(js, vivos, lido)
        regs = []
        for x in prontos:
            p, _, vez = x
            real = fonte_real(p)
            j = _achar(js, p["casa_time"], p["fora_time"])
            c = j and j[1].get(p["mercado"])
            regs.append({"tipo": "pinn_alerta", "id": p["evento_id"], "merc": p["mercado"], "selecao": p["selecao"], "casa": p["casa"], "odd": real["odd"], "vez": vez,
                         "preco": c, "mudou": j[2] if j else None, "valor": round(movi.valor(movi.centro(c, real), real), 4) if c else None,
                         "lido": lido, "junto": bool(par)})
            x[2] += 1
        _FILA[:] = [x for x in _FILA if x[2] <= 2]
        fluxo.pinn(regs)
        return 1
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}", flush=True)       # sem detalhes: o log é público
        return 0


def fonte_real(p):
    import fonte365
    return fonte365.real(p)
