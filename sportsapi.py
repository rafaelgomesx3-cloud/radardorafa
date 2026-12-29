"""Acesso à SportsAPI (sportsapi.com.br): estatísticas do futebol ao vivo. Só responde com a chave (segredo SPORTSAPI_KEY no GitHub).

Mesma proteção do monitor contra bloqueio: 429, ou 3 recusas seguidas, param tudo por 10, 20, 40 e até 60 min; depois uma consulta só decide
se volta. 402 (assinatura vencida ou cota do mês no fim) encerra o uso no turno: ACABOU. A chave nunca aparece no log."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import coletor

API = "https://sportsapi.com.br/api/v1"
RECUSAS = (401, 403, 429, 451)
ACABOU = [False]
_EST = {"seguidas": 0, "nivel": 0, "ate": 0.0, "desde": -1e9}
_TRAVA = threading.Lock()


def chave():
    import fontes
    return "" if fontes.SO_PAGAS[0] else os.environ.get("SPORTSAPI_KEY", "").strip()


def disponivel():
    return bool(chave()) and not ACABOU[0]


def em_descanso():
    return time.monotonic() < _EST["ate"]


def _mais(campo):
    c = coletor._SAUDE.setdefault("SportsAPI", {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    c[campo] = c.get(campo, 0) + 1
    return c


def _abrir(rota):
    req = urllib.request.Request(API + rota, headers={"X-API-Key": chave(), "User-Agent": "radar/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _recusada(e, saiu):
    c = _mais("recusas")
    c["ultima"] = f"{datetime.now(coletor.TZ_BR):%d/%m %H:%M} HTTP {e.code}"
    if saiu <= _EST["desde"]:
        return  # já tinha saído quando o descanso começou
    _EST["seguidas"] += 1
    if e.code != 429 and _EST["seguidas"] < 3:
        return
    _EST["seguidas"] = 3
    espera = min(600 * 2 ** _EST["nivel"], 3600)
    pede = str((e.headers or {}).get("Retry-After") or "")
    espera = max(espera, min(int(pede), 6 * 3600)) if pede.isdigit() else espera
    _EST["nivel"] += 1
    _EST["desde"] = time.monotonic()
    _EST["ate"] = _EST["desde"] + espera
    print(f"PROTEÇÃO: SportsAPI recusou (HTTP {e.code}); sem consultar por {espera // 60} min", flush=True)


def pegar(rota):
    """Corpo da resposta, ou None (sem chave, em descanso, recusa ou falha)."""
    with _TRAVA:
        if not disponivel():
            return None
        if em_descanso():
            _mais("poupadas")
            return None
    saiu = time.monotonic()
    try:
        d = _abrir(rota)
    except urllib.error.HTTPError as e:
        with _TRAVA:
            if e.code == 402:
                if not ACABOU[0]:
                    print("SportsAPI: assinatura vencida ou cota do mês no fim (HTTP 402); a ESPN volta a ser a fonte neste turno", flush=True)
                ACABOU[0] = True
            elif e.code in RECUSAS:
                _recusada(e, saiu)
            else:
                _mais("falhas")
        return None
    except Exception:
        with _TRAVA:
            _mais("falhas")
        return None
    with _TRAVA:
        if saiu > _EST["desde"]:
            _EST.update(seguidas=0, nivel=0, ate=0.0)
        _mais("ok")
    return d


def achar(casa, fora, inicio):
    """Id do jogo pelos nomes dos dois times e pelo horário, ou None. Gasta de 1 a 3 consultas; quem chama guarda o resultado."""
    import nomes
    from analista import casar
    ini = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    outro = dict(nomes.FIXOS)
    for t in dict.fromkeys((casa, fora, outro.get(casa) or outro.get(fora) or casa)):
        q = urllib.parse.urlencode({"sport": "football", "team": outro.get(t, t), "from": f"{ini.astimezone(timezone.utc):%Y-%m-%d}",
                                    "to": f"{ini.astimezone(timezone.utc):%Y-%m-%d}", "limit": 50})
        for m in (pegar(f"/games/filter?{q}") or {}).get("matches", []):
            quando = datetime.fromtimestamp(m["startTime"] / 1000, timezone.utc)
            if abs(quando - ini) <= timedelta(minutes=45) and casar(casa, [m["homeTeam"]["name"]], 0.7) and casar(fora, [m["awayTeam"]["name"]], 0.7):
                return m["id"]
    return None


def _num(v, total=False):
    """'49%' -> 49; '4/19 (21%)' -> 19 com total=True."""
    v = str(v or "").split(" ")[0].replace("%", "")
    v = v.split("/")[-1 if total else 0]
    try:
        return float(v)
    except ValueError:
        return None


def acrescimos(d):
    """(narrados, somado): {"1T": n, "FT": n} da narração, que vem em 1 de cada 3 leituras, e os minutos anunciados do jogo inteiro, SOMADOS
    (conferido em 27/12/2026: 1 + 7 = 8 e 1 + 5 = 6), ou None."""
    fora = {}
    for c in (d or {}).get("commentary") or []:
        m = re.search(r"announced (\d+) minutes?", str(c.get("content")).lower())
        if m and c.get("chapter") in (1, 2):
            fora["1T" if c["chapter"] == 1 else "FT"] = int(m[1])
    t = str((((d or {}).get("info") or {}).get("playTime") or {}).get("announcedAddedTime") or "").split(":")[0]
    return fora, int(t) if t.isdigit() else None


CAMPOS = {"chutes": "total_shots", "gol": "shots_on_target", "posse": "possession", "cantos": "corners", "faltas": "fouls", "defesas": "saves",
          "cruz": "crosses", "imped": "offsides"}


def stats(d):
    """{chutes_c, chutes_f, gol_c, ..., gols, verm} da resposta de /details, ou None sem chutes e chutes no gol dos dois times."""
    st = {x.get("key"): x for x in (d or {}).get("statistics") or []}
    out = {}
    for k, nome in CAMPOS.items():
        for lado, campo in (("c", "home"), ("f", "away")):
            v = _num((st.get(nome) or {}).get(campo), k == "cruz")
            if v is not None:
                out[f"{k}_{lado}"] = v
    if not all(f"{k}_{x}" in out for k in ("chutes", "gol") for x in "cf"):
        return None
    tipos = [str(x.get("type")) for x in d.get("incidents") or []]
    # em 84 de 655 fichas de 27/12 a lista de lances não veio: sem ela é "não sei", e não zero (zero pareceria atraso da SportsAPI)
    out["gols"] = sum(t in ("goal", "own_goal", "penalty_goal") for t in tipos) if tipos else None
    out["verm"] = sum("red" in t for t in tipos) if tipos else None
    return out
