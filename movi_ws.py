"""LIGAÇÃO DIRETA com a bet365 pela MoviOdds (WebSocket; plano Lite ou maior), usuário, 30/12/2026: "não dá pra gente ficar nesse atraso de envio de odds", "o segredo tá no cálculo da
odd justa sincronizado com o moviodds". LIGADA em 31/12/2026 com o Lite dele ("coloca logo pra rodar"); config "movi_direto". Só UMA conexão por vez: gravar no PC derruba a do robô.
O preço chega sozinho quando muda e fica na memória com o placar e o relógio do mesmo jogo: a odd justa e a odd da casa saem da mesma leitura, sem gastar a cota de consultas.
resposta(sk) devolve o MESMO formato da consulta comum (movi._ler); caiu, atrasou ou veio incompleta = None, e o robô segue pela consulta comum.
Mensagens: moviodds.com/doc. Formato conferido com 4 jogos da NBA em 31/12/2026 (Lite).
Os preços não trazem o nome dos times: uma consulta comum liga o número do jogo aos nomes. O preço da bet365 nunca vai para o log, que é público."""
import json
import threading
import time
from datetime import datetime, timezone

import fluxo

URL, GRUPO = "wss://moviodds.com/ws", "112"         # 112 = linha principal com o jogo rolando
LIGAS = {"basketball_nba": "NBA", "basketball_euroleague": "Euroleague"}
MUDA, NOMES_CADA, LIMITE_CALADO = 35, 120, 45       # s: idade máxima da última leitura de um jogo; entre consultas de nomes; sem mensagem nenhuma = ligação morta
RECUA = (3, 6, 12, 24, 30)                          # espera entre tentativas, como pede a documentação
_MUDOU = threading.Event()                          # preço novo que pode virar alerta: vale refazer a conta já
_J, _NOMES, _TR = {}, {}, threading.RLock()         # jogo -> preços e placar; jogo -> (liga, mandante, visitante)
_EST = {"fio": None, "ouviu": -1e9, "nomes": {}, "parar": False, "recusada": False}


def _hora(x):
    return datetime.fromisoformat(x[:19] + "+00:00")


def _agora():
    return datetime.now(timezone.utc)


def tratar(m):
    """Uma mensagem do servidor. snapshot troca tudo; delta só o que trouxe; remove tira."""
    with _TR:
        _EST["ouviu"] = time.monotonic()
        tipo, f = m.get("type"), str(m.get("fixture") or "")
        if tipo == "polled":
            for i, g in (m.get("groups") or {}).items():       # a hora do MERCADO; a do jogo ("fixtures") anda mesmo sem reler o preço
                if str(i) in _J and g.get(GRUPO):
                    _J[str(i)]["visto"] = g[GRUPO]
            return
        if tipo in ("lagged", "resync"):            # perdeu mensagens: nada vale até a foto nova de cada jogo
            for j in _J.values():
                j.update(visto=None, foto=False)
            return
        if not f:
            return
        chave = lambda q: (str(q.get("group_id")), str(q.get("market_id") or ""), str(q.get("sel_id")))
        if tipo == "remove":
            if not m.get("quotes"):
                _J.pop(f, None)
            for q in m.get("quotes") or []:
                _J.get(f, {"q": {}})["q"].pop(chave(q), None)
            return
        if tipo not in ("snapshot", "delta", "stats"):
            return
        if tipo == "delta" and f not in _J:         # sem a foto inteira, um pedaço não serve
            return
        j = _J.setdefault(f, {"q": {}, "visto": None, "st": None, "foto": False})
        if tipo == "stats":
            j["st"] = m.get("stats")
            return
        if tipo == "snapshot":
            j.update(q={}, foto=True)
        j["q"].update({chave(q): q for q in m.get("quotes") or []})
        h = m.get("server_time") if tipo == "delta" else (m.get("group_status") or {}).get(GRUPO, {}).get("polled_at")
        j["visto"] = h or j["visto"]
        c = (j["st"] or {}).get("clock")
        if tipo == "delta" and any((q.get("line") == "Total" or q.get("line") == "Line" and c and not c.get("ticking")) and not q.get("suspended") for q in m.get("quotes") or []):
            _MUDOU.set()


def dormir(seg, minimo=5):
    """A espera entre duas voltas do monitor. Acorda antes se a bet365 mudar o total, ou o handicap com o relógio parado (config "nba_relogio_parado").
    O total acorda sempre: com o preço da bet365 ele não espera o relógio (config "nba_total365_correndo"). Nunca menos que `minimo`; sem a ligação direta, a espera de sempre. Devolve se acordou antes."""
    if seg <= minimo or not viva():
        time.sleep(seg)
        return False
    time.sleep(minimo)
    antes = _MUDOU.wait(seg - minimo)
    _MUDOU.clear()
    return antes


def _relogio(c):
    """O relógio da estatística no formato da consulta comum: quanto falta no quarto e em que hora isso valia."""
    if not c:
        return None
    m, s = c.get("ref_minute", c.get("minute")), c.get("ref_second", c.get("second"))
    if m is None or s is None or c.get("counts_down") is False:
        return None
    return {"min": m, "sec": s, "ticking": bool(c.get("ticking")), "ref": c.get("ref")}


def _nomear(sk, falta):
    """Nome dos times dos jogos novos: gasta uma consulta comum, no máximo uma a cada NOMES_CADA segundos. Jogo que não apareceu (é de outra liga) só é procurado de novo 10 min depois."""
    hora, vistos = _EST["nomes"].get(sk, (-1e9, set()))
    if time.monotonic() - hora < (600 if falta <= vistos else NOMES_CADA):
        return
    _EST["nomes"][sk] = time.monotonic(), falta
    import movi
    d = movi._ler(sk, direto=False)
    with _TR:
        for m in (d or {}).get("matches") or []:
            _NOMES[str(m.get("id"))] = sk, m["home"], m["away"]


def viva():
    return _EST["fio"] is not None and time.monotonic() - _EST["ouviu"] < LIMITE_CALADO


def resposta(sk):
    """{"server_time", "matches"} como em movi._ler, ou None (desligada, muda ou sem jogo legível)."""
    if not viva():
        return None
    with _TR:
        falta = {f for f in _J if f not in _NOMES}
    if falta:
        _nomear(sk, falta)
    agora, ms = _agora(), []
    with _TR:
        for f, j in _J.items():
            liga, casa, fora = _NOMES.get(f, (None, None, None))
            if liga != sk or not j["foto"] or not j["visto"] or (agora - _hora(j["visto"])).total_seconds() > MUDA:
                continue
            st = j["st"] or {}
            a, b = (st.get("home") or {}).get("points"), (st.get("away") or {}).get("points")
            qs = [dict(q) for q in j["q"].values() if q.get("phase") != "prematch"]
            if qs:
                ms.append({"id": f, "home": casa, "away": fora, "in_play": True, "last_live_seen": j["visto"], "score": None if a is None or b is None else f"{a}-{b}",
                           "clock": _relogio(st.get("clock")), "quotes": qs})
    return {"server_time": f"{agora:%Y-%m-%dT%H:%M:%SZ}", "matches": ms} if ms else None


def _uma(chave):
    """Uma ligação, até cair."""
    from websockets.sync.client import connect
    with connect(URL, additional_headers={"X-API-Key": chave}, open_timeout=10, max_size=2 ** 24) as w:
        with _TR:
            _J.clear()                              # preço de antes da queda não vale
        w.send(json.dumps({"op": "subscribe", "leagues": list(LIGAS.values()), "groups": [GRUPO], "stats": True}))
        print("bet365 direta: ligada", flush=True)
        while not _EST["parar"]:
            try:
                m = json.loads(w.recv(timeout=15))
                tratar(m)
                fluxo.direta(m)
            except TimeoutError:
                w.send('{"op":"ping"}')             # o "pong" conta como sinal de vida
                if time.monotonic() - _EST["ouviu"] > LIMITE_CALADO:
                    return


def _laco(chave):
    n = 0
    while not _EST["parar"]:
        t = time.monotonic()
        try:
            _uma(chave)
        except Exception as e:
            cod = getattr(getattr(e, "response", None), "status_code", None)
            print(f"bet365 direta: {type(e).__name__} {cod or ''}, segue pela consulta comum", flush=True)
            if cod in (401, 402, 403):              # chave ou plano sem direito: não insiste
                _EST.update(recusada=True, fio=None)
                return
        n = 0 if time.monotonic() - t > 60 else n + 1
        time.sleep(RECUA[min(n, len(RECUA) - 1)])


def ligar(cfg):
    """Uma vez por turno. Nunca derruba o monitor."""
    import movi
    if not cfg.get("movi_direto", False) or not movi._chave() or _EST["fio"] or _EST["recusada"]:
        return
    _EST["fio"] = threading.Thread(target=_laco, args=(movi._chave(),), daemon=True)
    _EST["fio"].start()
