"""bet365 pela MoviOdds (moviodds.com), só para CONFIRMAR o alerta da NBA ao vivo (usuário, 30/12/2026: "perto do alerta fazer umas 2 consultas da moviodds, pra confirmar o
valor"; o tempo entre elas ficou por minha conta). Plano grátis: 5.000 consultas por mês; uma traz a NBA toda. Uso próprio.

1ª consulta com o alerta pronto: confirmou, ele sai na hora. Não confirmou, a 2ª é ESPERA segundos depois. NÃO SEGURA alerta nenhum: só diz na mensagem e marca na
planilha (campo "movi"), para medir quem ganha mais. Sem chave, sem jogo na lista ou com falha, o alerta sai como sempre.
ESPERA = 8 s, medido em 380 oportunidades de 29/12: depois de 8 s a 2ª confirma 30 de 270; esperar 32 s dá as mesmas 30 e a odd envelhece.
A bet365 NÃO se mexe antes das outras casas: aqui ela é um preço fresco (~4 s), não um sinal.
A planilha é pública: guarda só o valor calculado; a linha e as odds da bet365 vão para o repositório privado (fluxo.py)."""
import gzip
import json
import os
import time
import urllib.request
from datetime import datetime, timezone
from statistics import NormalDist

import coletor
import fluxo
import odd_propria

NOME, URL = "MoviOdds", "https://moviodds.com/odds?league=NBA&in_play=1&stats=1"
ESPERA, PRAZO, VELHA = 8, 5, 60      # segundos: entre as duas; limite de cada resposta; sem ver o jogo há mais que isso, não vale
TETO = 40                            # consultas por turno do monitor (4 turnos por dia x 31 dias < 5.000)
_EST = {"feitas": 0, "ate": 0.0}
_N = NormalDist()


def _chave():
    return os.environ.get("MOVIODDS_KEY", "").strip()


def _abrir():
    req = urllib.request.Request(URL, headers={"X-API-Key": _chave(), "User-Agent": "python", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)


def _ler():
    """A resposta, ou None. A chave vai no cabeçalho e nunca aparece no log."""
    if not _chave() or _EST["feitas"] >= TETO or time.monotonic() < _EST["ate"]:
        return None
    c = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    _EST["feitas"] += 1
    try:
        d = _abrir()
        c["ok"] += 1
        return d if isinstance(d, dict) else None
    except Exception as e:
        cod = getattr(e, "code", None)
        recusa = cod in (401, 403, 429)
        c["recusas" if recusa else "falhas"] += 1
        _EST["ate"] = time.monotonic() + (1800 if recusa else 20)
        print(f"{NOME}: {type(e).__name__} {cod or ''}, alerta segue sem a confirmação", flush=True)
        return None


def _hora(x):
    return datetime.fromisoformat(x[:19] + "+00:00")


def _apelido(nome):
    return nome.split(" ", 1)[-1].strip().lower()        # "POR Trail Blazers" -> "trail blazers"


def preco(d, casa, fora, merc):
    """(linha, odd, odd) da bet365: Over/Under, ou mandante/visitante com a linha do mandante. None sem jogo, sem os dois lados ou suspensa."""
    j = next((m for m in d.get("matches") or [] if m.get("in_play") and casa.lower().endswith(_apelido(m["home"])) and fora.lower().endswith(_apelido(m["away"]))), None)
    if not j or not j.get("last_live_seen") or not d.get("server_time") or (_hora(d["server_time"]) - _hora(j["last_live_seen"])).total_seconds() > VELHA:
        return None
    tot, lados = merc == "totals", {}
    for q in j.get("quotes") or []:
        if q.get("group_id") != "112" or q.get("line") != ("Total" if tot else "Line") or q.get("suspended") or q.get("handicap") is None or not q.get("odds_dec"):
            continue
        lados["a" if q["side"] == ("Over" if tot else j["home"]) else "b"] = float(q["handicap"]), float(q["odds_dec"])
    if set(lados) != {"a", "b"}:
        return None
    (la, a), (lb, b) = lados["a"], lados["b"]
    return (la, a, b) if la == (lb if tot else -lb) and 1 < 1 / a + 1 / b < 1.2 else None


def valor(p, linha):
    """Valor da odd do alerta se o preço da bet365, sem a margem, for o justo."""
    l, a, b = p
    tot, quartos, alvo = linha["mercado"] == "totals", linha["quartos"], float(linha["selecao"].split()[-1])
    tipo = "total" if tot else "hcp"
    z = odd_propria.margem(tipo, quartos) * _N.inv_cdf((1 / a) / (1 / a + 1 / b))
    centro, primeiro = (l if tot else -l) + z, linha["selecao"].startswith("Over" if tot else linha["casa_time"])
    n = odd_propria.chance_basquete(tipo, centro, alvo if tot or primeiro else -alvo, quartos)
    return (n if primeiro else 1 - n) * linha["odd"] - 1


def confirmar(cfg, linha, linhas):
    """A mensagem com o aviso da bet365. Marca linha["movi"]. Um erro aqui nunca segura o alerta."""
    if not cfg.get("movi_confirma", False) or linha.get("sport_key") != "basketball_nba" or linha.get("mercado") not in ("totals", "spreads") or not _chave():
        return linhas
    vs, minimo = [], cfg.get("movi_minimo", .01)
    try:
        for vez in range(2):
            if vez:
                time.sleep(ESPERA)
            d = _ler()
            if d is None:
                break
            p = preco(d, linha["casa_time"], linha["fora_time"], linha["mercado"])
            v = valor(p, linha) if p else None
            vs.append(None if v is None else round(v, 4))
            fluxo.bet365(linha, vez + 1, p, v)
            if v is not None and v >= minimo:
                break
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}, alerta segue", flush=True)
    bons = [v for v in vs if v is not None]
    if not vs:
        return linhas
    ok = bons[-1] >= minimo if bons else None
    linha["movi"] = {"confirma": ok, "valores": vs}
    if ok is None:
        return linhas
    return [*linhas, ("✅ bet365 confirma o valor" if ok else "⚠️ A bet365 não confirma o valor (2 consultas)", False)]
