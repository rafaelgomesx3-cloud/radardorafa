"""Contexto de campeonato (grátis, tabela da ESPN): o que cada time precisa no torneio.

As zonas vêm das próprias notas da ESPN em cada posição (Champions League, Libertadores, Relegation,
Playoffs, round of 16...), então funciona para qualquer liga sem configurar vaga por vaga.
"""
import json
import time

import analista

_CACHE = {}  # liga ESPN -> (hora, [grupos: [entradas ordenadas]])
POSITIVAS = ("champions", "libertadores", "europa", "conference", "sudamericana", "promotion", "promoted",
             "round of 16", "playoff", "play-off", "knockout", "qualif", "title")
NEGATIVAS = ("relegat", "rebaix", "descenso", "eliminated")


def _tabela(liga):
    agora = time.monotonic()
    if liga in _CACHE and agora - _CACHE[liga][0] < 6 * 3600:
        return _CACHE[liga][1]
    grupos = []
    try:
        st = json.loads(analista._get(f"https://site.api.espn.com/apis/v2/sports/{liga}/standings"))
        for ch in st.get("children") or [st]:
            ent = []
            for en in ch.get("standings", {}).get("entries", []):
                v = {x["name"]: x.get("value") for x in en.get("stats", [])}
                nota = ((en.get("note") or {}).get("description") or "").lower()
                ent.append({"time": en["team"]["displayName"], "rank": int(v.get("rank") or 0), "pts": v.get("points") or 0,
                            "jogos": int(v.get("gamesPlayed") or 0), "gp": v.get("pointsFor") or 0, "gc": v.get("pointsAgainst") or 0,
                            "zona": "+" if any(p in nota for p in POSITIVAS) else "-" if any(n in nota for n in NEGATIVAS) else "",
                            "nota": (en.get("note") or {}).get("description") or ""})
            ent.sort(key=lambda x: x["rank"] or 99)
            if ent:
                grupos.append(ent)
    except Exception:
        pass
    _CACHE[liga] = (agora, grupos)
    return grupos


def achar(nome, opcoes):
    """Casamento estrito: todas as palavras de um nome aparecem (ou começam) no outro; evita Atlético x Real Madrid."""
    import difflib
    formas = {analista._norm(nome), analista._norm(analista.ALIAS.get(analista._norm(nome), nome))}
    palavras = lambda s: [t for t in s.split() if t not in analista.STOP] or s.split()
    # palavra igual, ou abreviação de 3+ letras (Man -> Manchester); letra solta não casa ("W" != Wizards)
    igual = lambda x, y: x == y or (min(len(x), len(y)) >= 3 and (y.startswith(x) or x.startswith(y)))
    cobre = lambda a, b: all(any(igual(x, y) for y in b) for x in a)
    melhor, nota = None, 0.0
    for o in opcoes:
        on = analista._norm(o)
        for n in formas:
            if not (cobre(palavras(n), palavras(on)) or cobre(palavras(on), palavras(n))):
                continue
            r = difflib.SequenceMatcher(None, n, on).ratio()
            if r > nota:
                melhor, nota = o, r
    return melhor


def necessidade(sport_key, time_nome):
    """{"txt": "...", "precisa": bool, "sem_objetivo": bool} ou None se não houver tabela."""
    liga = analista.ESPN.get(sport_key or "")
    if not liga or not liga.startswith("soccer"):
        return None
    for g in _tabela(liga):
        nome = achar(time_nome, [e["time"] for e in g])
        if not nome:
            continue
        t = next(e for e in g if e["time"] == nome)
        n = len(g)
        total = 8 if "uefa" in liga else 6 if n == 4 else 2 * (n - 1) if n > 4 else None  # fase de liga UEFA / grupos / turno e returno
        falta = max(total - t["jogos"], 0) if total else None
        if total and falta == 0 and all(e["jogos"] >= total for e in g):
            return {"txt": f"{nome}: {t['rank']}º, campeonato já terminado na tabela", "precisa": False, "sem_objetivo": True}
        fase = t["jogos"] / total if total else 0.5
        ptsmax = 3 * (falta if falta is not None else 99)  # pontos que ainda dá para somar
        motivos = []
        lider = g[0]
        if t["rank"] == 1 and len(g) > 1 and t["pts"] - g[1]["pts"] <= 6:
            motivos.append(f"líder, só {t['pts'] - g[1]['pts']:g} pts à frente do 2º")
        elif t["rank"] > 1 and lider["pts"] - t["pts"] <= min(6, ptsmax):
            motivos.append(f"briga pelo título ({lider['pts'] - t['pts']:g} pts do líder)")
        pos = [e for e in g if e["zona"] == "+"]
        if pos:
            corte = pos[-1]  # última posição que ainda dá vaga
            prox = next((e for e in g if e["rank"] == corte["rank"] + 1), None)
            if t["zona"] != "+" and corte["pts"] - t["pts"] <= min(4, ptsmax) and t["rank"] > corte["rank"]:
                motivos.append(f"brigando por vaga ({corte['nota']}): {corte['pts'] - t['pts']:g} pts do {corte['rank']}º")
            elif t["zona"] == "+" and t is corte and prox and t["pts"] - prox["pts"] <= 3:
                motivos.append(f"defendendo a última vaga ({corte['nota']}), {t['pts'] - prox['pts']:g} pts à frente")
        copa = "uefa" in liga or "conmebol" in liga or n == 4
        neg = [e for e in g if e["zona"] == "-"]
        if neg:
            z = neg[0]  # primeira posição da zona de rebaixamento
            if t["zona"] == "-":
                acima = next((e for e in g if e["rank"] == z["rank"] - 1), None)
                motivos.append(("na zona de eliminação" if copa else "na zona de rebaixamento")
                               + (f", {acima['pts'] - t['pts']:g} pts para sair" if acima else ""))
            elif t["pts"] - z["pts"] <= min(4, ptsmax):
                motivos.append(f"ameaçado {'de eliminação' if copa else 'pelo rebaixamento'}: só {t['pts'] - z['pts']:g} pts acima da zona")
        fase_txt = f"rodada {t['jogos']}/{total}" if total else f"{t['jogos']} jogos"
        base = f"{nome}: {t['rank']}º com {t['pts']:g} pts ({fase_txt})"
        if motivos:
            return {"txt": base + " - " + "; ".join(motivos), "precisa": True, "sem_objetivo": False}
        if t["zona"] == "+":
            return {"txt": base + f" - confortável na zona de vaga ({t['nota']})", "precisa": False, "sem_objetivo": False}
        sem = fase >= 0.7
        return {"txt": base + (" - sem objetivo claro na tabela" if sem else " - meio de tabela"), "precisa": False, "sem_objetivo": sem}
    return None


# ---------------------------------------------------------------- NBA: playoffs diretos (1-6), play-in (7-10), fora (11+)
_NBA = {}


def necessidade_nba(time_nome):
    agora = time.monotonic()
    if "t" not in _NBA or agora - _NBA["t"] > 6 * 3600:
        confs = []
        try:
            st = json.loads(analista._get("https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"))
            for ch in st.get("children", []):
                ent = []
                for en in ch["standings"]["entries"]:
                    v = {x["name"]: x.get("value") for x in en.get("stats", [])}
                    ent.append({"time": en["team"]["displayName"], "seed": int(v.get("playoffSeed") or 99),
                                "v": v.get("wins") or 0, "d": v.get("losses") or 0})
                ent.sort(key=lambda x: x["seed"])
                confs.append((ch.get("name", ""), ent))
        except Exception:
            pass
        _NBA.update(t=agora, confs=confs)
    for conf, g in _NBA["confs"]:
        nome = achar(time_nome, [e["time"] for e in g])
        if not nome:
            continue
        t = next(e for e in g if e["time"] == nome)
        jogos = t["v"] + t["d"]
        fase = jogos / 82
        por_seed = {e["seed"]: e for e in g}
        jb = lambda a, b: ((a["v"] - b["v"]) + (b["d"] - a["d"])) / 2  # jogos de vantagem de a sobre b
        base = f"{nome}: {t['seed']}º no {conf.replace('Conference', 'Conf.')} ({t['v']:g}-{t['d']:g}, {jogos:g}/82 jogos)"
        motivos = []
        s = t["seed"]
        if s == 1 and 2 in por_seed and jb(t, por_seed[2]) <= 2:
            motivos.append(f"briga pelo 1º lugar da conferência ({jb(t, por_seed[2]):g} jogo(s) à frente)")
        if 4 <= s <= 6 and 7 in por_seed and jb(t, por_seed[7]) <= 2:
            motivos.append(f"defendendo vaga direta nos playoffs ({jb(t, por_seed[7]):g} jogo(s) sobre o 7º)")
        if 7 <= s <= 10 and 6 in por_seed and jb(por_seed[6], t) <= 3:
            motivos.append(f"brigando por vaga direta ({jb(por_seed[6], t):g} jogo(s) do 6º)")
        if 9 <= s <= 10 and 11 in por_seed and jb(t, por_seed[11]) <= 2:
            motivos.append(f"defendendo o play-in ({jb(t, por_seed[11]):g} jogo(s) sobre o 11º)")
        if s >= 11 and 10 in por_seed and jb(por_seed[10], t) <= 3:
            motivos.append(f"brigando pelo play-in ({jb(por_seed[10], t):g} jogo(s) do 10º)")
        if motivos and fase >= 0.25:
            return {"txt": base + " - " + "; ".join(motivos), "precisa": True, "sem_objetivo": False}
        if s >= 11 and fase >= 0.6:
            return {"txt": base + " - fora da briga (risco de tanking/poupar titulares)", "precisa": False, "sem_objetivo": True}
        if s <= 3 and fase >= 0.85:
            return {"txt": base + " - classificado, pode poupar titulares", "precisa": False, "sem_objetivo": True}
        return {"txt": base + (" - " + "; ".join(motivos) if motivos else "") + (" (início de temporada, pesa pouco)" if fase < 0.25 else ""),
                "precisa": False, "sem_objetivo": False}
    return None
