"""Canto limite (Over meio canto acima do atual, no fim de cada tempo). Desde 22/12/2026 alerta no Telegram (config canto_limite_alerta),
pelas mesmas regras dos outros alertas ao vivo (aovivo.despachar). Esta planilha guarda tudo, inclusive o que os tetos barraram.

Ideia vinda de um texto sobre o CornerPro, refeita com dados: a chance sai de 1.261 jogos de 15 ligas (ESPN, set a dez/2026, minuto
de cada canto) e a aposta só é anotada se a odd da Unibet pagar mais que ela. A regra original (casa empatando ou perdendo e
pressionando) não se confirmou: +2,9 pts (±3,6) no 1º tempo e +1,0 (±3,9) no fim. A que se confirmou foi, só no fim do jogo,
quem perde por 1 gol pressionando mais, casa ou fora: +8,7 pts (±5,4), igual nas duas metades da amostra. Aqui entra com +5.

Acréscimos (medidos nos mesmos jogos): antes da placa, a previsão sai das paradas do tempo (lesão, VAR, substituição, gol) e mexe na
chance; depois da placa, vale o acréscimo anunciado, descontado o que já passou."""
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor
import espn

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_canto_limite.json"
# chance de sair pelo menos mais 1 canto até o fim do tempo, depois do minuto da chave (minuto da narração)
BASE = {"1T": {31: .826, 32: .807, 33: .793, 34: .769, 35: .744, 36: .708, 37: .680, 38: .646, 39: .603, 40: .556, 41: .508,
               42: .446, 43: .392, 44: .317, 45: 0.239},
        "FT": {79: .826, 80: .809, 81: .791, 82: .767, 83: .733, 84: .703, 85: .674, 86: .645, 87: .619, 88: .562, 89: .512, 90: 0.453}}
BONUS = 0.05
# Importância do jogo e estilo (ideias do usuário, 22/12/2026), medidos em ~1.260 jogos ALÉM do minuto e do acréscimo: só o mandante
# forte (60%+ nas odds pré-jogo) que não está vencendo no 1º tempo se destacou: +9,2 pts (±5,8). Como foram 16 fatores testados e o
# ganho em jogos separados não se confirmou, entra só com +3. Título, rebaixamento, topo x fundo, favorito perdendo, cruzamentos e
# times ofensivos ficaram dentro da margem de erro: vão na mensagem e na planilha ("contexto"), sem mexer na chance.
BONUS_FORTE = 0.03
FORTE = 0.60
FAV = {}       # odds pré-jogo da Pinnacle guardadas pelo monitor (aovivo.main)
PERFIL = [None]  # aovivo.perfil_times
# acréscimo previsto = constante do minuto + paradas do tempo (minutos parados pelo relógio da narração, em segundos) + liga.
# Fora da amostra: erro médio 0,8 a 1,0 min; "5 ou mais" no fim acerta 82% (acontece em 49%), "3 ou mais" no 1º tempo, 85% (42%).
MIN_FIM = {"1T": 45, "FT": 90}
ACR_CONST = {"1T": {31: 1.56, 32: 1.51, 33: 1.47, 34: 1.42, 35: 1.38, 36: 1.33, 37: 1.29, 38: 1.25, 39: 1.2, 40: 1.16, 41: 1.12, 42: 1.08, 43: 1.04, 44: 1, 45: 0.82},
    "FT": {79: 3.44, 80: 3.4, 81: 3.36, 82: 3.32, 83: 3.28, 84: 3.25, 85: 3.21, 86: 3.18, 87: 3.15, 88: 3.11, 89: 3.07, 90: 2.86}}
ACR_PESOS = {"1T": {"parado": 0.87, "subs": 0.18, "var": 1.6, "gols": 0.39, "amar": 0.15, "verm": 0.53, "d0": -0.24, "d1": -0.11, "d3": -0.28},
    "FT": {"parado": 0.61, "subs": 0.07, "var": 1.08, "gols": 0.22, "amar": 0.09, "verm": 0.36, "d0": 0.06, "d1": 0.45, "d3": -1.05}}
ACR_LIGA = {"1T": {"arg.1": -0.51, "bra.1": 1.4, "bra.2": 1.23, "eng.1": 0.31, "eng.2": -0.06, "esp.1": -0.18, "fra.1": -0.12, "ger.1": -0.09, "ita.1": -0.71, "mex.1": 0.66, "ned.1": -0.71, "por.1": -0.45, "uefa.champions": -0.75, "uefa.europa": -0.59, "usa.1": 0.58},
    "FT": {"arg.1": -0.06, "bra.1": 1.13, "bra.2": 0.93, "eng.1": 0.43, "eng.2": 0, "esp.1": -0.13, "fra.1": 0.22, "ger.1": -0.72, "ita.1": -0.4, "mex.1": 0.65, "ned.1": -0.83, "por.1": -0.29, "uefa.champions": -0.92, "uefa.europa": -0.85, "usa.1": 0.85}}
ACR_MEDIA = {"1T": 2.49, "FT": 4.73}
EFEITO = {"1T": 0.12, "FT": 0.145}  # quanto cada minuto acima da média acelera o canto
ACR_BOM = {"1T": 3, "FT": 5}  # só alerta com pelo menos isto de acréscimo (config canto_limite_acrescimo_min)
TAXA_ACR = {"1T": .1175, "FT": .1325}  # chance por minuto anunciado: 1 - exp(-taxa x minutos)
# Sem narração (Bélgica, Escócia, Turquia, 2. Bundesliga, várias copas): estimativa do fim do jogo só com gols e cartões do 2º tempo e
# placar, vistos na Unibet. Em 1.259 jogos, com cada liga fora do treino: "5,5 ou mais" acerta placa de 5+ em 73% (94 jogos) e o
# ganho na chance de canto não se confirmou. Por isso só anota, nunca alerta nem mexe na chance. No 1º tempo não prevê nada.
EST_CONST = {79: 4.42, 80: 4.4, 81: 4.39, 82: 4.38, 83: 4.37, 84: 4.36, 85: 4.35, 86: 4.34, 87: 4.32, 88: 4.31, 89: 4.29, 90: 4.15}
EST_PESOS = {"gols": .12, "amar": .15, "verm": .87, "d0": -.22, "d1": .41, "d3": -1.25}
EST_BOM = 5.5
# Sem a narração da ESPN (modelo de 30/12/2026): só gols, cartões, trocas e VAR do API-Football. 1.260 jogos, conferido na metade não usada: erro médio
# 1,1 min (com a narração 0,84 e 0,97) e, nos previstos longos, placa média de 3,9 (1T) e 5,8 (FT). backtest/ajustar_acrescimo_api.py
API_CONST = {"1T": {39: 1.56, 40: 1.54, 41: 1.51, 42: 1.48, 43: 1.45, 44: 1.42, 45: 0.92}, "FT": {84: 3.94, 85: 3.91, 86: 3.89, 87: 3.85, 88: 3.82, 89: 3.79, 90: 3.63}}
API_PESOS = {"1T": {"subs": .95, "var": 1.67, "gols": .36, "amar": .17, "verm": .43, "d0": -.08, "d2": -.08},
             "FT": {"subs": .09, "var": 1.16, "gols": .21, "amar": .09, "verm": .48, "d0": -.21, "d2": -.79}}
# Liga Saudita (31/12/2026, ok do usuário): sem placa nos dados; estimada em 450 jogos pelo que acontece no tempo extra, com 15 ligas de placa conhecida: 1º tempo
# 3,0 a 3,4 min (previsto sem ajuste: 2,24). Entra +0,6, abaixo da menor estimativa. Rever em 04/01/2027
# Todos os campeonatos (31/12/2026, pedido do usuário), fim do jogo: duas fontes separadas, com reta nas ligas de placa conhecida (erro de 0,25 min em liga não vista): relógio
# final da ESPN (1.927 jogos) e último lance da MoviOdds (1.450). Entra o menor ajuste das duas: Escócia -0,8, Conference -0,6, Saudita +0,4. 2. Bundesliga (-0,7) e Bélgica (-0,3) também são
# mais curtas, mas nos 23 jogos que o ajuste tiraria saiu canto em 19: ficam como estão até a revisão de 04/01/2027. Copas: a fonte não anota o acréscimo em muitas. 1º tempo: não muda.
API_LIGA = {"1T": {"arg.1": -.44, "bra.1": 1.52, "bra.2": 1.46, "eng.1": .32, "eng.2": .03, "esp.1": -.25, "fra.1": -.12, "ger.1": -.06, "ita.1": -.88, "mex.1": .82, "ned.1": -.92, "por.1": -.52,
                   "uefa.champions": -1.05, "uefa.europa": -.66, "usa.1": .75, "ksa.1": .6},
            "FT": {"arg.1": -.01, "bra.1": 1.25, "bra.2": 1.18, "eng.1": .57, "eng.2": .06, "esp.1": -.26, "fra.1": .33, "ger.1": -.88, "ita.1": -.59, "mex.1": .89, "ned.1": -1.1, "por.1": -.33,
                   "uefa.champions": -1.11, "uefa.europa": -1.09, "usa.1": 1.11, "sco.1": -.8, "uefa.europa.conf": -.6, "ksa.1": .4}}
FILA = []      # entradas desta volta, à espera do envio
NARRACAO = {}  # evento -> {"lances": [(tipo, minuto, minuto de acréscimo, segundo)], "placa": {"1T": (minutos, relógio em que foi vista)}}
PERIODO = {"FIRST_HALF": "1T", "SECOND_HALF": "FT"}
SPORT = {l[0]: l[3] for l in coletor.LIGAS}


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(plan):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


def narracao(evento_id, comentarios):
    """Guarda as paradas e a placa de acréscimos da narração da ESPN (a mesma já lida pelo monitor; não gera consulta)."""
    lances, n = [], NARRACAO.setdefault(evento_id, {"lances": [], "placa": {}})
    for c in comentarios or []:
        m = re.match(r"(\d+)'(?:\+(\d+))?", (c.get("time") or {}).get("displayValue") or "")
        if not m:
            continue
        t, x, y = (c.get("text") or "").lower(), int(m[1]), int(m[2] or 0)
        placa = re.search(r"announced (\d+) minutes?", t)
        if placa:
            if x in (45, 90):
                n["placa"].setdefault("1T" if x == 45 else "FT", (min(int(placa[1]), 12), time.monotonic()))
            continue
        tipo = ("volta" if t.startswith("delay over") else "para" if t.startswith("delay") else "sub" if t.startswith("substitution")
                else "var" if t.startswith("var") else "gol" if t.startswith(("goal!", "own goal"))
                else "verm" if "red card" in t or "second yellow" in t else "amar" if "yellow card" in t else None)
        if tipo:
            seg = (c.get("time") or {}).get("value")
            lances.append((tipo, x, y, x * 60 - 30 if seg is None else seg))
    n["lances"], n["lida"] = lances, any("foul by" in t or t.startswith(("attempt", "corner,"))
                                         for t in ((c.get("text") or "").lower() for c in comentarios or []))
    # sem faltas e chutes é só o resumo (quase sempre em Bélgica, Escócia e Turquia): não traz as paradas, não dá para prever


def lances_api(evento_id, lances):
    """Os lances do API-Football [(tipo, minuto, acréscimo, lado)] no lugar da narração. Não há placa nem paradas."""
    NARRACAO.setdefault(evento_id, {"lances": [], "placa": {}}).update(lances=[(t, x, y, x * 60) for t, x, y, _ in lances], lida=True, api=True)


def _acrescimo_api(v, tempo, lances):
    T = v["min"] + 1
    if T not in API_CONST[tempo]:
        return None
    ls = [l for l in lances if (0 if tempo == "1T" else 45) < l[1] <= T and not (tempo == "1T" and l[2])]
    q, dif = lambda k: sum(l[0] == k for l in ls), abs(v["placar"][0] - v["placar"][1])
    f = {"subs": len({l[1] for l in ls if l[0] == "sub"}), "var": q("var"), "gols": q("gol"), "amar": q("amar"), "verm": q("verm"), "d0": dif == 0, "d2": dif >= 2}
    x = API_CONST[tempo][T] + sum(p * f[k] for k, p in API_PESOS[tempo].items()) + API_LIGA[tempo].get(_liga_espn(v["liga"]), 0)
    return round(min(max(x, 0), 12), 1), "previsto"


def acrescimo(v, tempo):
    """(minutos previstos ou anunciados, "previsto"|"anunciado"), ou None sem narração."""
    n = NARRACAO.get(v["id"])
    if not n:
        return None
    if tempo in n["placa"]:
        return n["placa"][tempo][0], "anunciado"
    if n.get("api"):
        return _acrescimo_api(v, tempo, n["lances"])
    T, ini = v["min"] + 1, 0 if tempo == "1T" else 45
    if not n.get("lida") or T not in ACR_CONST[tempo]:
        return None
    ls = sorted((l for l in n["lances"] if ini < l[1] <= T and not (tempo == "1T" and l[2])), key=lambda l: l[3])
    parado, desde = 0, None
    for k, _, _, seg in ls:
        if k == "para" and desde is None:
            desde = seg
        elif k == "volta" and desde is not None:
            parado, desde = parado + min(max(seg - desde, 0), 720), None
    if desde is not None:  # ainda parado
        parado += min(max(T * 60 - desde, 0), 720)
    q = lambda k: sum(l[0] == k for l in ls)
    dif = abs(v["placar"][0] - v["placar"][1])
    f = {"parado": parado / 60, "subs": q("sub") if tempo == "1T" else len({l[1] for l in ls if l[0] == "sub"}), "var": q("var"),
         "gols": q("gol"), "amar": q("amar"), "verm": q("verm"), "d0": dif == 0, "d1": dif == 1, "d3": dif >= 3}
    return round(min(max(ACR_CONST[tempo][T] + sum(p * f[k] for k, p in ACR_PESOS[tempo].items())
                         + ACR_LIGA[tempo].get(_liga_espn(v["liga"]), 0), 0), 12), 1), "previsto"


def estimado(v, tempo):
    """Acréscimo estimado sem narração (só fim do jogo), ou None se o monitor não viu o fim do 1º tempo."""
    import fotos_cantos
    a = (fotos_cantos._placares().get(str(v["id"])) or {}).get("1T") or {}
    if tempo != "FT" or v["min"] + 1 not in EST_CONST or not a.get("ok") or not a.get("amar") or not v.get("amar"):
        return None
    dif = abs(v["placar"][0] - v["placar"][1])
    f = {"gols": sum(v["placar"]) - sum(a["placar"]), "amar": sum(v["amar"]) - sum(a["amar"]), "verm": 0,
         "d0": dif == 0, "d1": dif == 1, "d3": dif >= 3}  # com expulsão a entrada já é descartada
    return round(min(max(EST_CONST[v["min"] + 1] + sum(p * f[k] for k, p in EST_PESOS.items()), 0), 12), 1)


def _liga_espn(liga):
    import analista
    return analista.ESPN.get(SPORT.get(liga, ""), "").split("/")[-1]


def _resta_placa(v, tempo):
    """Minutos que faltam do acréscimo anunciado. Conta o maior entre o relógio do jogo e o tempo desde que a placa foi vista."""
    minutos, vista = NARRACAO[v["id"]]["placa"][tempo]
    jogo = max(0, v["min"] - MIN_FIM[tempo] + 1)
    return minutos - max(jogo, (time.monotonic() - vista) / 60)


def na_janela(v):
    """O relógio da Unibet marca minutos completos: 41 = 42º minuto em andamento, que na narração é 42'."""
    t = PERIODO.get(v.get("per"))
    if not t or v.get("corre") is False:
        return None  # intervalo, fim ou jogo parado
    if t in NARRACAO.get(v["id"], {}).get("placa", {}) and v["min"] >= MIN_FIM[t] - 1:
        return t if _resta_placa(v, t) > 0 else None
    # antes da placa: até o minuto 44/89, já contando com o acréscimo previsto
    return t if v["min"] + 1 in BASE[t] else None


# Leitura curta (pedido do usuário, 28/12/2026). Em 1.554 leituras de 22 a 27/12 (backtest/leituras_canto_limite.py) a odd do +0,5 canto nunca chegou ao
# mínimo de 1,57 antes dos 38' e dos 84' do relógio, e o mercado já estava fechado em todas as leituras dos 43' e dos 88' em diante
LER_DE, LER_ATE = {"1T": 38, "FT": 83}, {"1T": 42, "FT": 87}
# a ESPN só dá o resumo: sem paradas não há previsão de acréscimo, e sem ela nunca alerta (só anotava)
SEM_NARRACAO = {"soccer_belgium_first_div", "soccer_belgium_cup", "soccer_spl", "soccer_turkey_super_league", "soccer_turkey_cup", "soccer_germany_bundesliga2",
                "soccer_saudi_arabia_pro_league"}


def vale_ler(cfg, v, aberto=False, plan=()):
    """Consultar a Unibet para o canto limite agora? Só com o que já se sabe sem ela: relógio, placar, escanteios, expulsão e liga.
    aberto = a última leitura deste tempo ainda tinha a linha: segue lendo depois do último minuto até fechar."""
    t = PERIODO.get(v.get("per"))
    if not cfg.get("canto_limite_leitura_curta", False):
        return na_janela(v)
    if not t or v.get("corre") is False or v["min"] < LER_DE[t] or (v["min"] > LER_ATE[t] and not aberto):
        return None
    if not v.get("cantos") or None in v["cantos"] or any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return None  # avaliar() recusaria de qualquer jeito
    if SPORT.get(v["liga"]) in SEM_NARRACAO and not NARRACAO.get(v["id"], {}).get("api"):
        return None
    if any(x["evento_id"] == f"k{v['id']}" and x["tempo"] == t and x.get("boa") for x in plan):
        return None  # já entrou neste tempo
    return t


def tem_linha(v, K):
    t = PERIODO.get(v.get("per"))
    return bool(t and K and v.get("cantos") and None not in v["cantos"]
                and ((K.get("escanteios_1t" if t == "1T" else "escanteios") or {}).get(sum(v["cantos"]) + 0.5) or {}).get("Over"))


def favorito(v):
    """("c"|"f", chance pré-jogo aproximada) do favorito, ou None sem as odds de antes do jogo."""
    from analista import casar
    casa, fora = v["jogo"].split(" x ", 1)
    o = next((x for x in FAV.values() if casar(casa, [x["casa"]], 0.6) and casar(fora, [x["fora"]], 0.6)), None)
    if not o:
        return None
    lado, odd = min(("c", o["odd_casa"]), ("f", o["odd_fora"]), key=lambda t: t[1])
    return lado, round(0.975 / odd, 3)  # 0,975 = desconto médio da margem da Pinnacle


def contexto_jogo(v, tempo):
    """Selos curtos da importância do jogo e do estilo dos times (só informação)."""
    import contexto
    out, (gc, gf) = [], v["placar"]
    casa, fora = v["jogo"].split(" x ", 1)
    if v.get("fav") and v["fav"][1] >= .5:
        lado, p = v["fav"]
        dif = (gc - gf) * (1 if lado == "c" else -1)
        if lado == "c" and p >= FORTE:
            out.append("mandante forte")
        if dif < 0:
            out.append("favorito perdendo")
    sk = SPORT.get(v["liga"], "")
    txt = " | ".join(x["txt"] for x in (contexto.necessidade(sk, t) for t in (casa, fora)) if x and x["precisa"])
    if "título" in txt or "líder, só" in txt:
        out.append("disputa de título")
    if "rebaixamento" in txt:
        out.append("briga contra o rebaixamento")
    import analista
    import coletor
    if sk in coletor.COPAS:
        out.append("copa nacional")
    for g in contexto._tabela(analista.ESPN[sk]) if sk in analista.ESPN else []:
        nomes = [e["time"] for e in g]
        a, b = contexto.achar(casa, nomes), contexto.achar(fora, nomes)
        if a and b and a != b:
            r = sorted(e["rank"] for e in g if e["time"] in (a, b))
            if r[0] <= len(g) * .25 and r[1] > len(g) * .75:
                out.append("topo x fundo da tabela")
            break
    if v.get("cruz") and None not in v["cruz"] and v["min"] >= 30 and sum(v["cruz"]) / v["min"] * 95 >= 39:
        out.append("muitos cruzamentos")  # ritmo de hoje no terço de cima das ligas
    if PERFIL[0]:
        p = PERFIL[0](v["liga"], casa, fora)
        if p and p.get("cenario"):
            out.append("times ofensivos")
    return out


def chance(v, tempo, mom):
    """(probabilidade de mais 1 canto, motivo). `mom`: últimos 10 minutos (aovivo.momento)."""
    acr, (gc, gf) = acrescimo(v, tempo), v["placar"]
    if acr and acr[1] == "anunciado" and v["min"] >= MIN_FIM[tempo] - 1:
        return 1 - math.exp(-TAXA_ACR[tempo] * max(_resta_placa(v, tempo), 0)), "acréscimo anunciado"
    p = BASE[tempo][v["min"] + 1]
    if acr:  # mais ou menos acréscimo que a média do futebol
        p = 1 - math.exp(-max(-math.log(1 - p) + EFEITO[tempo] * (acr[0] - ACR_MEDIA[tempo]), .02))
    if tempo == "FT" and abs(gc - gf) == 1 and mom and mom.get("chutes_c") is not None and mom.get("chutes_f") is not None:
        pr = {l: mom[f"chutes_{l}"] + (mom.get(f"cantos_{l}") or 0) for l in "cf"}
        a, b = ("c", "f") if gc < gf else ("f", "c")
        if pr[a] > pr[b]:
            return p + BONUS, "quem perde por 1 pressiona"
    if tempo == "1T" and v.get("fav") and v["fav"][0] == "c" and v["fav"][1] >= FORTE and gc <= gf:
        return p + BONUS_FORTE, "mandante forte sem vencer"
    return p, "tempo que falta"


def pode_pagar(cfg, v, K, plan):
    """A narração da ESPN (paradas e placa) pode virar aposta agora? Só se a odd da Unibet pagaria com o MAIOR acréscimo possível: abaixo disso
    avaliar() recusa de qualquer jeito. Vale também aos 45/90 à espera da placa. Devolve o tempo ("1T"/"FT") ou None."""
    t = PERIODO.get(v.get("per"))
    if not t or v.get("corre") is False or t in NARRACAO.get(v["id"], {}).get("placa", {}) or not K or not v.get("cantos") or None in v["cantos"]:
        return None
    if v["min"] + 1 not in BASE[t] and not MIN_FIM[t] <= v["min"] <= MIN_FIM[t] + 6:
        return None
    if any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return None
    odd = ((K.get("escanteios_1t" if t == "1T" else "escanteios") or {}).get(sum(v["cantos"]) + 0.5) or {}).get("Over")
    if not odd or not cfg.get("cantos_odd_minima", 1.57) <= odd <= cfg.get("odd_maxima", 3.5):
        return None
    if any(x["evento_id"] == f"k{v['id']}" and x["tempo"] == t and x.get("boa") for x in plan):
        return None  # já entrou neste tempo
    p = 1 - math.exp(-TAXA_ACR[t] * 12)      # placa máxima
    if v["min"] + 1 in BASE[t]:
        p = max(p, 1 - math.exp(math.log(1 - BASE[t][v["min"] + 1]) - EFEITO[t] * (12 - ACR_MEDIA[t])) + max(BONUS, BONUS_FORTE))
    return t if p * odd - 1 >= cfg.get("canto_limite_ev_minimo", 0.05) else None


# ANTECIPAR A PLACA (usuário, 29/12/2026): a casa quase não cobra o acréscimo longo, e a odd que chega tem 30 a 80 s. Sem canto ela só sobe: Unibet +7,7% (1T) e
# +4,5% (fim) em 60 s, 850 jogos (backtest/ticks_cantos.py). Sem a linha na fonte, no 1T vale a odd típica da Unibet no minuto (backtest/canto_odd_estimada.py).
SOBE = {"1T": .00128, "FT": .00075}                  # alta por segundo de atraso
TIPICA = {38: 1.58, 39: 1.70, 40: 1.85, 41: 2.05}
# 31/12/2026 (usuário: "pq quase não sai alerta de cantos?"): a API-Football não trouxe a linha do 1º tempo em nenhum dos 28 jogos de 29 e 30/12, e a típica pedia 10%. Com 5%
# (config canto_tipica_ev_minimo), em 850 jogos com odd real: Unibet 17 -> 33 alertas, saiu canto em 65% -> 73%; bet365 26 -> 39, 62% -> 69%. Fim do jogo com acréscimo previsto de
# 4,5 em vez de 5 (canto_limite_acrescimo_min), com o teto de 25%: bet365 34 -> 58 apostas, 68% -> 66%; Unibet 24 -> 39, 75% -> 67%. Abaixo de 3 no 1º tempo o acerto cai a 60%: não mexer.
# 31/12/2026, decisão do usuário: 4 no fim. Na odd real: bet365 80 -> 103 apostas, +23 -> +45 un; Unibet 43 -> 57, +9 -> +3. Não provado: rever em 04/01/2027.


def odd_agora(cfg, v, K, tempo, linha):
    """(odd estimada para agora, odd lida ou None, origem). Origem None = odd lida, sem ajuste."""
    lida = ((K.get("escanteios_1t" if tempo == "1T" else "escanteios") or {}).get(linha) or {}).get("Over")
    if not cfg.get("canto_odd_estimada", False) or not coletor._novas():
        return lida, lida, None
    import ponte
    g = ponte.CANTOS.get(v["id"])
    if not g:                                         # jogo parado, placar trocado ou fora da fonte: não estima
        return lida, lida, None
    base = lida or g["linhas"].get((tempo, linha))
    if not base:
        if tempo == "1T" and "1T" not in g["tem"] and v["min"] in TIPICA:
            return TIPICA[v["min"]], None, "minuto"
        return None, None, None
    try:
        idade = (datetime.now(timezone.utc) - datetime.fromisoformat(str(g["em"]).replace("Z", "+00:00"))).total_seconds()
    except (ValueError, TypeError):
        idade = 0
    odd = round(base * (1 + SOBE[tempo] * min(max(idade, 0), 90)), 2)
    return odd, lida, None if odd == lida else "atraso" if lida else "3 opções"


def avaliar(cfg, v, K, mom, plan):
    """Aposta anotada, ou None. Uma por jogo e tempo (a primeira em que a odd paga), mais uma se depois surgir bom acréscimo."""
    tempo = na_janela(v)
    if not tempo or not K or not v.get("cantos") or None in v["cantos"]:
        return None
    if any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return None  # expulsão ou jogo decidido: mesma regra do resto do ao vivo
    linha = sum(v["cantos"]) + 0.5
    odd, lida, origem = odd_agora(cfg, v, K, tempo, linha)
    if not odd or not cfg.get("cantos_odd_minima", 1.57) <= odd <= cfg.get("odd_maxima", 3.5):
        return None
    p, motivo = chance(v, tempo, mom)
    ev = p * odd - 1
    if ev < (cfg.get("canto_tipica_ev_minimo", 0.10) if origem == "minuto" else cfg.get("canto_limite_ev_minimo", 0.05)):
        return None
    ident = f"k{v['id']}"
    acr = acrescimo(v, tempo)
    est = None if acr else estimado(v, tempo)
    boa = bool(acr and acr[0] >= (cfg.get("canto_limite_acrescimo_min") or ACR_BOM)[tempo])  # bom acréscimo: esta pode alertar
    alto = ev > cfg.get("desajuste_ev_maximo", 0.25)  # EV acima do teto do projeto: só anota, para medir
    # fim do jogo: acima do teto também alerta, com aviso (ok do usuário, 31/12/2026). 850 jogos, odd real: bet365 28 ap 75% +18,2 un (metades +8,3/+9,9; 30 s depois +10,4),
    # Unibet 4 de 4. 1º tempo ("pode alertar se estiver dentro do método e da rentabilidade aceitável"): só com odd até canto_1t_sem_teto_odd_max. Até 2,20: bet365 4 de 4, Unibet 2 de 3;
    # sem a linha na fonte (odd típica) saiu canto em 9 de 10. Acima de 2,20 segue só anotada: bet365 30 s depois 9 ap, -3,3 un. Amostra pequena: rever.
    boa = boa and (not alto or (bool(cfg.get("canto_fim_sem_teto", False)) if tempo == "FT" else odd <= cfg.get("canto_1t_sem_teto_odd_max", 0)))
    if any(x["evento_id"] == ident and x["tempo"] == tempo and (x.get("boa") or not boa) for x in plan):
        return None  # a anotada sem bom acréscimo não ocupa a vaga da boa
    casa, fora = v["jogo"].split(" x ", 1)
    return {"detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"), "inicio": v["inicio"], "esporte": "Futebol",
            "liga": v["liga"], "sport_key": SPORT.get(v["liga"], ""), "evento_id": ident, "jogo": v["jogo"], "casa_time": casa,
            "fora_time": fora, "mercado": "canto_limite", "tempo": tempo, "selecao": f"Over {linha:g}", "linha": linha, "odd": odd,
            "odd_justa": round(1 / p, 3), "prob": round(p, 3), "ev": round(ev, 4), "motivo": motivo, "minuto": v["min"],
            "acrescimo": acr and acr[0], "acrescimo_tipo": acr and acr[1], "acrescimo_estimado": est, "boa": boa, "ev_alto": alto,
            "placar_alerta": f"{v['placar'][0]} x {v['placar'][1]}", "resultado": "pendente", "lucro_unidade": 0.0,
            **({"odd_origem": origem, "odd_lida": lida} if origem else {})}


def rodar(cfg, fotos, momento):
    """`fotos`: [(leitura, odds da Unibet)] desta volta."""
    if not cfg.get("canto_limite", True):
        return 0
    import fonte_stats
    if fonte_stats.ligado(cfg):  # a ESPN só é lida na hora, e só se a odd puder pagar
        fonte_stats.paradas(cfg, fotos, ler())
    if cfg.get("canto_limite_alerta", False) and coletor._novas() and cfg.get("futebol_sem_odd", False):  # desligado: alerta só com odd lida (usuário, 29/12/2026)
        alertas_sem_preco(cfg, fotos, momento)
    fotos = [(v, K) for v, K in fotos if K and na_janela(v)]
    if not fotos:
        return 0
    plan, n = ler(), 0
    for v, K in fotos:
        mom = momento(v["id"])
        try:
            v = dict(v, fav=favorito(v))
        except Exception as ex:
            print(f"canto limite, favorito: {ex}", flush=True)
        a = avaliar(cfg, v, K, mom, plan)
        if not (a and a["boa"]) and coletor._novas() and cfg.get("canto_limite_alerta", False):
            try:
                avisar_antes(cfg, v, K, mom)
            except Exception as ex:
                print(f"canto limite, aviso antes da odd: {type(ex).__name__} {ex}", flush=True)
        if a and a["boa"]:
            import cantos_movi
            dela = cantos_movi.confirmar(cfg, v["jogo"], sum(v["cantos"]), (a["evento_id"], a["tempo"]))
            if dela is not None:
                a["cantos_movi"] = dela
                if dela < sum(v["cantos"]):        # o nosso último canto pode não existir: só anota e olha de novo na próxima volta
                    a.update(boa=False, motivo_fora="outra fonte conta menos cantos")
                    print(f"canto limite segurado: {a['jogo']} {a['minuto']}' temos {sum(v['cantos']):g} cantos, a outra fonte {dela}", flush=True)
                    if any(x["evento_id"] == a["evento_id"] and x["tempo"] == a["tempo"] for x in plan):
                        a = None                   # já anotada
        if a:
            try:
                a["contexto"] = contexto_jogo(v, a["tempo"])
                if a["acrescimo_estimado"] is not None:
                    a["contexto"].append("sem narração, estimado " + ("5,5+" if a["acrescimo_estimado"] >= EST_BOM else "menos de 5,5"))
            except Exception as ex:  # contexto nunca segura o alerta
                print(f"canto limite, contexto: {ex}", flush=True)
            plan.append(a)
            FILA.append((a, mom))
            n += 1
            print(f"canto limite: {a['jogo']} {a['minuto']}' {a['selecao']} {a['tempo']} @ {a['odd']} EV {a['ev']:.1%} | acréscimo {a['acrescimo']} {a['acrescimo_tipo'] or ''}", flush=True)
    if n:
        _salvar(plan)
    return n


def sem_preco(cfg, v, K, mom):
    """1º tempo, em que o API-Football pode não trazer a linha: (linha, chance, odd mínima agora, {minuto: odd mínima depois}) ou None.
    Mesmos critérios do canto limite; muda só que a odd quem confere é a pessoa."""
    t = PERIODO.get(v.get("per"))
    if t != "1T" or not na_janela(v) or not LER_DE[t] <= v["min"] <= LER_ATE[t] or tem_linha(v, K):
        return None
    if not v.get("cantos") or None in v["cantos"] or any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return None
    acr = acrescimo(v, t)
    if not acr or acr[0] < (cfg.get("canto_limite_acrescimo_min") or ACR_BOM)[t]:
        return None
    minima = lambda m: max(cfg.get("cantos_odd_minima", 1.57), (1 + cfg.get("canto_limite_ev_minimo", 0.05)) / chance(dict(v, min=m), t, mom)[0])
    agora = minima(v["min"])
    if agora > cfg.get("odd_maxima", 3.5):
        return None
    return sum(v["cantos"]) + 0.5, chance(v, t, mom)[0], agora, {m: minima(m) for m in range(v["min"] + 1, LER_ATE[t] + 1)}


def alertas_sem_preco(cfg, fotos, momento):
    """Envia os cantos do 1º tempo sem odd (sem_preco.py). Devolve quantos saíram."""
    import bot
    import sem_preco as sp
    n = 0
    for v, K in fotos:
        try:
            ident = f"k{v['id']}"
            if sp.ja(ident, "escanteios_1t") or any(x["evento_id"] == ident and x["tempo"] == "1T" and x.get("boa") for x in ler()):
                continue
            v = dict(v, fav=favorito(v))
            r = sem_preco(cfg, v, K, momento(v["id"]))
            if not r:
                continue
            linha, p, minima, depois = r
            casa, fora = v["jogo"].split(" x ", 1)
            gc, gf = v["placar"]
            reg = {"inicio": v["inicio"], "esporte": "Futebol", "liga": v["liga"], "sport_key": SPORT.get(v["liga"], ""), "evento_id": ident, "jogo": v["jogo"], "casa_time": casa,
                   "fora_time": fora, "tipo": "Canto limite", "mercado": "escanteios_1t", "selecao": f"Over {linha:g}", "prob": round(p, 3), "odd_minima": round(minima, 2),
                   "minuto": v["min"], "placar_alerta": f"{gc} x {gf}", "acrescimo": acrescimo(v, "1T")[0]}
            txt = f"⏱️ acréscimo previsto: {reg['acrescimo']:.0f} min; {linha - .5:g} cantos até agora; chance {p:.0%}"
            msg = [("", False), (f"🔴 🚩 Canto limite, SEM PREÇO · {bot.com_bandeira(v['liga'], SPORT.get(v['liga']))}", True), (f"{casa} {gc}x{gf} {fora} · {v['min']}'", False),
                   (f"➡️ Over {linha:g} cantos no 1º tempo: entre só com odd {minima:.2f} ou maior", True)]
            if depois:
                msg.append(("Se demorar, a odd precisa ser maior: " + ", ".join(f"{m}' {o:.2f}" for m, o in depois.items()), False))
            msg += [("Se sair canto antes de você entrar, não entre", False), (f"📌 {txt}", False)]
            n += sp.enviar(cfg, reg, msg)
        except Exception as ex:
            print(f"canto sem preço: {type(ex).__name__} {ex}", flush=True)
    return n


def avisar_antes(cfg, v, K, mom):
    """Aviso ANTES de a odd chegar (29/12/2026, igual ao do over limite): acréscimo longo previsto e a odd a até 6% da mínima, nunca no último
    minuto. Sai a odd mínima agora e nos próximos minutos; não é aposta. FILTRO (pedido do usuário, 29/12/2026: "coloque um filtro também"), medido em 739 jogos
    da Unibet e 663 da bet365 (backtest/cantos_filtro_aviso.py): com 12% eram 146 e 106 avisos e a odd chegava em 23% e 33%; com 6% e sem o último minuto, 79 e
    49, e chega em 35% e 47%. Nada se perde: quando a odd chega, o alerta de verdade sai com ou sem aviso. Um por jogo e tempo, em sem_preco.py. Devolve True se saiu."""
    import bot
    import sem_preco as sp
    t = PERIODO.get(v.get("per"))
    if not cfg.get("canto_limite_aviso", True) or t != na_janela(v) or not t or not LER_DE[t] <= v["min"] < LER_ATE[t] or not tem_linha(v, K):
        return False
    if any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return False
    ident, merc, acr = f"k{v['id']}", "escanteios_1t" if t == "1T" else "escanteios", acrescimo(v, t)
    if not acr or acr[0] < (cfg.get("canto_limite_acrescimo_min") or ACR_BOM)[t] or any(x["evento_id"] == ident and x["tempo"] == t and x.get("boa") for x in ler()):
        return False
    linha = sum(v["cantos"]) + 0.5
    lida = K[merc][linha]["Over"]
    minima = lambda m: max(cfg.get("cantos_odd_minima", 1.57), (1 + cfg.get("canto_limite_ev_minimo", 0.05)) / chance(dict(v, min=m), t, mom)[0])
    agora, (p, motivo) = minima(v["min"]), chance(v, t, mom)
    if not agora * (1 - cfg.get("canto_limite_folga", 0.06)) <= lida < agora or agora > cfg.get("odd_maxima", 3.5) or sp.ja(ident, merc):
        return False
    casa, fora = v["jogo"].split(" x ", 1)
    gc, gf = v["placar"]
    desde = datetime.now(timezone.utc) - timedelta(minutes=45)
    abertos = sum((x.get("tipo") == "Over limite" or bool(x.get("aviso_canto"))) and x["resultado"] == "pendente" and datetime.fromisoformat(x["detectada"]) >= desde for x in sp.ler())
    cheio, pct = abertos >= cfg.get("janela_max_abertas", 4), cfg.get("sem_pinnacle_aposta_pct", 0.005)
    reg = {"inicio": v["inicio"], "esporte": "Futebol", "liga": v["liga"], "sport_key": SPORT.get(v["liga"], ""), "evento_id": ident, "jogo": v["jogo"], "casa_time": casa,
           "fora_time": fora, "tipo": "Canto limite", "mercado": merc, "selecao": f"Over {linha:g}", "prob": round(p, 3), "odd_minima": round(agora, 2), "odd_lida": lida,
           "minuto": v["min"], "placar_alerta": f"{gc} x {gf}", "acrescimo": acr[0], "aviso_canto": True, "capital_cheio": cheio}
    import prioridade
    camp = prioridade.campeonato_canto(reg)
    msg = [("", False), (f"🚩 Canto limite do {'1º' if t == '1T' else '2º'} tempo · {bot.com_bandeira(v['liga'], reg['sport_key'])}", True), (f"{casa} {gc}x{gf} {fora} · {v['min']}'", False),
           (f"➡️ Over {linha:g} cantos {'no 1º tempo' if t == '1T' else 'no jogo'}: entre só com odd {agora:.2f} ou maior", True)]
    depois = {m: minima(m) for m in range(v["min"] + 1, LER_ATE[t] + 1)}
    if depois:
        msg.append(("Se demorar, a odd precisa ser: " + ", ".join(f"{m}' {o:.2f}" for m, o in depois.items()), False))
    msg += [(f"🧮 Nossa chance: {p:.0%} (odd justa {1 / p:.2f}). Odd lida agora: {lida:.2f}", False),
            (f"📌 acréscimo previsto: {acr[0]:.0f} min; {linha - .5:g} cantos até agora" + ("; quem perde por 1 pressiona" if motivo.startswith("quem") else ""), False)]
    if camp:
        reg["campeonato_canto"] = camp
        msg.append((f"🔥 Campeonato de muitos cantos nesta faixa ({camp}º da lista)", False))
    msg += [(f"🔒 Já são {abertos} avisos abertos: só acompanhe este, sem pôr mais capital" if cheio
             else f"💰 Se a odd chegar: no máximo {cfg['banca'] * pct / cfg.get('unidade', 100):.2g} un = R$ {cfg['banca'] * pct:.0f}", False),
            ("⚠️ Abaixo da odd mínima, não entre: é aviso, não é aposta recomendada. Se sair canto antes, também não", False)]
    return bool(sp.enviar(cfg, reg, msg, push=3))


def alertas(cfg, msg):
    """[(linha da planilha ao vivo, mensagem)] das entradas desta volta. Stake: 1/4 de Kelly até canto_limite_aposta_maxima_pct
    (metade do teto dos outros ao vivo: a chance vem de modelo próprio, sem o preço da Pinnacle para confirmar)."""
    itens, out = FILA[:], []
    FILA.clear()
    if not cfg.get("canto_limite_alerta", False):
        return out
    cfg = dict(cfg, aovivo_ev_minimo=cfg.get("canto_limite_ev_minimo", 0.05),
               aovivo_aposta_maxima_pct=cfg.get("canto_limite_aposta_maxima_pct", 0.01))
    for a, _ in itens:
        if not a["boa"]:
            continue  # só anotada: acréscimo curto ou desconhecido
        frac = min(a["ev"] / (a["odd"] - 1) * cfg["fracao_kelly"], cfg["aovivo_aposta_maxima_pct"])
        gc, gf = a["placar_alerta"].split(" x ")
        acr = f"⏱️ acréscimo {a['acrescimo_tipo']}: {a['acrescimo']:.0f} min"
        extra = "; quem perde por 1 pressiona" if a["motivo"].startswith("quem") else ""
        txt = f"{acr}; {a['linha'] - 0.5:g} cantos até agora{extra}; chance {a['prob']:.0%}" + (f"; {', '.join(a['contexto'])}" if a.get("contexto") else "")
        if a.get("ev_alto"):
            txt += "; ⚠️ valor muito alto: confira a linha e a odd na casa antes de entrar"
        sel = f"{a['selecao']} cantos " + ("no 1º tempo" if a["tempo"] == "1T" else "no jogo")
        linha = {k: a[k] for k in ("detectada", "inicio", "esporte", "liga", "sport_key", "evento_id", "jogo", "casa_time", "fora_time",
                                   "selecao", "odd", "odd_justa", "ev", "minuto", "placar_alerta")}
        linha.update(tipo="Canto limite", mercado="escanteios_1t" if a["tempo"] == "1T" else "escanteios", casa=coletor.casa_ao_vivo(),
                     stake=round(cfg["banca"] * frac, 2), stake_pct=round(frac, 4), idade_justa=None, momento=txt, placar="",
                     resultado="pendente", lucro=0.0, lucro_unidade=0.0)
        if a.get("odd_origem"):                       # a mensagem não diz (pedido do usuário); a planilha guarda, para o lucro ser conferido à parte
            linha.update(odd_origem=a["odd_origem"], odd_lida=a.get("odd_lida"))
        if a.get("ev_alto"):
            linha["ev_alto"] = True                   # para conferir o lucro destas à parte
        if a["motivo"].startswith("quem"):
            linha["contexto_canto"] = 1
        if coletor._novas():
            linha["canto_novo"] = True
            if not out:
                import aovivo
                import revisao
                k = revisao.rever(aovivo._ler(aovivo.PLAN_AV, []), "canto_novo", "Canto limite", cfg.get("canto_limite_rever", 100))
                if k:
                    linha["canto_novo_revisto"] = k
        out.append((linha, msg(cfg, "🚩 Canto limite", a["liga"], a["casa_time"], gc, gf, a["fora_time"], a["minuto"], sel, a["odd"],
                               a["prob"], a["ev"], txt)))
    return out


def marcar(enviadas):
    """Anota quais entradas viraram alerta de verdade."""
    ids = {(p["evento_id"], p["detectada"]) for p in enviadas}
    if ids:
        plan = ler()
        for p in plan:
            if (p["evento_id"], p["detectada"]) in ids:
                p["alertada"] = True
        _salvar(plan)


def cantos_do_jogo(s):
    """{"1T": n ou None, "FT": n ou None} do resumo da ESPN. O 1º tempo só vale se a narração bater com o total oficial."""
    tot = [next((float(x["displayValue"]) for x in t.get("statistics", []) if x.get("name") == "wonCorners"), None)
           for t in s.get("boxscore", {}).get("teams", [])]
    tot = int(sum(tot)) if len(tot) == 2 and None not in tot else None
    mins = [re.match(r"\d+", (c.get("time") or {}).get("displayValue") or "") for c in s.get("commentary") or []
            if (c.get("text") or "").startswith("Corner,")]
    ok = tot is not None and len(mins) == tot and all(mins)
    ft = tot
    import analista
    if analista.teve_prorrogacao(s):  # o total oficial inclui a prorrogação: conta só até os 90 (com acréscimos)
        ft = sum(int(m[0]) <= 90 for m in mins) if ok else None
    return {"FT": ft, "1T": sum(int(m[0]) <= 45 for m in mins) if ok else None}


def liquidar(agora=None):
    import analista
    plan, agora, n = ler(), agora or datetime.now(timezone.utc), 0
    for p in plan:
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        if p["resultado"] != "pendente" or agora < ini + timedelta(hours=2):
            continue
        total = None
        try:
            liga, eid = analista.espn_evento(p)
            if eid:
                s = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
                if s["header"]["competitions"][0]["status"]["type"].get("completed") is True:
                    total = cantos_do_jogo(s)[p["tempo"]]
        except Exception:
            pass
        if total is None:
            import fotos_cantos
            total = fotos_cantos.cantos_vistos(p["evento_id"], p["tempo"])  # sem narração ou sem ESPN: contagem da Unibet
        if total is not None:
            g = total > p["linha"]
            p.update(cantos=total, resultado="ganhou" if g else "perdeu", lucro_unidade=round(p["odd"] - 1, 3) if g else -1.0)
            n += 1
        elif agora > ini + timedelta(days=2) and not espn.falhando():
            p["resultado"] = "sem placar"
            n += 1
    if n:
        _salvar(plan)
    return n


def resumo():
    plan = ler()
    out = [("", False), ("CANTO LIMITE (todas as entradas, 1 un fixa; as alertadas também contam no ao vivo):", True)]
    if not plan:
        return out + [("  nenhum ainda", False)]
    def txt(ps):
        f = [p for p in ps if p["resultado"] in ("ganhou", "perdeu")]
        if not f:
            return f"{len(ps)} anotada(s), sem resultado"
        v, lu = sum(p["resultado"] == "ganhou" for p in f), sum(p["lucro_unidade"] for p in f)
        return (f"{v}V {len(f) - v}D | {lu:+.2f} un | ROI {lu / len(f) * 100:+.1f}% | acerto {v / len(f):.0%} x previsto "
                f"{sum(p['prob'] for p in f) / len(f):.0%} | {len(ps) - len(f)} sem resultado")
    out.append(("  Tudo: " + txt(plan), False))
    out.append(("  Alertadas: " + txt([p for p in plan if p.get("alertada")]), False))
    out.append(("  Só anotadas (acréscimo curto ou desconhecido, ou EV acima do teto): " + txt([p for p in plan if not p.get("boa")]), False))
    for campo, nomes in (("tempo", {"1T": "1º tempo", "FT": "Fim do jogo"}), ("motivo", {})):
        for k in sorted({p[campo] for p in plan}):
            out.append((f"  {nomes.get(k, k)}: " + txt([p for p in plan if p[campo] == k]), False))
    for k in sorted({c for p in plan for c in p.get("contexto") or []}):
        out.append((f"  Contexto, {k}: " + txt([p for p in plan if k in (p.get("contexto") or [])]), False))
    return out
