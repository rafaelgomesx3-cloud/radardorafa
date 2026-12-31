"""Base de estatísticas própria (pedido do usuário, 22/12/2026): NBA e futebol, 1 vez por dia (stats.yml), fonte ESPN, sem créditos.

Os dados ficam no repositório PRIVADO radar-stats, pasta dados/ (1 jogo por linha); aqui só o código. STATS_PASTA diz onde está a
cópia: no GitHub, o bot.yml baixa com uma chave só de leitura; no PC, é a pasta radar-stats ao lado desta.
  indice.json                    quando atualizou, quantos jogos, o que falhou ou foi recusado na conferência
  nba/jogos_2026-27.json         cada jogo: quartos, arremessos, rebotes, perdas, posses
  nba/times.json                 resumo por time: ritmo, eficiência, últimos 10, descanso, líderes, desfalques de hoje
  nba/desfalques.jsonl           1 linha por dia com a lista de desfalques (não dá para reconstruir depois)
  futebol/jogos/<liga>_<ano>.json  cada jogo: gols e minutos, chutes, escanteios, faltas, posse, cartões
  futebol/times.json             resumo por liga e time, em casa e fora

Só informa a IA e o histórico: não muda critério de aposta. linhas_ia() usa apenas jogos ANTERIORES ao da aposta."""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import analista
import coletor
import espn

PASTA = Path(os.environ.get("STATS_PASTA") or Path(__file__).resolve().parent.parent / "radar-stats" / "dados")
API = "https://site.api.espn.com/apis/site/v2/sports/"
INICIO_FUT = "202606"  # primeiro mês guardado do futebol
PAUSA_FUT = 2  # segundos entre as ligas no API-Football: 5 de uma vez passavam do limite dele e as últimas ligas ficavam sem atualizar (31/12/2026)
_MEM = {}


def _ler(arq, padrao):
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _gravar(arq, d):
    """1 jogo (ou time) por linha: o histórico do git fica pequeno e as junções não estragam o arquivo."""
    arq.parent.mkdir(parents=True, exist_ok=True)
    j = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    t = "[\n" + ",\n".join(map(j, d)) + "\n]\n" if isinstance(d, list) else "{\n" + ",\n".join(f"{j(k)}:{j(v)}" for k, v in d.items()) + "\n}\n"
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(t, encoding="utf-8", newline="\n")
    tmp.replace(arq)


def _baixar(url):
    for i in range(2):
        try:
            return json.loads(analista._get(url))
        except Exception as e:
            if i or isinstance(e, coletor.EmDescanso) or getattr(e, "code", None) in espn.RECUSAS:  # recusada: insistir piora
                raise
            time.sleep(1.5)


def _num(x):
    try:
        return float(str(x).replace("%", ""))
    except ValueError:
        return None


def meses(ini, fim):
    a, m = int(ini[:4]), int(ini[4:])
    while f"{a}{m:02d}" <= fim:
        yield f"{a}{m:02d}"
        a, m = (a, m + 1) if m < 12 else (a + 1, 1)


def _meses_a_buscar(ini, feitos, hoje):
    """Mês fechado há mais de 5 dias e já lido não é buscado de novo."""
    recente = f"{hoje - timedelta(days=5):%Y%m}"
    return [m for m in meses(ini, f"{hoje:%Y%m}") if m not in feitos or m >= recente]


# ---------------------------------------------------------------- NBA
def temporada(d):
    a = d.year if d.month >= 9 else d.year - 1
    return f"{a}-{str(a + 1)[2:]}"


def conferir_nba(j):
    """None se o jogo faz sentido; senão, o motivo da recusa."""
    for l in ("c", "f"):
        t = j[l]
        if any(t.get(k) is None for k in ("pts", "fga", "fgm", "fta", "ftm", "tpm", "orb", "reb", "tov")):
            return "campo vazio"
        if not 50 <= t["pts"] <= 200 or sum(t["q"]) != t["pts"]:
            return "pontos não batem com os quartos"
        if 2 * t["fgm"] + t["tpm"] + t["ftm"] != t["pts"]:
            return "pontos não batem com os arremessos"
    return None if 80 <= j["posses"] <= 130 else "posses fora do normal"


def ler_nba(ev, box):
    """Jogo da NBA a partir do placar (scoreboard) e da ficha (summary) da ESPN."""
    lados = {c["homeAway"]: c for c in ev["competitions"][0]["competitors"]}
    por = {t["team"]["id"]: {s["name"]: s.get("displayValue") for s in t["statistics"]} for t in box["boxscore"]["teams"]}
    j = {"id": ev["id"], "inicio": ev["date"], "fase": (ev.get("season") or {}).get("type")}
    for l, k in (("home", "c"), ("away", "f")):
        c, v = lados[l], por[lados[l]["team"]["id"]]
        par = lambda n: [int(x) for x in v[n].split("-")]
        (fgm, fga), (tpm, tpa) = par("fieldGoalsMade-fieldGoalsAttempted"), par("threePointFieldGoalsMade-threePointFieldGoalsAttempted")
        ftm, fta = par("freeThrowsMade-freeThrowsAttempted")
        i = lambda n: int(_num(v.get(n))) if _num(v.get(n)) is not None else None
        j[k] = {"id": c["team"]["id"], "time": c["team"]["displayName"], "pts": int(c["score"]), "q": [int(x.get("value") or 0) for x in c.get("linescores", [])],
                "fgm": fgm, "fga": fga, "tpm": tpm, "tpa": tpa, "ftm": ftm, "fta": fta, "orb": i("offensiveRebounds"), "reb": i("totalRebounds"),
                "ast": i("assists"), "tov": i("totalTurnovers") if v.get("totalTurnovers") else i("turnovers")}
    ps = [j[k]["fga"] - (j[k]["orb"] or 0) + (j[k]["tov"] or 0) + 0.44 * j[k]["fta"] for k in "cf"]
    j["min"] = 48 + 5 * max(0, len(j["c"]["q"]) - 4)
    j["posses"] = round(sum(ps) / 2 * 48 / j["min"], 1)  # por 48 minutos
    return j


# ---------------------------------------------------------------- troca da ESPN pelas fontes novas (28/12/2026)
_apelido = lambda nome: nome.split()[-1].lower()
_hora = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))


def continuar_nba(evs, jogos):
    """Jogo que a base já tem (lido da ESPN) mantém o id antigo; assim o mesmo jogo não entra duas vezes na virada da fonte."""
    por = {}
    for j in jogos:
        por.setdefault((_apelido(j["c"]["time"]), _apelido(j["f"]["time"])), []).append(j)
    for e in evs:
        cs = {c["homeAway"]: _apelido(c["team"]["displayName"]) for c in e["competitions"][0]["competitors"]}
        velho = next((j for j in por.get((cs["home"], cs["away"]), []) if abs((_hora(j["inicio"]) - _hora(e["date"])).total_seconds()) <= 12 * 3600), None)
        e["novo_id"], e["id"] = e["id"], velho["id"] if velho else e["id"]
    return evs


def mesmo_time_nba(j, jogos):
    """Time com o id e o nome que a base já usa."""
    nomes = {_apelido(t["time"]): (t["id"], t["time"]) for x in jogos for t in (x["c"], x["f"])}
    for k in "cf":
        if not str(j[k]["id"]).startswith("b"):
            continue
        j[k]["id"], j[k]["time"] = nomes.get(_apelido(j[k]["time"]), (j[k]["id"], j[k]["time"]))
    return j


def continuar_fut(novos, base, todos):
    """Jogos lidos do API-Football com os ids e nomes da base. Os times são ligados pelos jogos que as duas fontes têm (mesmo horário, mesmo placar e
    nomes parecidos), da liga e das outras; time que nunca apareceu entra com o id novo."""
    import contexto
    liga, ids = {}, {}
    for n in novos:
        cand = [v for v in base if abs((_hora(v["inicio"]) - _hora(n["inicio"])).total_seconds()) <= 3 * 3600 and (v["c"]["gols"], v["f"]["gols"]) == (n["c"]["gols"], n["f"]["gols"])]
        parece = lambda v: sum(bool(contexto.achar(n[k]["time"], [v[k]["time"]]) or analista.casar(n[k]["time"], [v[k]["time"]], .6)) for k in "cf")
        notas = sorted(((parece(v), v["id"], v) for v in cand), key=lambda x: -x[0])
        if notas and notas[0][0] and (len(notas) == 1 or notas[0][0] > notas[1][0]):
            v = notas[0][2]
            ids[n["id"]] = v["id"]
            for k in "cf":
                liga.setdefault(n[k]["id"], {}).setdefault((v[k]["id"], v[k]["time"]), []).append(1)
    liga = {i: max(c, key=lambda x: len(c[x])) for i, c in liga.items()}
    nomes = {t["time"]: t["id"] for js in (base, *todos.values()) for j in js for t in (j["c"], j["f"])}
    for n in novos:
        n["id"] = ids.get(n["id"], n["id"])
        for k in "cf":
            if n[k]["id"] not in liga:    # não jogou no mês com as duas fontes: só o nome estrito
                certo = contexto.achar(n[k]["time"], list(nomes))
                liga[n[k]["id"]] = (nomes[certo], certo) if certo else (n[k]["id"], n[k]["time"])
            n[k]["id"], n[k]["time"] = liga[n[k]["id"]]
    return novos


def atualizar_nba(hoje, rel):
    arq = PASTA / "nba" / f"jogos_{temporada(hoje)}.json"
    jogos = {j["id"]: j for j in _ler(arq, [])}
    ini = f"{temporada(hoje)[:4]}10"
    evs, falhas = {}, 0
    for m in _meses_a_buscar(ini, rel["meses"].setdefault("nba " + temporada(hoje), []), hoje):
        try:
            d = _baixar(f"{API}basketball/nba/scoreboard?dates={m}&limit=1000")
        except Exception as e:
            rel["falhas"].append(f"NBA {m}: {type(e).__name__}")
            continue
        lidos = continuar_nba(d.get("events", []), jogos.values()) if espn.desligada() else d.get("events", [])
        novos = {e["id"]: e for e in lidos if (e.get("season") or {}).get("type") in (2, 3, 5) and e["status"]["type"].get("completed")}
        evs.update(novos)
        rel["_lidos"].append(("nba " + temporada(hoje), m, set(novos)))
    falta = [e for i, e in evs.items() if i not in jogos]

    def um(e):
        try:
            return e, mesmo_time_nba(ler_nba(e, _baixar(f"{API}basketball/nba/summary?event={e.get('novo_id', e['id'])}")), jogos.values()), None
        except Exception as x:
            return e, None, f"{type(x).__name__}"
    with ThreadPoolExecutor(1 if espn.desligada() else 6) as ex:  # balldontlie: poucas por minuto, uma de cada vez
        for e, j, erro in ex.map(um, falta):
            erro = erro or conferir_nba(j)
            if erro:
                falhas += 1
                rel["recusados"].append(f"NBA {e['date'][:10]} {e.get('shortName')}: {erro}")
            else:
                jogos[j["id"]] = j
    lst = sorted(jogos.values(), key=lambda j: (j["inicio"], j["id"]))
    if falta:
        _gravar(arq, lst)
    rel["nba"] = {"jogos": len(lst), "novos": len(falta) - falhas, "ultimo": lst[-1]["inicio"][:10] if lst else None}
    return lst


def _media(xs):
    return sum(xs) / len(xs) if xs else None


def resumo_nba(jogos, tid, antes=None, n=None):
    """Números do time nos jogos anteriores a `antes` (ISO); n = só os últimos n."""
    js = [j for j in jogos if tid in (j["c"]["id"], j["f"]["id"]) and (antes is None or j["inicio"] < antes)]
    js = js[-n:] if n else js
    if not js:
        return None
    eu = [(j["c"], j["f"], j) if j["c"]["id"] == tid else (j["f"], j["c"], j) for j in js]
    pos = sum(j["posses"] * j["min"] / 48 for j in js)
    s = lambda k, i=0: sum(t[i][k] for t in eu)
    return {"jogos": len(js), "vitorias": sum(a["pts"] > b["pts"] for a, b, _ in eu), "ritmo": round(_media([j["posses"] for j in js]), 1),
            "feitos": round(s("pts") / len(js), 1), "sofridos": round(s("pts", 1) / len(js), 1),
            "ataque": round(s("pts") / pos * 100, 1), "defesa": round(s("pts", 1) / pos * 100, 1), "saldo": round((s("pts") - s("pts", 1)) / pos * 100, 1),
            "efg": round((s("fgm") + 0.5 * s("tpm")) / s("fga"), 3), "efg_sofrido": round((s("fgm", 1) + 0.5 * s("tpm", 1)) / s("fga", 1), 3),
            "perdas": round(s("tov") / pos, 3), "reb_of": round(s("orb") / max(1, s("orb") + s("reb", 1) - s("orb", 1)), 3),
            "tres_tentados": round(s("tpa") / len(js), 1), "total_medio": round((s("pts") + s("pts", 1)) / len(js), 1), "ultimo": js[-1]["inicio"]}


def times_nba(jogos, hoje, rel):
    nomes = {t["id"]: t["time"] for j in jogos for t in (j["c"], j["f"])}
    fora, ok = {}, True
    if espn.desligada():
        return _times_nba_novo(jogos, hoje, rel, nomes)
    try:
        for t in _baixar(f"{API}basketball/nba/injuries").get("injuries", []):
            fora[t["displayName"]] = [{"jogador": x["athlete"]["displayName"], "situacao": x.get("status"), "desde": (x.get("date") or "")[:10]}
                                      for x in t.get("injuries", []) if x.get("athlete")]
    except Exception as e:
        ok = False
        rel["falhas"].append(f"NBA desfalques: {type(e).__name__}")
    ano = int(temporada(hoje)[:4]) + 1
    with ThreadPoolExecutor(4) as ex:
        lid = dict(zip(nomes, ex.map(lambda i: analista.principais_nba("basketball/nba", i, nomes[i], ano), nomes)))
    if sum(v is None for v in lid.values()) > 5:
        rel["falhas"].append(f"NBA líderes: {sum(v is None for v in lid.values())} times sem dado")
    return _gravar_times_nba(jogos, hoje, nomes, fora, ok, lid)


def _times_nba_novo(jogos, hoje, rel, nomes):
    """Desfalques e líderes pela balldontlie."""
    import balldontlie as b
    fora, lid = {}, dict.fromkeys(nomes)
    ls = b.desfalques(list(nomes.values()))
    if ls is None:
        rel["falhas"].append("NBA desfalques: balldontlie sem resposta")
    for l in ls or []:
        nome, _, resto = l.partition(": ")
        jog, _, sit = resto.rpartition(" - ")
        fora.setdefault(nome, []).append({"jogador": jog, "situacao": sit.partition(" (")[0], "desde": ""})
    med = b.tudo(f"/nba/v1/season_averages/general?season={temporada(hoje)[:4]}&season_type=regular&type=base")
    elenco = {p["id"]: (p.get("team") or {}).get("full_name") for p in (b.tudo("/v1/players/active") if med else None) or []}
    por = {}
    for x in med or []:
        p, s = x["player"], x["stats"]
        if elenco.get(p["id"]) and (s.get("gp") or 99) >= 3:
            por.setdefault(_apelido(elenco[p["id"]]), []).append((f"{p['first_name']} {p['last_name']}", s))
    for i, nome in nomes.items():
        js, out = por.get(_apelido(nome), []), {}
        for campo, rot, n in (("pts", "pontos", 2), ("ast", "assistências", 1), ("reb", "rebotes", 1)):
            for jog, s in sorted((x for x in js if x[1].get(campo) is not None), key=lambda x: -x[1][campo])[:n]:
                out.setdefault(jog, []).append(f"{s[campo]:.1f} {rot}")
        lid[i] = f"{nome}: " + ", ".join(f"{j} ({'; '.join(v)})" for j, v in out.items()) if out else None
    if sum(v is None for v in lid.values()) > 5:
        rel["falhas"].append(f"NBA líderes: {sum(v is None for v in lid.values())} times sem dado")
    return _gravar_times_nba(jogos, hoje, nomes, fora, ls is not None, lid)


def _gravar_times_nba(jogos, hoje, nomes, fora, ok, lid):
    velho = _ler(PASTA / "nba" / "times.json", {})
    out = {}
    for i, nome in sorted(nomes.items(), key=lambda x: x[1]):
        casa = [j for j in jogos if j["c"]["id"] == i]
        out[nome] = {"id": i, "temporada": resumo_nba(jogos, i), "ultimos_10": resumo_nba(jogos, i, n=10),
                     "em_casa": resumo_nba(casa, i), "fora": resumo_nba([j for j in jogos if j["f"]["id"] == i], i),
                     "jogos_7_dias": sum(i in (j["c"]["id"], j["f"]["id"]) and j["inicio"] >= f"{hoje - timedelta(days=7):%Y-%m-%dT%H:%M}" for j in jogos),
                     "lideres": (lid[i] or "").split(": ", 1)[-1] or (velho.get(nome) or {}).get("lideres"),
                     "desfalques": fora.get(nome, []) if ok else None}
    if out:
        _gravar(PASTA / "nba" / "times.json", out)
    if ok and fora:  # foto do dia; se rodar de novo no mesmo dia, vale a mais nova
        arq, dia = PASTA / "nba" / "desfalques.jsonl", f"{hoje - timedelta(hours=3):%Y-%m-%d}"
        ls = [l for l in (arq.read_text(encoding="utf-8").splitlines() if arq.exists() else []) if l.strip() and json.loads(l)["dia"] != dia]
        ls.append(json.dumps({"dia": dia, "em": hoje.isoformat(timespec="seconds"), "times": {t: [[x["jogador"], x["situacao"]] for x in v] for t, v in fora.items()}},
                             ensure_ascii=False, separators=(",", ":")))
        arq.write_text("\n".join(ls) + "\n", encoding="utf-8", newline="\n")
    return out


# ---------------------------------------------------------------- futebol
CAMPOS = {"chutes": "totalShots", "chutes_gol": "shotsOnTarget", "escanteios": "wonCorners", "faltas": "foulsCommitted", "posse": "possessionPct"}


def conferir_fut(j):
    c, f = j["c"], j["f"]
    if not (0 <= c["gols"] <= 20 and 0 <= f["gols"] <= 20) or c["id"] == f["id"]:
        return "placar impossível"
    if j["dados"]:
        for t in (c, f):
            if not (0 <= t["escanteios"] <= 30 and 0 <= t["chutes"] <= 60 and t["chutes_gol"] <= t["chutes"] and 0 <= t["faltas"] <= 50):
                return "estatística fora do normal"
        if not 97 <= c["posse"] + f["posse"] <= 103:
            return "posse não soma 100%"
    return None


def ler_fut(ev):
    """Jogo de futebol do scoreboard. dados=False quando a liga não publica estatística (tudo zerado): fica só o placar."""
    cp = ev["competitions"][0]
    lados = {c["homeAway"]: c for c in cp["competitors"]}
    j = {"id": ev["id"], "inicio": ev["date"], "publico": cp.get("attendance") or 0, "prorrogacao": any(x in ev["status"]["type"].get("name", "") for x in ("AET", "PEN"))}
    for l, k in (("home", "c"), ("away", "f")):
        c = lados[l]
        v = {s["name"]: _num(s.get("displayValue")) for s in c.get("statistics", [])}
        j[k] = {"id": c["team"]["id"], "time": c["team"]["displayName"], "gols": int(_num(c.get("score")) or 0), **{a: v.get(b) for a, b in CAMPOS.items()},
                "min_gols": [], "amarelos": 0, "vermelhos": 0}
        for a in ("chutes", "chutes_gol", "escanteios", "faltas"):
            j[k][a] = int(j[k][a]) if j[k][a] is not None else None
    j["dados"] = (all(j[k][a] is not None for k in "cf" for a in CAMPOS) and j["c"]["posse"] + j["f"]["posse"] > 0
                  and j["c"]["chutes"] + j["f"]["chutes"] > 0)
    lado = {j["c"]["id"]: "c", j["f"]["id"]: "f"}
    for d in cp.get("details", []):
        k = lado.get((d.get("team") or {}).get("id"))
        if not k or d.get("shootout"):
            continue
        m = re.match(r"(\d+)", (d.get("clock") or {}).get("displayValue") or "")
        if d.get("scoringPlay") and m:
            j[k]["min_gols"].append(int(m.group(1)))
        j[k]["amarelos"] += bool(d.get("yellowCard"))
        j[k]["vermelhos"] += bool(d.get("redCard"))
    if not j["dados"]:
        for k in "cf":
            for a in CAMPOS:
                j[k][a] = None
    return j


def ligas_fut():
    return {v.split("/")[1]: v for v in analista.ESPN.values() if v.startswith("soccer/")}


def atualizar_fut(hoje, rel):
    pedidos = [(l, m) for l in ligas_fut() for m in _meses_a_buscar(INICIO_FUT, rel["meses"].setdefault(l, []), hoje)]

    def um(p):
        if espn.desligada():
            time.sleep(PAUSA_FUT)
        try:
            return p, _baixar(f"{API}soccer/{p[0]}/scoreboard?dates={p[1]}&limit=1000").get("events", []), None
        except Exception as e:
            return p, [], f"{type(e).__name__} {getattr(e, 'code', '')}".strip()
    novos, tot = {}, 0
    with ThreadPoolExecutor(1 if espn.desligada() else 5) as ex:
        for (l, m), evs, erro in ex.map(um, pedidos):
            if erro:
                rel["falhas"].append(f"{l} {m}: {erro}")
                continue
            rel["_lidos"].append((l, m, set()))
            for e in evs:
                if not e["status"]["type"].get("completed") or e["status"]["type"].get("name") in ("STATUS_ABANDONED", "STATUS_CANCELED", "STATUS_POSTPONED", "STATUS_FORFEIT"):
                    continue
                try:
                    j = ler_fut(e)
                    erro = conferir_fut(j)
                except Exception as x:
                    erro = type(x).__name__
                if erro:
                    rel["recusados"].append(f"{l} {e['date'][:10]} {e.get('shortName')}: {erro}")
                else:
                    novos.setdefault((l, j["inicio"][:4]), {})[j["id"]] = j
    if espn.desligada() and novos:
        guardados = jogos_fut(recarregar=True)
        for l in {l for l, _ in novos}:
            continuar_fut([j for (x, _), js in novos.items() if x == l for j in js.values()], guardados.get(l, []), guardados)
        novos = {k: {j["id"]: j for j in js.values()} for k, js in novos.items()}
    for (l, ano), js in novos.items():
        arq = PASTA / "futebol" / "jogos" / f"{l}_{ano}.json"
        velho = {j["id"]: j for j in _ler(arq, [])}
        # jogo que já tinha estatística não perde os números se a ESPN voltar vazia
        junto = {**velho, **{i: j for i, j in js.items() if j["dados"] or not (velho.get(i) or {}).get("dados")}}
        if junto != velho:
            _gravar(arq, sorted(junto.values(), key=lambda j: (j["inicio"], j["id"])))
            tot += len(junto) - len(velho)
    todos = jogos_fut(recarregar=True)
    rel["futebol"] = {"jogos": sum(map(len, todos.values())), "com_estatistica": sum(j["dados"] for v in todos.values() for j in v), "novos": tot,
                      "ligas": {l: [len(v), sum(j["dados"] for j in v)] for l, v in sorted(todos.items())}}
    return todos


def jogos_fut(recarregar=False):
    if recarregar or "fut" not in _MEM:
        d = {}
        for a in sorted((PASTA / "futebol" / "jogos").glob("*.json")):
            d.setdefault(a.stem.rsplit("_", 1)[0], []).extend(_ler(a, []))
        _MEM["fut"] = d
    return _MEM["fut"]


def resumo_fut(jogos, tid, lado=None, antes=None, n=None):
    """Médias do time (e dos adversários, em *_contra). lado 'c'/'f' = só em casa/fora. Jogo com prorrogação não entra."""
    js = [j for j in jogos if not j["prorrogacao"] and (antes is None or j["inicio"] < antes)
          and tid in ([j[lado]["id"]] if lado else (j["c"]["id"], j["f"]["id"]))]
    js = sorted(js, key=lambda j: j["inicio"])[-n:] if n else js
    if not js:
        return None
    par = lambda lst: [(j["c"], j["f"]) if j["c"]["id"] == tid else (j["f"], j["c"]) for j in lst]
    out, com = {"jogos": len(js)}, [j for j in js if j["dados"]]
    out.update(gols=round(_media([a["gols"] for a, _ in par(js)]), 2), gols_contra=round(_media([b["gols"] for _, b in par(js)]), 2), com_dados=len(com))
    if com:
        for k in CAMPOS:
            out[k] = round(_media([a[k] for a, _ in par(com)]), 1)
            if k != "posse":
                out[k + "_contra"] = round(_media([b[k] for _, b in par(com)]), 1)
    return out


def times_fut(todos):
    out = {}
    for l, js in sorted(todos.items()):
        nomes = {t["id"]: t["time"] for j in js for t in (j["c"], j["f"])}
        out[l] = {n: {"id": i, "geral": resumo_fut(js, i), "em_casa": resumo_fut(js, i, "c"), "fora": resumo_fut(js, i, "f"), "ultimos_10": resumo_fut(js, i, n=10)}
                  for i, n in sorted(nomes.items(), key=lambda x: x[1])}
    _gravar(PASTA / "futebol" / "times.json", out)
    return out


# ---------------------------------------------------------------- perfis (futebol_perfil.py e nba_perfil.py)
def _em_dia(marca):
    """A base serve no lugar do calendário da ESPN? Só se foi atualizada depois da última noite de jogos (4h de Brasília) e sem falha em
    `marca` (liga). Senão os perfis usam a ESPN, como antes. Desligar: "perfil_base": false no config.json."""
    if not os.environ.get("STATS_PASTA"):
        return False
    i, agora = _ler(PASTA / "indice.json", {}), datetime.now(timezone.utc)
    if not _ler(Path(__file__).resolve().parent / "config.json", {}).get("perfil_base", True):
        return False
    virada = agora.replace(hour=espn.VIRA, minute=0, second=0, microsecond=0)
    virada -= timedelta(days=agora < virada) + timedelta(days=3 if espn.desligada() else 0)  # modelo novo: base de até 3 dias vale mais que gastar a cota do ao vivo
    try:
        return virada <= datetime.fromisoformat(i["atualizado"]) <= agora and not any(x.startswith((marca + " ", "ERRO")) for x in i["falhas"])
    except (KeyError, TypeError, ValueError):
        return False


def perfil_fut(liga, desde):
    """Jogos da liga no formato de futebol_perfil._jogos, a partir de `desde`; None se a base não serve."""
    lg = liga.partition("soccer/")[2]
    if not lg or f"{desde:%Y%m}" < INICIO_FUT or not _em_dia(lg):
        return None
    js = sorted((j for j in jogos_fut().get(lg, []) if j["inicio"] >= f"{desde:%Y-%m-%d}"), key=lambda j: j["inicio"])
    return [(j["inicio"][:10], j["c"]["time"], j["f"]["time"], j["c"]["gols"], j["f"]["gols"], j.get("publico") or 0, j["c"]["min_gols"], j["f"]["min_gols"]) for j in js] or None


def perfil_nba():
    """Jogos da temporada regular no formato de nba_perfil._jogos; None se a base não serve."""
    if not _em_dia("NBA"):
        return None
    js = _ler(PASTA / "nba" / f"jogos_{temporada(datetime.now(timezone.utc))}.json", [])
    q = lambda t: [float(x) for x in t["q"][:4]]
    return [(j["inicio"][:10], j["c"]["time"], j["f"]["time"], q(j["c"]), q(j["f"])) for j in js if j["fase"] == 2 and min(len(j[k]["q"]) for k in "cf") >= 4] or None


# ---------------------------------------------------------------- leitura (IA e estudos)
def _id(nome, js):
    import contexto
    nomes = {t["time"]: t["id"] for j in js for t in (j["c"], j["f"])}
    k = contexto.achar(nome, list(nomes)) or analista.casar(nome, list(nomes), 0.8)
    return nomes.get(k), k


def lideres(a):
    """["Time: Jogador (28.0 pontos), ..."] dos dois times da NBA, da foto diária da base. Time sem dado fica de fora."""
    ts = _ler(PASTA / "nba" / "times.json", {})
    k = {n: next((t for t in ts if t.split()[-1] == n.split()[-1]), None) for n in (a["casa_time"], a["fora_time"])}
    return [f"{n}: {ts[t]['lideres']}" for n, t in k.items() if t and ts[t].get("lideres")]


def linhas_ia(a):
    """Até 1 linha por time com os números da base, só com jogos anteriores ao da aposta. [] se não houver dado."""
    antes, out = a["inicio"].replace(":00Z", "Z") if a["inicio"].count(":") == 2 else a["inicio"], []
    if a.get("sport_key") == "basketball_nba":
        ini = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00"))
        js = _MEM.setdefault("nba " + temporada(ini), _ler(PASTA / "nba" / f"jogos_{temporada(ini)}.json", []))
        for nome in (a["casa_time"], a["fora_time"]):
            tid, k = _id(nome, js)
            t, u = (resumo_nba(js, tid, antes), resumo_nba(js, tid, antes, 10)) if tid else (None, None)
            if u and u["jogos"] >= 5:
                out.append(f"{k}, últimos {u['jogos']}: {u['vitorias']}V, ritmo {u['ritmo']} (temporada {t['ritmo']}), ataque {u['ataque']} ({t['ataque']}), "
                           f"defesa {u['defesa']} ({t['defesa']}) por 100 posses, eFG {u['efg']:.1%} (sofre {u['efg_sofrido']:.1%}), total médio {u['total_medio']} pts")
        return out
    lg = (analista.ESPN.get(a.get("sport_key", "")) or "").partition("soccer/")[2]
    todos = jogos_fut() if lg else {}
    for nome, lado, rot in ((a["casa_time"], "c", "em casa"), (a["fora_time"], "f", "fora")):
        tid, k = _id(nome, todos.get(lg, []))
        if not tid:
            continue
        js = [j for v in todos.values() for j in v if tid in (j["c"]["id"], j["f"]["id"])]  # liga e copas
        r = resumo_fut(js, tid, lado, antes, 10)
        if r and r["com_dados"] >= 3:
            out.append(f"{k} {rot}, últimos {r['jogos']} (liga e copas): gols {r['gols']}x{r['gols_contra']}, chutes {r['chutes']}x{r['chutes_contra']}, "
                       f"no gol {r['chutes_gol']}x{r['chutes_gol_contra']}, escanteios {r['escanteios']}x{r['escanteios_contra']}, faltas {r['faltas']}x{r['faltas_contra']}, posse {r['posse']:.0f}%")
    return out


def main():
    hoje = datetime.now(timezone.utc)
    if espn.desligada():
        import api_futebol
        import balldontlie
        import bot
        if not (api_futebol.chave() and balldontlie._chave()):
            print("base de stats: sem ESPN, quem atualiza é o workflow base_stats.yml do radardorafa; nada a fazer aqui")
            return
        bot.carregar_config()
        balldontlie.ESPERA[0] = True
    ant = _ler(PASTA / "indice.json", {})
    rel = {"atualizado": hoje.isoformat(timespec="seconds"), "meses": ant.get("meses", {}), "falhas": [], "recusados": [], "_lidos": []}
    for nome, f in (("NBA", lambda: times_nba(atualizar_nba(hoje, rel), hoje, rel)), ("futebol", lambda: times_fut(atualizar_fut(hoje, rel)))):
        try:
            f()
        except Exception as e:  # um esporte com problema não derruba o outro
            rel["falhas"].append(f"ERRO {nome}: {type(e).__name__} {e}")
    recente, tem = f"{hoje - timedelta(days=5):%Y%m}", {j["id"] for a in (PASTA / "nba").glob("jogos_*.json") for j in _ler(a, [])}
    for k, m, ids in rel.pop("_lidos"):  # mês encerrado só é dado como lido se nenhum jogo da NBA ficou para trás
        if m < recente and ids <= tem and m not in rel["meses"][k]:
            rel["meses"][k].append(m)
    rel["recusados"], n = rel["recusados"][:60], len(rel["recusados"])
    _gravar(PASTA / "indice.json", rel)
    print(f"base de stats: NBA {rel.get('nba')} | futebol { {k: v for k, v in (rel.get('futebol') or {}).items() if k != 'ligas'} } | recusados {n} | falhas {len(rel['falhas'])}", flush=True)
    for x in rel["falhas"][:20] + rel["recusados"][:20]:
        print("  ", x)
    if espn.desligada():
        import aviso_dono
        aviso_dono.fontes_paradas()
    if not (rel.get("nba") or {}).get("jogos") or not (rel.get("futebol") or {}).get("jogos") or any(x.startswith("ERRO") for x in rel["falhas"]):
        sys.exit("ERRO base de stats: rodada incompleta")


if __name__ == "__main__":
    import pausa
    if pausa.resta() and "--agora" not in sys.argv:  # volta.py pede a base antes de os robôs voltarem
        sys.exit(print("robôs em pausa programada: base de stats não atualizada"))
    espn.INTERVALO[0] = 0.4  # baixa muito de uma vez: mais devagar
    main()
