"""De onde vêm as estatísticas do futebol ao vivo (pedidos do usuário, 27/12/2026): 1º SportsAPI; 2º as stats da Unibet (não as odds), que já vêm
de graça na lista ao vivo; 3º a ESPN, só em último caso e o mínimo possível. Só jogo das nossas ligas entra aqui (aovivo.checar já filtra).

Botão: "stats_fonte" em config.json. "espn" (padrão) = tudo como antes; "sportsapi" = esta ordem. Sem chave ou com a assinatura vencida, volta à ESPN.

  - leitura vazia: vale a última boa por até stats_validade_seg; nada é consultado a mais;
  - escanteios, placar e expulsão: mandam os da Unibet. A SportsAPI atrás deles por mais de stats_atraso_max_seg = dado parado, em dúvida;
  - chutes ou chutes no gol que diminuem: espera a leitura seguinte com o número anterior; se continuar menor, aceita e marca a dúvida;
  - a ESPN só é lida: (a) para tirar a dúvida quando um alerta depende dela (confirmar), com intervalo e teto por jogo e por dia; (b) com a
    SportsAPI fora do ar ou sem o jogo, em ritmo lento; (c) para o canto limite, no fim
    de cada tempo, e só se a odd da Unibet puder pagar (paradas): só ela traz as paradas do jogo."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import coletor
import gols_fontes
import sportsapi

ARQ = Path(__file__).parent / "dados" / "fonte_stats.json"
_EXEC = ThreadPoolExecutor(8)      # a SportsAPI leva até 5 s por jogo: lê ao lado, sem segurar a volta
JOGOS = {}
_DIAS = {}
_CONTA = {"dia": None, "n": 0}     # consultas à ESPN para tirar dúvida, no dia
FILTRO = "stats em dúvida"
COMPARA = ("chutes_c", "chutes_f", "gol_c", "gol_f")


def ligado(cfg):
    return cfg.get("stats_fonte", "espn") == "sportsapi" and not coletor._novas() and sportsapi.disponivel()


def _mais(campo, n=1):
    g = _DIAS.setdefault(f"{datetime.now(coletor.TZ_BR):%Y-%m-%d}", {})
    g[campo] = g.get(campo, 0) + n


def _jogo(i):
    return JOGOS.setdefault(str(i), {"id": None, "procura": 0.0, "tent": 0, "tarefa": None, "pedido": -1e9, "bom": None, "t_bom": -1e9, "menor": False,
                                     "atras": None, "duvida": -1e9, "espn": -1e9, "n_duvida": 0, "narr": -1e9, "visto": time.monotonic(), "reserva": None, "ler_espn": None, "acr1": None, "sem_narr": False})


def _buscar(j, ev):
    if not j["id"]:
        if time.monotonic() < j["procura"]:
            return None
        j["id"] = sportsapi.achar(ev["homeName"], ev["awayName"], ev["start"])
        if not j["id"]:
            if sportsapi.em_descanso():
                return None
            j["tent"] += 1
            j["procura"] = time.monotonic() + (120 if j["tent"] < 3 else 1800)  # nome ou jogo que ela não tem: não insiste
            return None
    d = sportsapi.pegar(f"/games/{j['id']}/details?sport=football")
    return sportsapi.stats(d), sportsapi.acrescimos(d), time.monotonic()


def _gols(*a):
    try:                                      # medição: nunca pode custar a leitura
        gols_fontes.ver(*a)
    except Exception as ex:
        print(f"gols (medição): {type(ex).__name__} {ex}", flush=True)


def _placa(j, i, minuto, acr, visto):
    """A placa vista pela SportsAPI vale como a da ESPN: fica a que chegar primeiro. O acréscimo dela vem somado: o do fim desconta o do 1º tempo."""
    import canto_limite
    narrados, soma = acr
    if soma is not None and minuto < 80:
        j["acr1"] = soma                       # até aqui só pode ser o do 1º tempo
    placas = canto_limite.NARRACAO.setdefault(i, {"lances": [], "placa": {}})["placa"]
    um = narrados.get("1T") or j["acr1"] or placas.get("1T", (None,))[0]
    t = "1T" if 44 <= minuto <= 50 else "FT" if minuto >= 89 else None
    if not t or t in placas:
        return
    n = narrados.get(t)
    if n is None and soma is not None:
        n = soma if t == "1T" else soma - um if um is not None else None   # sem saber o do 1º tempo, não adivinha
    if n and 0 < n <= 20:
        placas[t] = (min(n, 12), visto)
        _mais("placa vista pela SportsAPI")


def _aceitar(cfg, j, r, uni, agora):
    """Leitura nova da SportsAPI contra a anterior e contra a Unibet."""
    if not r:
        return _mais("leituras vazias")
    _mais("leituras")
    b = j["bom"]
    if b and any(r[k] < b[k] for k in COMPARA):
        if not j["menor"]:
            j["menor"] = True
            return _mais("número voltou atrás: esperou a leitura seguinte")
        j["duvida"] = agora
        _mais("número voltou atrás e ficou: em dúvida")
    j["menor"] = False
    # atraso existe nas duas: só é dúvida se a SportsAPI ficar para trás da Unibet por muito tempo
    pares = [(uni.get(k), r.get(k)) for k in ("cantos_c", "cantos_f", "gols", "verm")]
    if any(u is not None and s is not None and s < u for u, s in pares):
        j["atras"] = j["atras"] or agora
        if agora - j["atras"] > cfg.get("stats_atraso_max_seg", 150):
            j["duvida"] = agora
            _mais("atrás da Unibet por muito tempo: em dúvida")
    else:
        j["atras"] = None
    j.update(bom=r, t_bom=agora)


def paradas(cfg, fotos, plan):
    """Canto limite: só a ESPN traz as paradas do jogo. Lê a ficha na hora da decisão, e só do jogo em que a odd da Unibet pode pagar."""
    import canto_limite
    for v, K in fotos:
        j, agora = JOGOS.get(str(v["id"])), time.monotonic()
        if not j or not j["ler_espn"] or not canto_limite.pode_pagar(cfg, v, K, plan):
            continue
        if agora - j["narr"] < (600 if j["sem_narr"] else cfg.get("stats_narracao_seg", 60)):
            continue                 # liga em que a ESPN só dá o resumo: não insiste
        j["narr"] = agora
        _mais("ESPN: canto limite com odd que pode pagar")
        j["reserva"] = _espn(j, agora)
        j["sem_narr"] = bool(j["reserva"]) and not canto_limite.NARRACAO.get(v["id"], {}).get("lida")


def ler(cfg, e, minuto, uni, ler_espn, parado=False):
    """As estatísticas do jogo no formato de aovivo._espn_stats, ou None. uni: cantos, gols, diferença do placar e vermelhos da Unibet. ler_espn(): a ficha da ESPN."""
    ev, agora = e["event"], time.monotonic()
    i, j = ev["id"], _jogo(ev["id"])
    j["ler_espn"] = ler_espn
    _gols(ev, "unibet", uni.get("gols"), minuto, agora)
    if j["tarefa"] and j["tarefa"].done():
        t, j["tarefa"] = j["tarefa"], None
        r = t.result()
        if r:
            _placa(j, i, minuto, r[1], r[2])
            _gols(ev, "api", (r[0] or {}).get("gols"), minuto, r[2])
        _aceitar(cfg, j, r and r[0], uni, agora)
    passo = cfg.get("stats_passo_seg", 28)
    if parado and minuto == 45 and j["bom"]:  # intervalo: 90 s para a API fechar o 1º tempo; depois nada muda, e consultar seria à toa
        j["meio"] = j.get("meio") or agora
        if agora - j["meio"] > 90:
            passo, j["t_bom"] = 600, agora    # os números seguem valendo (sem isto, a ESPN seria chamada na volta do intervalo)
    if not j["tarefa"] and not sportsapi.em_descanso() and agora - j["pedido"] >= passo:
        j["pedido"] = agora
        j["tarefa"] = _EXEC.submit(_buscar, j, dict(ev))
    if agora - j["t_bom"] <= cfg.get("stats_validade_seg", 180):
        return {k: v for k, v in j["bom"].items() if k not in ("gols", "verm", "cantos_c", "cantos_f")}  # esses são sempre os da Unibet
    fora = sportsapi.em_descanso() or j["tent"] >= 2 or agora - max(j["t_bom"], j["visto"]) > cfg.get("stats_validade_seg", 180)
    if fora and agora - j["espn"] >= cfg.get("stats_reserva_seg", 90):
        _mais("ESPN: SportsAPI fora do ar ou sem o jogo")
        j["reserva"] = _espn(j, agora)
    return j["reserva"] if agora - j["espn"] < 180 else None


def _espn(j, agora):
    j["espn"] = agora
    try:
        return j["ler_espn"]()
    except Exception as ex:
        print(f"ESPN (último caso): {type(ex).__name__}", flush=True)
        return None


def _pode_duvida(cfg, j, agora):
    dia = f"{datetime.now(coletor.TZ_BR):%Y-%m-%d}"
    if _CONTA["dia"] != dia:
        _CONTA.update(dia=dia, n=0)
    return j["n_duvida"] < cfg.get("stats_duvida_max_jogo", 4) and _CONTA["n"] < cfg.get("stats_duvida_max_dia", 60) and agora - j["espn"] >= cfg.get("stats_duvida_seg", 120)


def confirmar(cfg, al, corrigir):
    """Antes do envio: alerta de futebol com as stats em dúvida pergunta à ESPN, uma vez. Bateu (diferença de até 1): sai. Não bateu: segura, corrige
    os números e a próxima volta refaz a conta. Sem resposta da ESPN: segura. Devolve (alertas, segurados)."""
    if not ligado(cfg):
        return al, []
    sai, segura, vistos = [], [], {}
    for p, msg in al:
        i, agora = str(p["evento_id"]).lstrip("k"), time.monotonic()
        j = JOGOS.get(i)
        if p.get("esporte") != "Futebol" or p.get("tipo") == "Canto limite" or not j or agora - j["duvida"] > cfg.get("stats_duvida_dura_seg", 300):
            sai.append((p, msg))
            continue
        if i not in vistos:
            esp = None
            if _pode_duvida(cfg, j, agora):
                j["n_duvida"] += 1
                _CONTA["n"] += 1
                _mais("ESPN: tirar dúvida de um alerta")
                esp = _espn(j, agora)
            vistos[i] = bool(esp) and all(abs(esp[k] - j["bom"][k]) <= 1 for k in COMPARA)
            if esp:
                j["duvida"] = -1e9
                if not vistos[i]:
                    j.update(bom={**j["bom"], **esp}, t_bom=agora, menor=False)
                    corrigir(i, esp)
        if vistos[i]:
            sai.append((dict(p, stats_conferidas="ESPN"), msg))
        else:
            _mais("alerta segurado por dúvida nas stats")
            segura.append((p, msg))
    return sai, segura


def gravar():
    if not _DIAS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for dia, g in _DIAS.items():
        for k, n in g.items():
            d.setdefault(dia, {})[k] = d.get(dia, {}).get(k, 0) + n
    ARQ.write_text(json.dumps({k: d[k] for k in sorted(d)[-30:]}, ensure_ascii=False, indent=1), encoding="utf-8")
    _DIAS.clear()


if __name__ == "__main__":
    for dia_, g_ in json.loads(ARQ.read_text(encoding="utf-8")).items() if ARQ.exists() else ():
        print(dia_, *(f"  {k}: {n}" for k, n in sorted(g_.items())), sep="\n")
