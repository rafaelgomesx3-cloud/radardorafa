"""PINNACLE DO PRÉ-JOGO pela PinnRadar (pinnradar.com, chave grátis criada por ele em 01/01/2027: 100 consultas por dia, 20 por minuto). Uma consulta traz o pré-jogo inteiro de um
esporte, com escanteios, e o preço é de agora. Só mede: nenhum alerta, aposta ou odd mínima muda. Sem a chave PINNRADAR_KEY não faz nada.

Por que aqui e não ao vivo (usuário: "administre de forma inteligente"): ao vivo a Pinnapi dá conta (63 de 145 no dia mais cheio até 01/01). O que faltava era preço fresco ANTES do jogo:
(1) FECHAMENTO: o do futebol vinha da API-Football, que relê as odds a cada ~4 h, e o do basquete não existia desde 29/12. Agora, 1 ou 2 consultas por horário de jogo, só com aposta pendente;
(2) NO ALERTA: até 25 min depois de a aposta entrar, a odd justa de agora ao lado da que o alerta usou, para saber quantos alertas do futebol saíram com preço justo velho.
(3) ALERTA DE GOLS AO VIVO (ok do usuário, 02/01/2027, depois de "a pinacle nao pode ser a referencia de gols?"; config "pinn_gols"): logo antes do envio, diz na mensagem se ela confirma o valor.
Só opina: não barra nem muda a aposta. Em 1.349 jogos-casa ela acertou a chance tanto quanto o robô, e exigir o valor dela quase zeraria os alertas (backtest/pinnacle_referencia_gols.py).
O fechamento tem prioridade: a medida (2) para em TETO_ALERTA e a (3) em TETO_VIVO. Resposta velha, recusa ou erro = nada anotado, e a captura de antes continua valendo."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

ARQ = Path(__file__).resolve().parent / "dados" / "pinnradar.json"
URL, PRAZO = "https://pinnradar.com/kit/v1/prematch/fixtures?sport_id=", 8
ESPORTE = {"Futebol": 1, "Basquete": 3}
VIVO, PRAZO_VIVO = "https://pinnradar.com/kit/v1/markets?event_type=live&sport_id=1", 3      # o alerta espera por ela no máximo isto (segundos)
TETO_VIVO, SERVE, VELHA_VIVO = 80, 15, 20 * 1000     # consultas por dia; segundos em que a mesma resposta serve aos alertas da volta; ms
_VIVO = [-1e9, None]                 # (relógio, jogos) da última resposta ao vivo
TETO_FAV = 50                        # o teste silencioso do favorito perdendo só consulta até aqui
TETO, TETO_ALERTA = 95, 60           # consultas por dia (UTC): no total; a partir daqui só o fechamento consulta
JANELA_FECH = 6                      # minutos antes do jogo: o monitor passa a cada 5
JANELA_ALERTA, TENTATIVAS = 25, 2    # minutos depois de a aposta entrar; consultas por aposta
VELHA = 5 * 60 * 1000                # ms: quadro mais velho que isto não serve
GUARDA = 30                          # dias de medidas guardadas
_ATE = [0.0]                         # depois de recusa, não consulta até aqui (relógio monotônico)


def _agora():
    return datetime.now(timezone.utc)


def _hora(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _ler():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    if d.get("dia") != f"{_agora():%Y-%m-%d}":
        d.update(dia=f"{_agora():%Y-%m-%d}", n=0)
    d.setdefault("alertas", {})
    return d


def _gravar(d):
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _abrir(esporte, vivo=False):
    req = urllib.request.Request(VIVO if vivo else f"{URL}{esporte}", headers={"x-portal-apikey": os.environ["PINNRADAR_KEY"].strip(), "User-Agent": "python-client"})
    with urllib.request.urlopen(req, timeout=PRAZO_VIVO if vivo else PRAZO) as r:
        return json.loads(r.read()), r.headers.get("X-Data-Status"), r.headers.get("X-Data-Age-Ms")


def _lados(v, a, b):
    return {a: v[a], b: v[b]} if v.get(a) and v.get(b) else None


def _escada(linhas, chave, a, b):
    return {float(v[chave]): par for v in (linhas or {}).values() if v.get(chave) is not None and (par := _lados(v, a, b))}


def quadro(eventos, em):
    """{liga: {jogo: no formato de coletor.pinnacle}}. Os escanteios vêm como um jogo filho, em outra liga ("... Corners")."""
    ligas, por_id = {}, {}
    for e in eventos:
        if e.get("parent_id") or e.get("event_type") != "prematch":
            continue
        ps = {n: p for n, p in (e.get("periods") or {}).items() if p and p.get("status") == "open"}
        jogo, p1 = ps.get("num_0") or {}, ps.get("num_1") or {}
        resultado = lambda p: {k: v for k, v in (p.get("money_line") or {}).items() if v}
        j = {"casa": e["home"], "fora": e["away"], "inicio": e["starts"], "em": em, "btts": {}, "escanteios": {}, "h2h": resultado(jogo), "h2h_1t": resultado(p1),
             "totals": _escada(jogo.get("totals"), "points", "over", "under"), "spreads": _escada(jogo.get("spreads"), "hdp", "home", "away"),
             "spreads_1t": _escada(p1.get("spreads"), "hdp", "home", "away"), "parciais": {}}
        for p in ps.values():
            n = p.get("number")
            if n and (tot := _escada(p.get("totals"), "points", "over", "under")):
                j["parciais"][n, None] = tot
            for lado, linhas in (p.get("team_totals") or {}).items():
                if tot := _escada(linhas, "points", "over", "under"):
                    j["parciais"][n, lado] = tot
        por_id[e["event_id"]] = ligas.setdefault(e.get("league_id"), {})[e["event_id"]] = j
    for e in eventos:
        p = (e.get("periods") or {}).get("num_0") or {}
        if e.get("parent_id") in por_id and str(e.get("league_name", "")).endswith(" Corners") and p.get("status") == "open":
            por_id[e["parent_id"]]["escanteios"] = _escada(p.get("totals"), "points", "over", "under")
    return ligas


def consultar(esporte, teto, vivo=False):
    """O pré-jogo inteiro do esporte (vivo: a lista dos jogos ao vivo, como ela vem), ou None. A chave vai no cabeçalho e nunca aparece no log. Toda consulta conta na cota, mesmo a que falha."""
    d = _ler()
    if not os.environ.get("PINNRADAR_KEY", "").strip() or d["n"] >= teto or time.monotonic() < _ATE[0]:
        return None
    d["n"] += 1
    _gravar(d)
    try:
        r, estado, idade = _abrir(ESPORTE[esporte], vivo=True) if vivo else _abrir(ESPORTE[esporte])
        idade = int(idade)                  # sem a idade não dá para provar que é fresco: cai no erro
        if estado != "fresh" or idade > (VELHA_VIVO if vivo else VELHA):
            print(f"PinnRadar: quadro velho ({estado}, {idade} ms)", flush=True)
            return None
        if vivo:
            return [e for e in r["events"] if e.get("event_type") == "live" and not e.get("special")]
        return quadro(r["events"], (_agora() - timedelta(milliseconds=idade)).isoformat(timespec="seconds"))
    except urllib.error.HTTPError as ex:
        _ATE[0] = time.monotonic() + (3600 if ex.code in (401, 403, 429) else 600)
        print(f"PinnRadar: HTTP {ex.code}", flush=True)
    except Exception as ex:
        print(f"PinnRadar: {type(ex).__name__}", flush=True)
    return None


def _medir(apostas, teto):
    """Odd justa de agora de cada aposta, com 1 consulta por esporte."""
    out = {}
    for esp in ESPORTE:
        ps = [p for p in apostas if p.get("esporte") == esp]
        if ps and (q := consultar(esp, teto)) is not None:
            out.update(coletor.fechamento(ps, lambda liga, q=q: q.get(liga, {})))
    return out


def fechamento(pendentes, agora):
    """As apostas pendentes que começam em até JANELA_FECH minutos, no formato de coletor.fechamento."""
    return _medir([p for p in pendentes if timedelta(0) < _hora(p["inicio"]) - agora <= timedelta(minutes=JANELA_FECH)], TETO)


def no_alerta(pendentes, agora):
    """Anota a odd justa de agora das apostas que acabaram de entrar. Devolve quantas mediu."""
    import bot
    d = _ler()
    novas = []
    for p in pendentes:
        if not p.get("registrada") or p["mercado"] not in coletor.MERCADOS_FECH or _hora(p["inicio"]) <= agora:
            continue
        a = d["alertas"].get(bot.chave_fech(p)) or {}
        feito = a.get("registrada") == p["registrada"] and ("justa_agora" in a or a.get("vezes", 0) >= TENTATIVAS)
        if not feito and timedelta(0) <= agora - _hora(p["registrada"]) <= timedelta(minutes=JANELA_ALERTA):
            novas.append(p)
    if not novas or not os.environ.get("PINNRADAR_KEY", "").strip() or d["n"] >= TETO_ALERTA or time.monotonic() < _ATE[0]:
        return 0
    med, d = _medir(novas, TETO_ALERTA), _ler()
    for p in novas:
        ch = bot.chave_fech(p)
        a = d["alertas"].get(ch) or {}
        a = {"registrada": p["registrada"], "vezes": (a.get("vezes", 0) if a.get("registrada") == p["registrada"] else 0) + 1, "odd": p["odd"], "justa_alerta": p.get("odd_justa")}
        if m := med.get(ch):
            a.update(justa_agora=m["odd_justa"], ev_agora=round(m["prob"] * p["odd"] - 1, 4), min=round((agora - _hora(p["registrada"])).total_seconds() / 60), estimado="linha_ref" in m)
        d["alertas"][ch] = a
    corte = (agora - timedelta(days=GUARDA)).isoformat()
    d["alertas"] = {k: v for k, v in d["alertas"].items() if v["registrada"] >= corte}
    _gravar(d)
    return sum(bot.chave_fech(p) in med for p in novas)


def _jogo_vivo(linha, jogos):
    """O período (1º tempo ou jogo inteiro) deste jogo na Pinnacle ao vivo, com o placar conferido, ou o motivo de não servir."""
    from analista import casar
    perto = lambda e: abs((_hora(e["starts"]) - _hora(linha["inicio"])).total_seconds()) <= 5400
    # os escanteios e cartões vêm como jogos à parte, com o nome do time seguido de "(Corners)" ou "(Bookings)"
    achou = [e for e in jogos if "(" not in e["home"] + e["away"] and perto(e) and casar(linha["casa_time"], [e["home"]], .6) and casar(linha["fora_time"], [e["away"]], .6)]
    if len(achou) != 1:
        return "sem o jogo" if not achou else "jogo em dúvida"
    ps = achou[0].get("periods") or {}
    p = ps.get("num_1" if linha["mercado"] == "gols_1t" else "num_0") or {}
    est = achou[0].get("state") or {}
    placar = [(est.get(x) or {}).get("score") for x in ("home", "away")]
    if f"{placar[0]} x {placar[1]}" != linha.get("placar_alerta"):
        return "placar diferente"            # um dos dois está atrasado: a comparação enganaria
    if p.get("status") != "open":
        return "mercado fechado"
    return p


def _gols_vivo(linha, jogos):
    """(odd do Over, odd do Under) da Pinnacle para este alerta de gols, ou o motivo de não servir."""
    p = _jogo_vivo(linha, jogos)
    return p if isinstance(p, str) else next(((v["over"], v["under"]) for v in (p.get("totals") or {}).values() if v.get("points") == float(linha["selecao"].split()[-1]) and v.get("over") and v.get("under")), "sem a linha")


def resultado_vivo(linha):
    """{"home", "draw", "away"}: chance de cada resultado pela Pinnacle ao vivo, ou o motivo de não servir (teste silencioso do favorito perdendo, 02/01/2027).
    Para em TETO_FAV: o resto do dia fica para o fechamento e para os alertas de gols. A resposta serve às duas medidas por SERVE segundos."""
    if time.monotonic() - _VIVO[0] > SERVE:
        _VIVO[1] = consultar("Futebol", TETO_FAV, vivo=True)
        _VIVO[0] = time.monotonic() if _VIVO[1] is not None else -1e9      # no teto do teste, o alerta de gols ainda pode consultar
    if _VIVO[1] is None:
        return "sem resposta"
    p = _jogo_vivo(linha, _VIVO[1])
    if isinstance(p, str):
        return p
    o = {k: (p.get("money_line") or {}).get(k) for k in ("home", "draw", "away")}
    return coletor._shin(o) if all(o.values()) else "sem a linha"


def confirma_gols(cfg, linha, linhas):
    """A mensagem do alerta de gols ao vivo com a opinião da Pinnacle no fim; sem resposta útil, a mesma de antes. Anota em linha["pinn_vivo"] para medir confirmados x negados."""
    if not cfg.get("pinn_gols", False) or linha.get("esporte") != "Futebol" or linha.get("mercado") not in ("totals", "gols_1t") or not linha["selecao"].startswith("Over ") or not linha.get("odd"):
        return linhas
    try:
        if time.monotonic() - _VIVO[0] > SERVE:
            _VIVO[1] = consultar("Futebol", TETO_VIVO, vivo=True)
            _VIVO[0] = time.monotonic()
        v = _gols_vivo(linha, _VIVO[1]) if _VIVO[1] is not None else "sem resposta"
        if isinstance(v, str):
            linha["pinn_vivo"] = {"motivo": v}
            return linhas
        p = coletor._shin({"Over": v[0], "Under": v[1]})["Over"]
        ev = p * linha["odd"] - 1
        linha["pinn_vivo"] = {"confirma": ev >= 0, "ev": round(ev, 4), "justa": round(1 / p, 3), "over": v[0], "under": v[1]}
        fica = [x for x in linhas if "Sem a Pinnacle: ela não confirmou" not in x[0]]     # aviso antigo, de quando não havia preço dela ao vivo
        return fica + [(f"{'✅ A Pinnacle confirma' if ev >= 0 else '⚠️ A Pinnacle não confirma'} o valor (odd justa dela {1 / p:.2f})", False)]
    except Exception as ex:                   # a opinião nunca segura o alerta
        print(f"PinnRadar, alerta de gols: {type(ex).__name__}", flush=True)
        return linhas
