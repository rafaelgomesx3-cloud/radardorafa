"""Teste da PLACA DE ACRÉSCIMOS, em MODO SOMBRA (pedido do usuário, 25/12/2026): anota a odd da Unibet para mais um gol e mais um canto
no tempo, minuto a minuto ANTES da placa (com a nossa previsão do acréscimo) e depois que ela sobe, e o resultado. Sem alerta, sem aposta,
fora do site e do lucro.

Perguntas: (1) ANTECIPAÇÃO (ideia do usuário: "o que vai gerar lucro é a antecipação"): entrar antes da placa quando a previsão é alta dá
lucro, e a odd cai quando ela sobe? (2) a Unibet demora a ajustar depois da placa? No histórico (1.176 jogos da ESPN, backtest/gols_acrescimo.py) a placa separa
bem os jogos: no fim, 3-4 min = gol em 13% e canto em 37%; 7+ min = 29% e 66%. A chance daqui usa as taxas por minuto medidas lá.
Aproveita as odds que o monitor já leu na volta (canto limite); consulta nova, só 1 por jogo e tempo, logo que a placa aparece.
Resumo: python placa.py"""
import json
import math
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import canto_limite
import espn

ARQ = Path(__file__).resolve().parent / "dados" / "placa.json"
TAXA = {"gol": {"1T": .0325, "FT": .0399}, "canto": canto_limite.TAXA_ACR}  # por minuto anunciado
NORMAL = {"1T": .0296, "FT": .0341}  # gols por minuto nos 15 min antes do acréscimo
PREV_ALTA = canto_limite.ACR_BOM  # previsão alta: 3+ no 1º tempo, 5+ no fim
CAMPO = {("gol", "1T"): "gols_1t", ("gol", "FT"): "gols", ("canto", "1T"): "escanteios_1t", ("canto", "FT"): "escanteios"}


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(plan):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


def _tempo(v):
    """O tempo em que a placa já subiu e o jogo ainda corre, ou None."""
    t = canto_limite.PERIODO.get(v.get("per"))
    if not t or v.get("corre") is False or v["min"] < canto_limite.MIN_FIM[t] - 1 or t not in canto_limite.NARRACAO.get(v["id"], {}).get("placa", {}):
        return None
    return t if canto_limite._resta_placa(v, t) > 0 else None


def _antes(v):
    """(tempo, acréscimo previsto) nos minutos finais, antes da placa; None fora deles ou sem narração para prever."""
    t = canto_limite.na_janela(v)
    a = t and canto_limite.acrescimo(v, t)
    return (t, a[0]) if a and a[1] == "previsto" else None


def _leitura(v, t, K, previsto=None):
    if previsto is None:
        resta, seg = canto_limite._resta_placa(v, t), round(time.monotonic() - canto_limite.NARRACAO[v["id"]]["placa"][t][1])
    else:
        resta, seg = previsto + max(canto_limite.MIN_FIM[t] - v["min"], 0), None
    jogados = {"gol": sum(v["placar"]), "canto": None if None in (v.get("cantos") or [None]) else sum(v["cantos"])}
    x = {"hora": datetime.now(timezone.utc).isoformat()[:19], "min": v["min"], "resta": round(resta, 1), "seg_da_placa": seg, "previsto": previsto}
    for q in ("gol", "canto"):
        n = jogados[q]
        odd = None if n is None else ((K.get(CAMPO[q, t]) or {}).get(n + 0.5) or {}).get("Over")
        if previsto is None:
            pj = 1 - math.exp(-TAXA[q][t] * resta)
        elif q == "gol":
            pj = 1 - math.exp(-TAXA[q][t] * previsto - NORMAL[t] * (resta - previsto))
        else:
            pj = canto_limite.chance(v, t, None)[0]
        x[q] = {"ate": n, "odd": odd, "chance": round(pj, 3), "ev": None if not odd else round(pj * odd - 1, 3)}
    return x


def rodar(cfg, vistos, prontas, consultar):
    """vistos: jogos da última lista (fotos_cantos.VISTOS); prontas: odds da Unibet já lidas nesta volta."""
    if not cfg.get("placa_sombra", True):
        return 0
    jogos = [(v, t, None) for v in list(vistos.values()) if (t := _tempo(v))]
    jogos += [(v, *a) for v in list(vistos.values()) if v["id"] in prontas and not _tempo(v) and (a := _antes(v))]  # antes da placa: só o que já foi lido
    if not jogos:
        return 0
    plan, n = ler(), 0
    for v, t, previsto in jogos:
        chave = f"k{v['id']}"
        p = next((p for p in plan if p["evento_id"] == chave and p["tempo"] == t), None)
        K = prontas.get(v["id"])
        if K is None and not (p and p["placa"]):
            K = consultar(v["id"])
        nova = previsto is None and not (p and p["placa"])  # a placa acabou de subir
        if K is None or (p and p["leituras"][-1]["min"] == v["min"] and not nova):
            continue
        if p is None:
            casa, fora = v["jogo"].split(" x ", 1)
            p = {"evento_id": chave, "esporte": "Futebol", "liga": v["liga"], "sport_key": canto_limite.SPORT.get(v["liga"], ""), "jogo": v["jogo"], "casa_time": casa, "fora_time": fora,
                 "inicio": v["inicio"], "tempo": t, "placa": None, "leituras": [], "resultado": "pendente"}
            plan.append(p)
        x = _leitura(v, t, K, previsto)
        if nova:
            p["placa"] = canto_limite.NARRACAO[v["id"]]["placa"][t][0]
        p["leituras"].append(x)
        n += 1
        if nova:
            print(f"placa (sombra): {p['jogo']} {t} +{p['placa']} | gol @ {x['gol']['odd']} chance {x['gol']['chance']:.0%} | canto @ {x['canto']['odd']} chance {x['canto']['chance']:.0%}", flush=True)
    if n:
        _salvar(plan)
    return n


def gols_do_jogo(s):
    """{"1T": n, "FT": n} pelo placar de cada tempo (sem prorrogação), ou {} se não houver."""
    try:
        ls = [[int(float(x["displayValue"])) for x in c["linescores"][:2]] for c in s["header"]["competitions"][0]["competitors"]]
        return {"1T": ls[0][0] + ls[1][0], "FT": sum(map(sum, ls))} if len(ls) == 2 and all(len(x) == 2 for x in ls) else {}
    except (KeyError, IndexError, ValueError, TypeError):
        return {}


def liquidar(agora=None):
    import analista
    import fotos_cantos
    plan, agora, n = ler(), agora or datetime.now(timezone.utc), 0
    for p in plan:
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        if p["resultado"] != "pendente" or agora < ini + timedelta(hours=2):
            continue
        s = None
        try:
            liga, eid = analista.espn_evento(p)
            if eid:
                s = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
                if s["header"]["competitions"][0]["status"]["type"].get("completed") is not True:
                    s = None
        except Exception:
            s = None
        fim = {"gol": gols_do_jogo(s).get(p["tempo"]) if s else None, "canto": canto_limite.cantos_do_jogo(s)[p["tempo"]] if s else None}
        if fim["canto"] is None:
            fim["canto"] = fotos_cantos.cantos_vistos(p["evento_id"], p["tempo"])
        velho = agora > ini + timedelta(days=2) and not espn.falhando()
        if fim["gol"] is None or (fim["canto"] is None and not velho):
            if velho:
                p["resultado"] = "sem placar"
                n += 1
            continue
        p.update(fim=fim, resultado="conferido")
        for x in p["leituras"]:
            for q in ("gol", "canto"):
                x[q]["saiu"] = None if fim[q] is None or x[q]["ate"] is None else fim[q] > x[q]["ate"]
        n += 1
    if n:
        _salvar(plan)
    return n


def _placar_de(nome, xs):
    g = [x for x in xs if x and x["odd"] and x.get("saiu") is not None]
    if not g:
        return []
    lucro = sum(x["odd"] - 1 if x["saiu"] else -1 for x in g)
    return [f"     {nome}: {sum(x['saiu'] for x in g)}V {sum(not x['saiu'] for x in g)}D, {lucro:+.2f} un (1 un por entrada), ROI {100 * lucro / len(g):+.0f}%, odd média {sum(x['odd'] for x in g) / len(g):.2f}"]


def resumo():
    plan = ler()
    out = [f"PLACA DE ACRÉSCIMOS (sombra): {len(plan)} tempo(s) de jogo, {sum(bool(p['placa']) for p in plan)} com placa vista, {sum(p['resultado'] == 'pendente' for p in plan)} pendente(s)"]
    for q in ("gol", "canto"):
        for t in ("1T", "FT"):
            ps = [p for p in plan if p["tempo"] == t]
            antes = [([x for x in p["leituras"] if x["previsto"] is not None], p) for p in ps]
            depois = [next((x[q] for x in p["leituras"] if x["previsto"] is None), None) for p in ps]
            if not ps:
                continue
            out.append(f"  mais um {q}, {'1º tempo' if t == '1T' else 'fim do jogo'}:")
            alta = lambda x: x["previsto"] >= PREV_ALTA[t]
            # 1 entrada por tempo de jogo: a primeira leitura que cumpre a condição
            prim = lambda f: [next((x[q] for x in a if x[q]["odd"] and f(x)), None) for a, _ in antes]
            out += _placar_de(f"ANTES da placa, previsão alta ({PREV_ALTA[t]}+)", prim(alta))
            out += _placar_de("ANTES da placa, previsão alta e EV >= 5%", prim(lambda x: alta(x) and x[q]["ev"] >= .05))
            out += _placar_de("ANTES da placa, previsão baixa", prim(lambda x: not alta(x)))
            out += _placar_de("logo DEPOIS da placa", depois)
            out += _placar_de("logo DEPOIS da placa, EV >= 5%", [x for x in depois if x and x["ev"] is not None and x["ev"] >= .05])
            par = [(a[-1][q], d) for (a, _), d in zip(antes, depois) if a and d and alta(a[-1]) and a[-1][q]["odd"] and d["odd"] and a[-1][q]["ate"] == d["ate"]]
            if par:
                out.append(f"     quando a placa subiu (previsão alta): odd média {sum(a['odd'] for a, _ in par) / len(par):.2f} -> {sum(d['odd'] for _, d in par) / len(par):.2f}, caiu em {sum(d['odd'] < a['odd'] for a, d in par)} de {len(par)}")
            out.append(f"     com odd logo após a placa: {sum(bool(d and d['odd']) for d in depois)} de {sum(d is not None for d in depois)}")
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
