"""Canto limite (Over meio canto acima do atual, no fim de cada tempo): TESTE SILENCIOSO, sem Telegram, fora do lucro e do site.

Ideia vinda de um texto sobre o CornerPro, refeita com dados: a chance sai de 1.261 jogos de 15 ligas (ESPN, set a dez/2026, minuto
de cada canto) e a aposta só é anotada se a odd da Unibet pagar mais que ela. A regra original (casa empatando ou perdendo e
pressionando) não se confirmou: +2,9 pts (±3,6) no 1º tempo e +1,0 (±3,9) no fim. A que se confirmou foi, só no fim do jogo,
quem perde por 1 gol pressionando mais, casa ou fora: +8,7 pts (±5,4), igual nas duas metades da amostra. Aqui entra com +5."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_canto_limite.json"
# chance de sair pelo menos mais 1 canto até o fim do tempo, depois do minuto da chave (minuto da narração)
BASE = {"1T": {31: .826, 32: .807, 33: .793, 34: .769, 35: .744, 36: .708, 37: .680, 38: .646, 39: .603, 40: .556, 41: .508,
               42: .446, 43: .392, 44: .317},
        "FT": {79: .826, 80: .809, 81: .791, 82: .767, 83: .733, 84: .703, 85: .674, 86: .645, 87: .619, 88: .562, 89: .512}}
BONUS = 0.05
PERIODO = {"FIRST_HALF": "1T", "SECOND_HALF": "FT"}
SPORT = {l[0]: l[3] for l in coletor.LIGAS}


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(plan):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


def na_janela(v):
    """O relógio da Unibet marca minutos completos: 41 = 42º minuto em andamento, que na narração é 42'."""
    t = PERIODO.get(v.get("per"))
    return t if t and v["min"] + 1 in BASE[t] else None


def chance(v, tempo, mom):
    """(probabilidade de mais 1 canto, motivo). `mom`: últimos 10 minutos (aovivo.momento)."""
    p, (gc, gf) = BASE[tempo][v["min"] + 1], v["placar"]
    if tempo == "FT" and abs(gc - gf) == 1 and mom and mom.get("chutes_c") is not None and mom.get("chutes_f") is not None:
        pr = {l: mom[f"chutes_{l}"] + (mom.get(f"cantos_{l}") or 0) for l in "cf"}
        a, b = ("c", "f") if gc < gf else ("f", "c")
        if pr[a] > pr[b]:
            return p + BONUS, "quem perde por 1 pressiona"
    return p, "média do minuto"


def avaliar(cfg, v, K, mom, plan):
    """Aposta anotada, ou None. Uma por jogo e tempo: a primeira em que a odd paga."""
    tempo = na_janela(v)
    if not tempo or not K or not v.get("cantos") or None in v["cantos"]:
        return None
    if any(v.get("verm") or []) or abs(v["placar"][0] - v["placar"][1]) >= 3:
        return None  # expulsão ou jogo decidido: mesma regra do resto do ao vivo
    linha = sum(v["cantos"]) + 0.5
    odd = ((K.get("escanteios_1t" if tempo == "1T" else "escanteios") or {}).get(linha) or {}).get("Over")
    if not odd or not cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5):
        return None
    p, motivo = chance(v, tempo, mom)
    ev = p * odd - 1
    if not cfg.get("canto_limite_ev_minimo", 0.05) <= ev <= cfg.get("desajuste_ev_maximo", 0.25):
        return None
    ident = f"k{v['id']}"
    if any(x["evento_id"] == ident and x["tempo"] == tempo for x in plan):
        return None
    casa, fora = v["jogo"].split(" x ", 1)
    return {"detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"), "inicio": v["inicio"], "esporte": "Futebol",
            "liga": v["liga"], "sport_key": SPORT.get(v["liga"], ""), "evento_id": ident, "jogo": v["jogo"], "casa_time": casa,
            "fora_time": fora, "mercado": "canto_limite", "tempo": tempo, "selecao": f"Over {linha:g}", "linha": linha, "odd": odd,
            "odd_justa": round(1 / p, 3), "prob": round(p, 3), "ev": round(ev, 4), "motivo": motivo, "minuto": v["min"],
            "placar_alerta": f"{v['placar'][0]} x {v['placar'][1]}", "resultado": "pendente", "lucro_unidade": 0.0}


def rodar(cfg, fotos, momento):
    """`fotos`: [(leitura, odds da Unibet)] desta volta."""
    if not cfg.get("canto_limite", True):
        return 0
    fotos = [(v, K) for v, K in fotos if K and na_janela(v)]
    if not fotos:
        return 0
    plan, n = ler(), 0
    for v, K in fotos:
        a = avaliar(cfg, v, K, momento(v["id"]), plan)
        if a:
            plan.append(a)
            n += 1
            print(f"canto limite (teste, sem alerta): {a['jogo']} {a['minuto']}' {a['selecao']} {a['tempo']} @ {a['odd']} EV {a['ev']:.1%}", flush=True)
    if n:
        _salvar(plan)
    return n


def cantos_do_jogo(s):
    """{"1T": n ou None, "FT": n ou None} do resumo da ESPN. O 1º tempo só vale se a narração bater com o total oficial."""
    tot = [next((float(x["displayValue"]) for x in t.get("statistics", []) if x.get("name") == "wonCorners"), None)
           for t in s.get("boxscore", {}).get("teams", [])]
    tot = int(sum(tot)) if len(tot) == 2 and None not in tot else None
    mins = [re.match(r"\d+", (c.get("time") or {}).get("displayValue") or "") for c in s.get("commentary") or []
            if (c.get("text") or "").startswith("Corner,")]
    ok = tot is not None and len(mins) == tot and all(mins)
    return {"FT": tot, "1T": sum(int(m[0]) <= 45 for m in mins) if ok else None}


def liquidar(agora=None):
    import analista
    plan, agora, n = ler(), agora or datetime.now(timezone.utc), 0
    for p in plan:
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        if p["resultado"] != "pendente" or agora < ini + timedelta(hours=2):
            continue
        total = None
        try:
            liga, eid = analista.espn_evento(p)
            if eid:
                s = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}"))
                if s["header"]["competitions"][0]["status"]["type"].get("completed") is True:
                    total = cantos_do_jogo(s)[p["tempo"]]
        except Exception:
            pass
        if total is not None:
            g = total > p["linha"]
            p.update(cantos=total, resultado="ganhou" if g else "perdeu", lucro_unidade=round(p["odd"] - 1, 3) if g else -1.0)
            n += 1
        elif agora > ini + timedelta(days=2):
            p["resultado"] = "sem placar"
            n += 1
    if n:
        _salvar(plan)
    return n


def resumo():
    plan = ler()
    out = [("", False), ("CANTO LIMITE (teste silencioso, 1 un fixa, não apostado):", True)]
    if not plan:
        return out + [("  nenhum ainda", False)]
    def txt(ps):
        f = [p for p in ps if p["resultado"] in ("ganhou", "perdeu")]
        if not f:
            return f"{len(ps)} anotada(s), sem resultado"
        v, lu = sum(p["resultado"] == "ganhou" for p in f), sum(p["lucro_unidade"] for p in f)
        return (f"{v}V {len(f) - v}D | {lu:+.2f} un | ROI {lu / len(f) * 100:+.1f}% | acerto {v / len(f):.0%} x previsto "
                f"{sum(p['prob'] for p in f) / len(f):.0%} | {len(ps) - len(f)} sem resultado")
    out.append(("  Tudo: " + txt(plan), False))
    for campo, nomes in (("tempo", {"1T": "1º tempo", "FT": "Fim do jogo"}), ("motivo", {})):
        for k in sorted({p[campo] for p in plan}):
            out.append((f"  {nomes.get(k, k)}: " + txt([p for p in plan if p[campo] == k]), False))
    return out
