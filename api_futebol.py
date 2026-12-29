"""Acesso ao API-Football (v3.football.api-sports.io), fonte do futebol no modelo de 30/12/2026. Só responde com a chave (segredo API_FOOTBALL_KEY).

Cota: a resposta diz quantos pedidos restam no dia; abaixo de RESERVA só passam os essenciais (jogos ao vivo). 429 ou 3 recusas seguidas param tudo
por 10, 20, 40 e até 60 min. A API também recusa com HTTP 200 e o motivo em "errors": conta como recusa. A chave nunca aparece no log."""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

import coletor

API = "https://v3.football.api-sports.io"
NOME = "API-Football"
RESERVA = 400                    # pedidos guardados para os jogos ao vivo do fim do dia
COTA = {"resta": None, "limite": None}
_EST = {"seguidas": 0, "nivel": 0, "ate": 0.0}
_TRAVA = threading.Lock()


def chave():
    return os.environ.get("API_FOOTBALL_KEY", "").strip()


def em_descanso():
    return time.monotonic() < _EST["ate"]


def _mais(campo):
    c = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    c[campo] = c.get(campo, 0) + 1
    return c


def avisar(enviar):
    """Um e-mail ao dono quando ela para e outro quando volta."""
    if em_descanso() and not _EST.get("avisado"):
        enviar("API-Football parou de responder", f"Motivo: {_EST.get('motivo', '?')}. O futebol (ao vivo, pré-jogo e resultados) fica parado até ela voltar.")
        _EST["avisado"] = True
    elif _EST.get("avisado") and not em_descanso() and not _EST["seguidas"]:
        enviar("API-Football voltou", "Futebol normalizado.")
        _EST["avisado"] = False


def _abrir(rota, p):
    req = urllib.request.Request(f"{API}/{rota}?{urllib.parse.urlencode(p)}", headers={"x-apisports-key": chave(), "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r), r.headers


def _recusada(motivo, ja):
    _mais("recusas")["ultima"] = f"{datetime.now(coletor.TZ_BR):%d/%m %H:%M} {motivo}"
    _EST.update(seguidas=_EST["seguidas"] + 1, motivo=motivo)
    if not ja and _EST["seguidas"] < 3:
        return
    espera = min(600 * 2 ** _EST["nivel"], 3600)
    _EST.update(nivel=_EST["nivel"] + 1, seguidas=2, ate=time.monotonic() + espera)
    print(f"PROTEÇÃO: {NOME} recusou ({motivo}); sem consultar por {espera // 60} min", flush=True)


def pegar(rota, essencial=False, **p):
    """Lista "response" inteira (todas as páginas de /odds), ou None (sem chave, em descanso, cota no fim, recusa ou falha)."""
    out, pagina, total = [], 1, 1
    while pagina <= total:
        d = _uma(rota, essencial, dict(p, page=pagina) if pagina > 1 else p)
        if d is None:
            return None            # lista pela metade enganaria quem chama
        out += d.get("response") or []
        total = min(int((d.get("paging") or {}).get("total") or 1), 20)
        pagina += 1
    return out


def _uma(rota, essencial, p):
    with _TRAVA:
        resta = COTA["resta"]
        if not chave() or em_descanso() or (resta is not None and (resta <= 0 or (resta < RESERVA and not essencial and (COTA["limite"] or 0) > 1000))):
            if chave():
                _mais("poupadas")
            return None
    try:
        d, h = _abrir(rota, p)
    except urllib.error.HTTPError as e:
        if e.code in coletor.RECUSAS:
            _recusada(f"HTTP {e.code}", e.code == 429)
        else:
            _mais("falhas")
        return None
    except Exception as e:
        _mais("falhas")
        print(f"{NOME}: {type(e).__name__} em {rota}", flush=True)
        return None
    for k, n in (("resta", "x-ratelimit-requests-remaining"), ("limite", "x-ratelimit-requests-limit")):
        if str(h.get(n) or "").isdigit():
            COTA[k] = int(h.get(n))
    if d.get("errors"):
        e = d["errors"]
        quais = ", ".join(e) if isinstance(e, dict) else "erro"      # só o nome do erro: o texto pode citar a conta
        _recusada(quais, "rateLimit" in quais or "requests" in quais)
        return None
    _EST.update(seguidas=0, nivel=0, ate=0.0)
    _mais("ok")
    coletor.somar("tipos", rota, NOME)
    return d


def ao_vivo(ids):
    """Jogos com placar, lances, estatísticas e escalação: até 20 por pedido."""
    ids, out = list(ids), []
    for i in range(0, len(ids), 20):
        r = pegar("fixtures", True, ids="-".join(map(str, ids[i:i + 20])))
        if r is None:
            return None
        out += r
    return out
