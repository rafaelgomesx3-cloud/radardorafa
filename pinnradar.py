"""PINNACLE DO PRÉ-JOGO pela PinnRadar (pinnradar.com, chave grátis criada por ele em 01/01/2027: 100 consultas por dia, 20 por minuto). Uma consulta traz o pré-jogo inteiro de um
esporte, com escanteios, e o preço é de agora. Só mede: nenhum alerta, aposta ou odd mínima muda. Sem a chave PINNRADAR_KEY não faz nada.

Por que aqui e não ao vivo (usuário: "administre de forma inteligente"): ao vivo a Pinnapi dá conta (63 de 145 no dia mais cheio até 01/01). O que faltava era preço fresco ANTES do jogo:
(1) FECHAMENTO: o do futebol vinha da API-Football, que relê as odds a cada ~4 h, e o do basquete não existia desde 29/12. Agora, 1 ou 2 consultas por horário de jogo, só com aposta pendente;
(2) NO ALERTA: até 25 min depois de a aposta entrar, a odd justa de agora ao lado da que o alerta usou, para saber quantos alertas do futebol saíram com preço justo velho.
O fechamento tem prioridade: a medida (2) para em TETO_ALERTA. Resposta velha, recusa ou erro = nada anotado, e a captura de antes continua valendo."""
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


def _abrir(esporte):
    req = urllib.request.Request(f"{URL}{esporte}", headers={"x-portal-apikey": os.environ["PINNRADAR_KEY"].strip(), "User-Agent": "python-client"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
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


def consultar(esporte, teto):
    """O pré-jogo inteiro do esporte, ou None. A chave vai no cabeçalho e nunca aparece no log. Toda consulta conta na cota, mesmo a que falha."""
    d = _ler()
    if not os.environ.get("PINNRADAR_KEY", "").strip() or d["n"] >= teto or time.monotonic() < _ATE[0]:
        return None
    d["n"] += 1
    _gravar(d)
    try:
        r, estado, idade = _abrir(ESPORTE[esporte])
        idade = int(idade)                  # sem a idade não dá para provar que é fresco: cai no erro
        if estado != "fresh" or idade > VELHA:
            print(f"PinnRadar: quadro velho ({estado}, {idade} ms)", flush=True)
            return None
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
