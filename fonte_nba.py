"""NBA ao vivo sem depender da ESPN (pedido do usuário, 27/12/2026): últimos 3 min, maior desvantagem e problemas de falta.

1º SportsAPI, 2º os placares da Unibet que o monitor já leu, 3º a ESPN, só em último caso. Botão: o mesmo do futebol ("stats_fonte").

O relógio dos jogos na lista da SportsAPI trava (visto parado 2 min e meio com cesta saindo). Por isso o relógio e o placar de AGORA são sempre os
da Unibet; da SportsAPI vêm os lances da ficha, cada um com o relógio em segundos e o placar daquele momento. Últimos 3 min = placar de agora menos o
placar dos lances 3 min atrás: a ficha pode estar atrasada até quase 3 min de jogo que a conta não muda.
A ficha alterna de formato: ora os lances com relógio, ora só as cestas por minuto (visto em 27/12); os dois são lidos e guardados em separado.
A linha de antes do jogo é o handicap da Pinnacle guardado pelo robô; sem ela, uma única leitura da ESPN por jogo."""
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as Demorou

import fonte_stats
import linha_pre
import sportsapi

LIGA = "QuKC33qrb8RG"            # NBA na SportsAPI (a busca por "nba" traz também a G League)
_EXEC = ThreadPoolExecutor(4)
JOGOS = {}                       # evento da Unibet -> estado
_LISTA = {"t": -1e9, "jogos": []}
ligado = fonte_stats.ligado


def _mais(campo):
    fonte_stats._mais("NBA " + campo)


def _segundos(txt):
    """Relógio do quarto em segundos: "10:28", ou "25.2" no último minuto (visto em 27/12/2026). "35'" é outra coisa (minuto do jogo): ValueError."""
    a, sep, b = str(txt or "").rpartition(":")
    if not sep and "." not in b:
        raise ValueError(txt)
    return (int(a) * 60 if sep else 0) + float(b)


def lances(d):
    """[(minutos jogados, casa, fora)] da ficha. O quarto não vem escrito: vira quando o relógio sobe de volta. Lista vazia se não der para confiar
    (não começa no início do jogo)."""
    q, ant, out = 1, None, []
    for x in (d or {}).get("commentary") or []:
        try:
            seg = _segundos(x.get("minute"))
            c, f = map(int, str(x.get("scoreLine") or "").split("-"))
        except ValueError:
            continue
        if ant is None and (seg < 660 or c + f > 8):
            return []
        if out and c + f < out[-1][1] + out[-1][2]:
            continue  # lance antigo que chegou atrasado, no fim da lista (visto em 27/12): não é quarto novo
        if ant is not None and seg > ant + 120:
            q += 1
        ant = seg
        dur = 720 if q <= 4 else 300
        out.append((((min(q, 5) - 1) * 720 + max(q - 5, 0) * 300 + dur - seg) / 60, c, f))
    return out


def faltas(d, casa, fora):
    """Titulares com 4 ou mais faltas, no texto de sempre."""
    out, lu = [], (d or {}).get("lineups") or {}
    for lado, time_ in (("home", casa), ("away", fora)):
        for p in (lu.get(lado) or {}).get("starters") or []:
            n = (p.get("statistics") or {}).get("personalfouls")
            if isinstance(n, (int, float)) and n >= 4:
                out.append(f"{p.get('playerName')} ({time_}) {int(n)} faltas")
    return out


def _achar(e):
    """Id do jogo na lista ao vivo: uma consulta serve para todos os jogos."""
    from analista import casar
    if time.monotonic() - _LISTA["t"] > 120:
        _LISTA["t"] = time.monotonic()
        _LISTA["jogos"] = [m for m in (sportsapi.pegar("/games/live?sport=basketball&league=nba") or {}).get("matches", []) if (m.get("league") or {}).get("id") == LIGA]
    for m in _LISTA["jogos"]:
        if casar(e["homeName"], [m["homeTeam"]["name"]], 0.6) and casar(e["awayName"], [m["awayTeam"]["name"]], 0.6):
            return m["id"]
    return None


def _buscar(j, e):
    j["id"] = j["id"] or _achar(e)
    return sportsapi.pegar(f"/games/{j['id']}/details?sport=basketball") if j["id"] else None


def cestas(d):
    """[(minuto, casa, fora)] no outro formato da ficha, que vem quando faltam os lances: cada cesta com o minuto inteiro (arredondado para cima)."""
    out = [(0, 0, 0)]
    for x in (d or {}).get("incidents") or []:
        try:
            if x.get("type") == "goal":
                out.append((int(str(x.get("minute")).strip("'")), int(x["homeScore"]), int(x["awayScore"])))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort(key=lambda z: z[1] + z[2])
    return out if len(out) > 1 and all(a[0] <= b[0] and a[1] <= b[1] and a[2] <= b[2] for a, b in zip(out, out[1:])) else []


def _guardar(j, d, e):
    """Guarda cada formato no seu lugar: uma ficha traz os lances, a seguinte pode trazer só as cestas."""
    if not d:
        return
    novos = {"lances": lances(d), "cestas": cestas(d)}
    for k, v in novos.items():
        if v and (not j[k] or v[-1][0] >= j[k][-1][0]):
            j[k] = v
    if (d.get("lineups") or {}).get("home"):
        j["faltas"] = faltas(d, e["homeName"], e["awayName"])
    _mais("fichas " + ("com lances e cestas" if all(novos.values()) else "só com lances" if novos["lances"] else "só com cestas" if novos["cestas"] else "vazias"))


def _conta(ls, dec, pc, pf, folga=0.0):
    """Os últimos 3 min pelo placar da Unibet de agora e o da SportsAPI de 3 min atrás, ou None se ela não alcança esse ponto ou não bate com a Unibet."""
    if dec < 3 or not ls or ls[-1][0] < dec - 3 - folga or ls[-1][0] > dec + 3:
        return None
    antes = [x for x in ls if x[0] <= dec - 3 + folga]
    if not antes:
        return None
    casa, fora = pc - antes[-1][1], pf - antes[-1][2]
    if casa < 0 or fora < 0 or casa + fora > 40:
        return None  # placar corrigido, times trocados ou quarto contado errado
    difs = [c - f for t, c, f in ls if t <= dec] + [pc - pf, 0]
    return {"ult3_casa": casa, "ult3_fora": fora, "pior": {"home": min(difs), "away": -max(difs)}, "amostra_min": 3, "fonte": "SportsAPI"}


def _tres_min(i, j, dec, pc, pf):
    """O melhor dado que já está em mãos, sem consultar nada: lances com relógio, placares da Unibet, cestas por minuto."""
    import aovivo_nba as nba
    return _conta(j["lances"], dec, pc, pf) or nba._pelo_placar(i, dec) or _conta(j["cestas"], dec, pc, pf, 0.5)


def _espera(cfg, j, dec, r):
    """Segundos entre fichas (pedido do usuário, 27/12/2026: não consultar à toa). Com os 3 min em mãos, a ficha só atualiza as faltas e a reserva;
    sem eles, pede já e, se vier sem o que falta, espera cada vez mais (a cópia deles dura 30 s)."""
    if dec < 3:
        return None
    if r:
        return None if dec == 24 and j["pedido"] > 0 else cfg.get("stats_nba_passo_seg", 240)
    return min(30 * 2 ** j["vazias"], 120)


def ler(cfg, e, dec, pc, pf):
    """No formato de aovivo_nba._espn, ou None. Chamada só com a odd da Unibet e o preço da Pinnacle do jogo já em mãos."""
    import aovivo_nba as nba
    i, agora = e["id"], time.monotonic()
    j = JOGOS.setdefault(i, {"id": None, "pedido": -1e9, "tarefa": None, "lances": [], "cestas": [], "faltas": [], "espn": -1e9, "resp": None, "n_espn": 0, "vazias": 0})
    r = _tres_min(i, j, dec, pc, pf)
    espera = _espera(cfg, j, dec, r)
    if espera is not None and not j["tarefa"] and not sportsapi.em_descanso() and agora - j["pedido"] >= espera:
        j["pedido"], j["tarefa"] = agora, _EXEC.submit(_buscar, j, dict(e))
    if j["tarefa"]:
        try:  # com o dado em mãos não espera nada; sem ele, espera pouco. Se demorar, a resposta fica para a próxima volta
            d, j["tarefa"] = j["tarefa"].result(0 if r else cfg.get("stats_nba_espera_seg", 6)), None
            _guardar(j, d, e)
            faltava, r = not r, r or _tres_min(i, j, dec, pc, pf)
            j["vazias"] = j["vazias"] + 1 if faltava and not r else 0
        except Demorou:
            if not r:
                _mais("ficha demorou: ficou para a volta seguinte")
        except Exception as ex:
            j["tarefa"] = None
            print(f"SportsAPI (NBA): {type(ex).__name__} {ex}", flush=True)
    if r:
        _mais("últimos 3 min: " + {"SportsAPI": "SportsAPI", "placar": "placar da Unibet"}[r["fonte"]])
    linha = nba.LINHA_PRE.get(i)
    if linha is None:
        linha = linha_pre.pinnacle(i)
    if (not r and agora - j["espn"] >= cfg.get("stats_reserva_seg", 90)) or (linha is None and j["n_espn"] == 0):
        j["espn"], j["n_espn"] = agora, j["n_espn"] + 1
        _mais("ESPN: " + ("sem a SportsAPI e sem o placar" if not r else "linha de antes do jogo"))
        try:
            j["resp"] = nba._espn(e)
        except Exception as ex:
            print(f"ESPN (último caso): {type(ex).__name__}", flush=True)
            j["resp"] = None
        linha = (j["resp"] or {}).get("linha_pre") if linha is None else linha
    if not r:
        r = j["resp"] if j["resp"] and agora - j["espn"] < 60 else None
        return dict(r, linha_pre=linha if r.get("linha_pre") is None else r["linha_pre"]) if r else None
    return dict(r, faltas=j["faltas"], linha_pre=linha)
