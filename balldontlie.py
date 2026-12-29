"""Resultados da NBA pela balldontlie (decisão do usuário, 26/12/2026: principal da NBA para resultados; a ESPN fica de reserva).

API oficial com chave grátis (segredo BALLDONTLIE_KEY): 5 consultas por minuto, placar por quarto. Uma consulta traz todos os jogos
do dia. Só vale placar encerrado e que fecha com a soma dos quartos; qualquer dúvida ou falha cai na ESPN, na mesma hora."""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

import coletor

URL = "https://api.balldontlie.io/v1/games"
GRATIS = 4                # limite usado por uma hora se ela recusar por excesso (o plano pago pode ter acabado)
_dormir = time.sleep
POR_MINUTO = 4            # o plano grátis aceita 5; a folga é para o robô do pré-jogo, que usa a mesma chave
MERCADOS = ("h2h", "spreads", "totals")  # e os pontos_* (time, 1º tempo e quartos)
_COPIA = {}               # dias pedidos -> (vence, jogos)
_PEDIDAS = []             # relógio das últimas consultas
_FORA_DO_PLANO = set()    # endereços que a chave não abre
_EST = {"seguidas": 0, "ate": 0.0, "motivo": "", "avisado": False}


def _chave():
    return os.environ.get("BALLDONTLIE_KEY", "").strip()


def _contas():
    return coletor._SAUDE.setdefault("balldontlie", {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})


def _abrir(url):
    req = urllib.request.Request(url, headers={"Authorization": _chave(), "Accept": "application/json", "User-Agent": "python-client/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _limite():
    """Consultas por minuto deste programa: o do config; o do plano grátis na hora seguinte a uma recusa por excesso (429)."""
    return min(POR_MINUTO, GRATIS) if time.monotonic() < _EST.get("gratis_ate", 0.0) else POR_MINUTO


def _ler(url):
    """_abrir com uma repetição, 2 s depois, se a conexão falhou ou o servidor deu erro 5xx. Recusa (4xx) não se repete; demora de mais de 10 s também não,
    para não segurar o ao vivo. A repetição conta no limite por minuto."""
    t = time.monotonic()
    try:
        return _abrir(url)
    except Exception as e:
        if getattr(e, "code", 500) < 500 or time.monotonic() - t > 10 or len(_PEDIDAS) >= _limite():
            raise
    _dormir(2)
    _PEDIDAS.append(time.monotonic())
    c = _contas()
    c["repetidas"] = c.get("repetidas", 0) + 1
    return _abrir(url)


def _falhou(campo, motivo, descanso):
    if motivo == "HTTP 429":
        _EST["gratis_ate"] = time.monotonic() + 3600
    c, agora = _contas(), time.monotonic()
    c[campo] += 1
    if campo == "recusas":
        c["ultima"] = f"{datetime.now(coletor.TZ_BR):%d/%m %H:%M} {motivo}"
        c.setdefault("quais", {})[f"jogos do dia ({motivo})"] = c.get("quais", {}).get(f"jogos do dia ({motivo})", 0) + 1
    _EST.update(seguidas=_EST["seguidas"] + 1, ate=agora + descanso, motivo=motivo)
    print(f"balldontlie falhou ({motivo}); nova tentativa em {descanso} s", flush=True)


def _jogos(dias):
    """Jogos dos dias pedidos, ou None se não der para consultar agora."""
    agora = time.monotonic()
    c = _COPIA.get(dias)
    if c and agora < c[0]:
        return c[1]
    _PEDIDAS[:] = [t for t in _PEDIDAS if agora - t < 60]
    if agora < _EST["ate"] or len(_PEDIDAS) >= _limite():
        _contas()["poupadas"] += 1
        return None
    _PEDIDAS.append(agora)
    try:
        d = _ler(URL + "?" + urllib.parse.urlencode([("dates[]", x) for x in dias] + [("per_page", 100)]))["data"]
        if not isinstance(d, list):
            raise ValueError("resposta fora do formato")
    except urllib.error.HTTPError as e:
        chave = e.code in (401, 403)
        _falhou("recusas" if chave or e.code == 429 else "falhas", f"HTTP {e.code}", 3600 if chave else 120)
        return None
    except Exception as e:
        _falhou("falhas", type(e).__name__, 120)
        return None
    _EST.update(seguidas=0, ate=0.0, motivo="")
    _contas()["ok"] += 1
    _COPIA[dias] = (agora + (1800 if d and all(_fim(j) for j in d) else 120), d)
    while len(_COPIA) > 20:
        _COPIA.pop(next(iter(_COPIA)))
    return d


def _direto(url, inteira=False):
    """Leitura ao vivo: sem cópia longa, mas com o mesmo limite por minuto e a mesma proteção. None se não der agora."""
    agora = time.monotonic()
    _PEDIDAS[:] = [t for t in _PEDIDAS if agora - t < 60]
    rota = url.split("?", 1)[0]
    if not _chave() or agora < _EST["ate"] or len(_PEDIDAS) >= _limite() or rota in _FORA_DO_PLANO:
        _contas()["poupadas"] += 1
        return None
    _PEDIDAS.append(agora)
    try:
        d = _ler(url)
        d = d if inteira else d["data"]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) and rota != URL:   # o plano não cobre este dado: só ele para, o placar segue
            _FORA_DO_PLANO.add(rota)
            print(f"balldontlie: {rota.rsplit('/', 1)[-1]} fora do plano (HTTP {e.code})", flush=True)
            return None
        # 429 = o robô e o monitor dividem as 5 por minuto do teste: passa em segundos, e o ao vivo não pode parar 2 minutos
        _falhou("recusas" if e.code in (401, 403, 429) else "falhas", f"HTTP {e.code}", 3600 if e.code in (401, 403) else 20 if e.code == 429 else 120)
        return None
    except Exception as e:
        _falhou("falhas", type(e).__name__, 30)
        return None
    _EST.update(seguidas=0, ate=0.0, motivo="")
    _contas()["ok"] += 1
    return d


def dia_ao_vivo(dia):
    return _direto(f"{URL}?dates[]={dia}&per_page=100")


def odds(jogo):
    """Odds de agora do jogo, com as linhas alternativas (só no plano GOAT)."""
    import fontes
    if fontes.NBA_CREDITOS[0]:
        return None                   # fora do plano: a recusa pararia o placar por uma hora
    return _direto(f"{URL.replace('/v1/games', '/v2/odds')}?game_ids[]={jogo}&include_alternates=true&per_page=100")


IDS = {n: i for i, n in enumerate("Hawks|Celtics|Nets|Hornets|Bulls|Cavaliers|Mavericks|Nuggets|Pistons|Warriors|Rockets|Pacers|Clippers|Lakers|Grizzlies|Heat|Bucks|"
                                  "Timberwolves|Pelicans|Knicks|Thunder|Magic|76ers|Suns|Trail Blazers|Kings|Spurs|Raptors|Jazz|Wizards".split("|"), 1)}
_LESOES = {}              # "t" -> relógio, "d" -> lista: a liga inteira em até 3 consultas, uma vez por rodada


ESPERA = [False]          # base_stats.py, de madrugada, espera a vez dentro do limite por minuto; os outros programas não param


def tudo(caminho):
    """Todas as páginas de um endereço, ou None: lista pela metade enganaria."""
    out, cursor = [], ""
    for _ in range(40):
        while ESPERA[0] and len([t for t in _PEDIDAS if time.monotonic() - t < 61]) >= _limite():
            time.sleep(2)
        r = _direto(f"{URL.replace('/v1/games', caminho)}{'&' if '?' in caminho else '?'}per_page=100{cursor}", True)
        if not isinstance(r, dict) or not isinstance(r.get("data"), list):
            return None
        out += r["data"]
        if not (r.get("meta") or {}).get("next_cursor"):
            return out
        cursor = f"&cursor={r['meta']['next_cursor']}"
    return None


def desfalques(times):
    """["Time: Jogador - Situação (volta ...)"] dos times pedidos, no formato da ESPN, ou None se a lista não veio inteira."""
    if not _LESOES or time.monotonic() - _LESOES["t"] > 1200:
        d = tudo("/v1/player_injuries")
        if not d:
            return None           # nenhum machucado na liga inteira: resposta estranha, não "todo mundo joga"
        _LESOES.update(t=time.monotonic(), d=d)
    out = []
    for nome in times:
        i = next((i for k, i in IDS.items() if nome.endswith(k)), None)
        if i is None:
            return None
        for x in _LESOES["d"]:
            p = x.get("player") or {}
            if p.get("team_id") == i and x.get("status"):
                volta = f" (volta prevista: {x['return_date']})" if x.get("return_date") else ""
                out.append(f"{nome}: {p.get('first_name', '')} {p.get('last_name', '')} - {x['status']}{volta}".replace("  ", " "))
    return out


def _fim(j):
    return (j.get("status_state") or j.get("status") or "").lower() == "final"


def _lado(j, l):
    """Placar e quartos de um lado no formato da ESPN, ou None se a soma dos períodos não fecha."""
    q = [j.get(f"{l}_q{i}") for i in range(1, 5)]
    total = j.get(f"{l}_team_score")
    if total is None or any(x is None for x in q) or sum(q) + sum(j.get(f"{l}_ot{i}") or 0 for i in range(1, 4)) != total or not 50 <= total <= 220:
        return None
    return {"score": total, "linescores": [{"value": x} for x in q]}


def serve(p):
    return p.get("sport_key") == "basketball_nba" and bool(_chave()) and (p["mercado"] in MERCADOS or p["mercado"].startswith("pontos_"))


def lados(p, agora=None):
    """{"home", "away"} do jogo encerrado; False = ainda não acabou; None = sem resposta segura (usar a ESPN)."""
    from datetime import timezone

    from analista import casar
    ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
    dias = tuple(sorted({f"{ini:%Y-%m-%d}", f"{ini - timedelta(hours=6):%Y-%m-%d}"}))  # a data deles é a dos EUA
    for j in _jogos(dias) or []:
        try:
            nomes = [j["home_team"]["full_name"], j["visitor_team"]["full_name"]]
            # pelo apelido: "Los Angeles Clippers" parece mais com "Los Angeles Lakers" do que com "LA Clippers"
            ap = lambda s: next((i for k, i in IDS.items() if s.endswith(k)), None)
            pedidos = [p["casa_time"], p["fora_time"]]
            if all(map(ap, nomes + pedidos)):
                if list(map(ap, pedidos)) != list(map(ap, nomes)):
                    continue
            elif casar(pedidos[0], nomes, 0.7) != nomes[0] or casar(pedidos[1], nomes, 0.7) != nomes[1]:
                continue
            if abs((datetime.fromisoformat(j["datetime"].replace("Z", "+00:00")) - ini).total_seconds()) > 6 * 3600:
                continue  # os mesmos times jogam em dias seguidos
            if _fim(j):
                h, f = _lado(j, "home"), _lado(j, "visitor")
                return {"home": h, "away": f} if h and f and h["score"] != f["score"] else None
            # 4 h depois do início e ainda "em andamento": pode estar parada, confere na ESPN
            return False if (agora or datetime.now(timezone.utc)) < ini + timedelta(hours=4) else None
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return None


def avisar(enviar):
    """Avisa quando ela para (chave recusada na hora; outras falhas, na 3ª seguida) e quando volta. Só no monitor."""
    nova, atual = coletor._novas(), not coletor._novas(basquete=True)
    parou = _EST["seguidas"] >= 3 or _EST["motivo"] in ("HTTP 401", "HTTP 403")
    if parou and not _EST["avisado"]:
        dica = " Confira a chave BALLDONTLIE_KEY no GitHub." if _EST["motivo"] in ("HTTP 401", "HTTP 403") else ""
        enviar("balldontlie parou de responder", f"Motivo: {_EST['motivo']}.{dica} " + (
            "O teste do modelo novo da NBA fica parado até ela voltar; os alertas da NBA seguem normais e os resultados saem pelo OddsPapi." if nova and atual else "A NBA ao vivo (placar e odds) e os desfalques ficam parados até ela voltar; os resultados saem pelo OddsPapi." if nova else "Os resultados da NBA saem pela ESPN até ela voltar."))
        _EST["avisado"] = True
    elif _EST["avisado"] and not _EST["seguidas"]:
        enviar("balldontlie voltou", "NBA normalizada.")
        _EST["avisado"] = False
