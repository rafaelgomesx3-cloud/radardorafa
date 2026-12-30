"""bet365 pela MoviOdds (moviodds.com), só para CONFIRMAR o alerta da NBA e da EuroLeague ao vivo (usuário, 30/12/2026: "perto do alerta fazer umas 2 consultas da moviodds, pra confirmar o
valor"; o tempo entre elas ficou por minha conta). Plano grátis: 5.000 consultas por mês; uma traz a liga toda. Uso próprio.
EuroLeague ("ainda tem a euroleague"): nome da liga e dos times conferidos em 30/12/2026 nos 5 jogos do dia (APELIDO = o que não batia sozinho).
Os intervalos e o mínimo foram medidos só na NBA.

1ª consulta com o alerta pronto: confirmou, ele sai na hora. Não confirmou, a 2ª é 8 s depois e ele sai de qualquer jeito. Ainda sem confirmar, a 3ª ("3 consultas cabe
no plano grátis") é 12 s depois do ENVIO, para não atrasar o alerta: se a bet365 passou a confirmar, vai um aviso curto. NÃO SEGURA alerta nenhum: diz na mensagem e marca
na planilha (campo "movi"), para medir quem ganha mais. Medido em 270 oportunidades não confirmadas de 29/12: a 2ª confirma 30; com a 3ª aos 20 s, 46.
APOIO ("o the odds api fica no suporte tb"): se a MoviOdds não responde ou não tem o preço, 1 crédito da The Odds API e a mediana das outras casas, sem tocar na reserva
da NBA (nba_creditos.guardar). Sem nada disso, o alerta sai como sempre.
Mínimo de 3% (usuário: "não ficar trocando dinheiro com o mercado"): em 29/12, onde o mercado via 1 a 3%, o mesmo bilhete valia -2 a -4% de 1 a 3 min depois; onde bet365
e outras casas viam 3% ou mais, +4% (só 4 jogos).
A bet365 NÃO se mexe antes das outras casas: aqui ela é um preço fresco (~4 s), não um sinal.
A planilha é pública: guarda só o valor calculado; a linha e as odds da bet365 vão para o repositório privado (fluxo.py)."""
import gzip
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist, median

import analista
import coletor
import fluxo
import odd_propria

NOME, URL, EL = "MoviOdds", "https://moviodds.com/odds?in_play=1&", "basketball_euroleague"
LIGAS = {"basketball_nba": ("league=NBA", "NBA"), EL: ("league=Euroleague", "EuroLeague")}
APELIDO = {"Armani Olimpia Milan": "Milano"}
ESPERA, DEPOIS, PRAZO, VELHA = 8, 12, 5, 60      # segundos: da 1ª à 2ª; da 2ª à 3ª; limite de cada resposta; sem ver o jogo há mais que isso, não vale
# COTA (usuário, 30/12/2026: "não deixa sobrar créditos, não ultrapassando os 5 mil"). O site não diz quando a conta zera nem quanto resta: contamos aqui, em ciclos de 30
# dias desde a criação da chave, com as ~900 da gravação de 29/12. A confirmação dos alertas vem primeiro; a sobra vai para a caça (caca.py), dividida pelos dias que faltam.
ARQ = Path(__file__).resolve().parent / "dados" / "movi_cota.json"
INICIO, JA, DIAS, LIMITE = datetime(2026, 12, 30, tzinfo=timezone.utc), 910, 30, 4900
POR_DIA = 48                         # guardadas por dia para confirmar: ~14 alertas da NBA e 2 da EuroLeague x 3
_EST = {"ate": 0.0}
_COPIA = {}                          # The Odds API: a mesma resposta serve por 20 s
_N = NormalDist()


def _chave():
    return os.environ.get("MOVIODDS_KEY", "").strip()


def _agora():
    return datetime.now(timezone.utc)


def cota():
    """{"ciclo", "gastas", "dia", "caca" (hoje), "pode" (caça de hoje)}. O dia vira às 9h de Brasília, para não cortar a noite ao meio."""
    agora = _agora()
    n = max(0, (agora - INICIO).days // DIAS)
    ini, dia = INICIO + timedelta(days=DIAS * n), f"{agora - timedelta(hours=12):%Y-%m-%d}"
    try:
        c = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    if c.get("ciclo") != f"{ini:%Y-%m-%d}":
        c = {"ciclo": f"{ini:%Y-%m-%d}", "gastas": 0 if n else JA}
    if c.get("dia") != dia:
        faltam = max(1, (ini + timedelta(days=DIAS) - agora).days + 1)
        c.update(dia=dia, caca=0, pode=max(0, (LIMITE - c["gastas"] - POR_DIA * faltam) // faltam))
    return c


def sobra():
    """Dá para gastar mais uma na caça hoje?"""
    c = cota()
    return c["caca"] < c["pode"] and c["gastas"] < LIMITE - POR_DIA


def _contar(caca):
    c = cota()
    c["gastas"] += 1
    c["caca"] += caca
    ARQ.write_text(json.dumps(c), encoding="utf-8")


def _abrir(sk):
    req = urllib.request.Request(URL + LIGAS[sk][0], headers={"X-API-Key": _chave(), "User-Agent": "python", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)


def _ler(sk, caca=False):
    """A resposta, ou None. A chave vai no cabeçalho e nunca aparece no log."""
    if not _chave() or time.monotonic() < _EST["ate"] or cota()["gastas"] >= LIMITE:
        return None
    c = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    _contar(caca)                    # antes de pedir: se o robô cair no meio, sobra conta a mais, nunca a menos
    try:
        d = _abrir(sk)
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


def _mesmo(sk, nosso, deles):
    return bool(analista.casar(APELIDO.get(nosso, nosso), [deles], .6)) if sk == EL else nosso.lower().endswith(_apelido(deles))


def preco(d, casa, fora, merc, sk="basketball_nba"):
    """(linha, odd, odd) da bet365: Over/Under, ou mandante/visitante com a linha do mandante. None sem jogo, sem os dois lados ou suspensa."""
    j = next((m for m in d.get("matches") or [] if m.get("in_play") and _mesmo(sk, casa, m["home"]) and _mesmo(sk, fora, m["away"])), None)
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


def centro(p, linha):
    """O que esta casa espera no fim: soma dos pontos, ou vantagem do mandante."""
    l, a, b = p
    tot, el = linha["mercado"] == "totals", linha["sport_key"] == EL
    tipo = "total" if tot else "hcp"
    # chance_basquete soma MAIS_EL, que corrige a NOSSA projeção: num preço de mercado, tira antes
    return (l if tot else -l) - (odd_propria.MAIS_EL[tipo] if el else 0) + odd_propria.margem(tipo, linha["quartos"], el) * _N.inv_cdf((1 / a) / (1 / a + 1 / b))


def valor(centro, linha):
    """Valor da odd do alerta se este for o centro justo."""
    tot, quartos, alvo = linha["mercado"] == "totals", linha["quartos"], float(linha["selecao"].split()[-1])
    tipo, primeiro = "total" if tot else "hcp", linha["selecao"].startswith("Over" if tot else linha["casa_time"])
    n = odd_propria.chance_basquete(tipo, centro, alvo if tot or primeiro else -alvo, quartos, linha["sport_key"] == EL)
    return (n if primeiro else 1 - n) * linha["odd"] - 1


def _olhar(linha, vez):
    """(respondeu?, valor ou None)"""
    d = _ler(linha["sport_key"])
    if d is None:
        return False, None
    p = preco(d, linha["casa_time"], linha["fora_time"], linha["mercado"], linha["sport_key"])
    v = valor(centro(p, linha), linha) if p else None
    fluxo.bet365(linha, vez, p, v)
    return True, None if v is None else round(v, 4)


def _apoio(linha):
    """Valor pela mediana das outras casas na The Odds API (1 crédito), ou None: sem crédito fora da reserva da NBA ou com menos de 3 casas."""
    import el_vivo
    import linhas_nba
    import nba_creditos
    merc, cs = linha["mercado"], {}
    for casa, g in el_vivo.achar(el_vivo._casas(_COPIA.setdefault((linha["sport_key"], merc), {"t": -1e9, "jogos": []}), linha["sport_key"], merc, LIGAS[linha["sport_key"]][1], el_vivo.RESERVA + nba_creditos.guardar()), linha["casa_time"], linha["fora_time"], merc):
        p = linhas_nba._principal(g[merc], *(("over", "under") if merc == "totals" else ("home", "away")))
        marca = casa.split(" (")[0]                  # Unibet e Unibet (Suécia) dão o mesmo preço: um voto só
        if p and marca != linha["casa"]:
            cs[marca] = centro(p, linha)
    return round(valor(median(cs.values()), linha), 4) if len(cs) >= 3 else None


def _vale(cfg, linha):
    return cfg.get("movi_confirma", False) and linha.get("sport_key") in LIGAS and linha.get("mercado") in ("totals", "spreads")


def confirmar(cfg, linha, linhas):
    """A mensagem com o aviso da bet365 (ou das outras casas). Marca linha["movi"]. Um erro aqui nunca segura o alerta."""
    if not _vale(cfg, linha):
        return linhas
    vs, minimo, fonte = [], cfg.get("movi_minimo", .03), "bet365"
    try:
        for vez in (1, 2) if _chave() else ():
            if vez > 1:
                time.sleep(ESPERA)
            respondeu, v = _olhar(linha, vez)
            if not respondeu:
                break
            vs.append(v)
            if v is not None and v >= minimo:
                break
        if not any(v is not None for v in vs) and cfg.get("movi_apoio", False):
            v = _apoio(linha)
            if v is not None:
                vs, fonte = [v], "outras casas"
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}, alerta segue", flush=True)
    bons = [v for v in vs if v is not None]
    if not bons:
        return linhas
    ok, quem = bons[-1] >= minimo, "A bet365" if fonte == "bet365" else "O preço das outras casas"
    linha["movi"] = {"confirma": ok, "fonte": fonte, "valores": vs}
    return [*linhas, (f"✅ {quem} confirma o valor" if ok else f"⚠️ {quem} não confirma o valor", False)]


def terceira(cfg, enviadas):
    """Depois do envio: a 3ª consulta dos alertas que a bet365 não confirmou. Avisa só se ela passou a confirmar."""
    alvo = [p for p in enviadas if _vale(cfg, p) and p.get("movi", {}).get("fonte") == "bet365" and not p["movi"]["confirma"]]
    if not alvo:
        return
    import bot
    try:
        time.sleep(DEPOIS)
        for p in alvo:
            _, v = _olhar(p, 3)
            if v is None:
                continue
            p["movi"]["valores"].append(v)
            p["movi"]["terceira"] = v >= cfg.get("movi_minimo", .03)      # à parte: "confirma" é o que se sabia na hora do alerta
            if p["movi"]["terceira"]:
                bot.enviar(cfg, [("✅ A bet365 agora confirma o valor", True), (f"{p['jogo']}: {p['selecao']}. Entre só se a sua casa ainda pagar {p['odd']:.2f}", False)])
    except Exception as ex:
        print(f"{NOME}, 3ª consulta: {type(ex).__name__}", flush=True)
