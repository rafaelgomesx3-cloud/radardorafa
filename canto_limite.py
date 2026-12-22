"""Canto limite (Over meio canto acima do atual, no fim de cada tempo). Desde 22/12/2026 alerta no Telegram (config canto_limite_alerta),
pelas mesmas regras dos outros alertas ao vivo (aovivo.despachar). Esta planilha guarda tudo, inclusive o que os tetos barraram.

Ideia vinda de um texto sobre o CornerPro, refeita com dados: a chance sai de 1.261 jogos de 15 ligas (ESPN, set a dez/2026, minuto
de cada canto) e a aposta só é anotada se a odd da Unibet pagar mais que ela. A regra original (casa empatando ou perdendo e
pressionando) não se confirmou: +2,9 pts (±3,6) no 1º tempo e +1,0 (±3,9) no fim. A que se confirmou foi, só no fim do jogo,
quem perde por 1 gol pressionando mais, casa ou fora: +8,7 pts (±5,4), igual nas duas metades da amostra. Aqui entra com +5.

Acréscimos (medidos nos mesmos jogos): antes da placa, a previsão sai das paradas do tempo (lesão, VAR, substituição, gol) e mexe na
chance; depois da placa, vale o acréscimo anunciado, descontado o que já passou."""
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_canto_limite.json"
# chance de sair pelo menos mais 1 canto até o fim do tempo, depois do minuto da chave (minuto da narração)
BASE = {"1T": {31: .826, 32: .807, 33: .793, 34: .769, 35: .744, 36: .708, 37: .680, 38: .646, 39: .603, 40: .556, 41: .508,
               42: .446, 43: .392, 44: .317},
        "FT": {79: .826, 80: .809, 81: .791, 82: .767, 83: .733, 84: .703, 85: .674, 86: .645, 87: .619, 88: .562, 89: .512}}
BONUS = 0.05
# acréscimo previsto = constante do minuto + pesos das paradas; EFEITO = quanto cada minuto acima da média acelera o canto
MIN_FIM = {"1T": 45, "FT": 90}
ACR_CONST = {"1T": {32: 1.91, 33: 1.87, 34: 1.82, 35: 1.8, 36: 1.76, 37: 1.72, 38: 1.69, 39: 1.65, 40: 1.62, 41: 1.58, 42: 1.55, 43: 1.52, 44: 1.49},
             "FT": {80: 3.62, 81: 3.6, 82: 3.58, 83: 3.56, 84: 3.54, 85: 3.52, 86: 3.5, 87: 3.48, 88: 3.45, 89: 3.44}}
ACR_PESOS = {"1T": {"parado": .70, "paradas": .20, "subs": .24, "var": 1.76, "gols": .30, "dif1": -.41},
             "FT": {"parado": .56, "paradas": .12, "subs": 0, "var": 1.20, "gols": .09, "dif1": .51}}
ACR_MEDIA = {"1T": 2.49, "FT": 4.73}
EFEITO = {"1T": .135, "FT": .12}
TAXA_ACR = {"1T": .1175, "FT": .1325}  # chance por minuto anunciado: 1 - exp(-taxa x minutos)
FILA = []      # entradas desta volta, à espera do envio
NARRACAO = {}  # evento -> {"lances": [(tipo, minuto, minuto de acréscimo)], "placa": {"1T": (minutos, relógio em que foi vista)}}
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


def narracao(evento_id, comentarios):
    """Guarda as paradas e a placa de acréscimos da narração da ESPN (a mesma já lida pelo monitor; não gera consulta)."""
    lances, n = [], NARRACAO.setdefault(evento_id, {"lances": [], "placa": {}})
    for c in comentarios or []:
        m = re.match(r"(\d+)'(?:\+(\d+))?", (c.get("time") or {}).get("displayValue") or "")
        if not m:
            continue
        t, x, y = (c.get("text") or "").lower(), int(m[1]), int(m[2] or 0)
        placa = re.search(r"announced (\d+) minutes?", t)
        if placa:
            if x in (45, 90):
                n["placa"].setdefault("1T" if x == 45 else "FT", (min(int(placa[1]), 12), time.monotonic()))
            continue
        tipo = ("volta" if t.startswith("delay over") else "para" if "delay" in t else "sub" if t.startswith("substitution")
                else "var" if "var " in t[:12] else "gol" if t.startswith(("goal!", "own goal")) else None)
        if tipo:
            lances.append((tipo, x, y))
    n["lances"] = lances


def acrescimo(v, tempo):
    """(minutos previstos ou anunciados, "previsto"|"anunciado"), ou None sem narração."""
    n = NARRACAO.get(v["id"])
    if not n:
        return None
    if tempo in n["placa"]:
        return n["placa"][tempo][0], "anunciado"
    T, ini = v["min"] + 1, 0 if tempo == "1T" else 45
    if not n["lances"] or T not in ACR_CONST[tempo]:
        return None
    ls = [(k, x) for k, x, y in sorted(n["lances"], key=lambda l: l[1:]) if ini < x <= T and not (tempo == "1T" and y)]
    parado, desde = 0, None
    for k, x in ls:
        if k == "para" and desde is None:
            desde = x
        elif k == "volta" and desde is not None:
            parado, desde = parado + min(x - desde, 12), None
    if desde is not None:
        parado += min(T - desde, 12)
    q = lambda k: sum(l[0] == k for l in ls)
    f = {"parado": parado, "paradas": q("para"), "subs": q("sub"), "var": q("var"), "gols": q("gol"),
         "dif1": abs(v["placar"][0] - v["placar"][1]) <= 1}
    return round(min(ACR_CONST[tempo][T] + sum(p * f[k] for k, p in ACR_PESOS[tempo].items()), 12), 1), "previsto"


def _resta_placa(v, tempo):
    """Minutos que faltam do acréscimo anunciado. Conta o maior entre o relógio do jogo e o tempo desde que a placa foi vista."""
    minutos, vista = NARRACAO[v["id"]]["placa"][tempo]
    jogo = max(0, v["min"] - MIN_FIM[tempo] + 1)
    return minutos - max(jogo, (time.monotonic() - vista) / 60)


def na_janela(v):
    """O relógio da Unibet marca minutos completos: 41 = 42º minuto em andamento, que na narração é 42'."""
    t = PERIODO.get(v.get("per"))
    if not t or v.get("corre") is False:
        return None  # intervalo, fim ou jogo parado
    if v["min"] >= MIN_FIM[t] - 1:  # nos acréscimos só com a placa conhecida
        return t if t in NARRACAO.get(v["id"], {}).get("placa", {}) and _resta_placa(v, t) > 0 else None
    return t if v["min"] + 1 in BASE[t] else None


def chance(v, tempo, mom):
    """(probabilidade de mais 1 canto, motivo). `mom`: últimos 10 minutos (aovivo.momento)."""
    acr, (gc, gf) = acrescimo(v, tempo), v["placar"]
    if v["min"] >= MIN_FIM[tempo] - 1:
        return 1 - math.exp(-TAXA_ACR[tempo] * max(_resta_placa(v, tempo), 0)), "acréscimo anunciado"
    p = BASE[tempo][v["min"] + 1]
    if acr:  # mais ou menos acréscimo que a média do futebol
        p = 1 - math.exp(-max(-math.log(1 - p) + EFEITO[tempo] * (acr[0] - ACR_MEDIA[tempo]), .02))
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
    acr = acrescimo(v, tempo)
    casa, fora = v["jogo"].split(" x ", 1)
    return {"detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"), "inicio": v["inicio"], "esporte": "Futebol",
            "liga": v["liga"], "sport_key": SPORT.get(v["liga"], ""), "evento_id": ident, "jogo": v["jogo"], "casa_time": casa,
            "fora_time": fora, "mercado": "canto_limite", "tempo": tempo, "selecao": f"Over {linha:g}", "linha": linha, "odd": odd,
            "odd_justa": round(1 / p, 3), "prob": round(p, 3), "ev": round(ev, 4), "motivo": motivo, "minuto": v["min"],
            "acrescimo": acr and acr[0], "acrescimo_tipo": acr and acr[1],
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
        mom = momento(v["id"])
        a = avaliar(cfg, v, K, mom, plan)
        if a:
            plan.append(a)
            FILA.append((a, mom))
            n += 1
            print(f"canto limite: {a['jogo']} {a['minuto']}' {a['selecao']} {a['tempo']} @ {a['odd']} EV {a['ev']:.1%} | acréscimo {a['acrescimo']} {a['acrescimo_tipo'] or ''}", flush=True)
    if n:
        _salvar(plan)
    return n


def alertas(cfg, msg):
    """[(linha da planilha ao vivo, mensagem)] das entradas desta volta. Stake: 1/4 de Kelly até canto_limite_aposta_maxima_pct
    (metade do teto dos outros ao vivo: a chance vem de modelo próprio, sem o preço da Pinnacle para confirmar)."""
    itens, out = FILA[:], []
    FILA.clear()
    if not cfg.get("canto_limite_alerta", False):
        return out
    cfg = dict(cfg, aovivo_ev_minimo=cfg.get("canto_limite_ev_minimo", 0.05),
               aovivo_aposta_maxima_pct=cfg.get("canto_limite_aposta_maxima_pct", 0.01))
    for a, _ in itens:
        frac = min(a["ev"] / (a["odd"] - 1) * cfg["fracao_kelly"], cfg["aovivo_aposta_maxima_pct"])
        gc, gf = a["placar_alerta"].split(" x ")
        acr = "" if a["acrescimo"] is None else f"; acréscimo {a['acrescimo_tipo']} {a['acrescimo']:g} min"
        txt = f"{a['linha'] - 0.5:g} cantos até agora; {a['motivo']}{acr}; chance {a['prob']:.0%}"
        sel = f"{a['selecao']} cantos " + ("no 1º tempo" if a["tempo"] == "1T" else "no jogo")
        linha = {k: a[k] for k in ("detectada", "inicio", "esporte", "liga", "sport_key", "evento_id", "jogo", "casa_time", "fora_time",
                                   "selecao", "odd", "odd_justa", "ev", "minuto", "placar_alerta")}
        linha.update(tipo="Canto limite", mercado="escanteios_1t" if a["tempo"] == "1T" else "escanteios", casa="Unibet (Kambi)",
                     stake=round(cfg["banca"] * frac, 2), stake_pct=round(frac, 4), idade_justa=None, momento=txt, placar="",
                     resultado="pendente", lucro=0.0, lucro_unidade=0.0)
        out.append((linha, msg(cfg, "🚩 Canto limite", a["liga"], a["casa_time"], gc, gf, a["fora_time"], a["minuto"], sel, a["odd"],
                               a["prob"], a["ev"], txt)))
    return out


def marcar(enviadas):
    """Anota quais entradas viraram alerta de verdade."""
    ids = {(p["evento_id"], p["detectada"]) for p in enviadas}
    if ids:
        plan = ler()
        for p in plan:
            if (p["evento_id"], p["detectada"]) in ids:
                p["alertada"] = True
        _salvar(plan)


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
    out = [("", False), ("CANTO LIMITE (todas as entradas, 1 un fixa; as alertadas também contam no ao vivo):", True)]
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
    out.append(("  Alertadas: " + txt([p for p in plan if p.get("alertada")]), False))
    for campo, nomes in (("tempo", {"1T": "1º tempo", "FT": "Fim do jogo"}), ("motivo", {})):
        for k in sorted({p[campo] for p in plan}):
            out.append((f"  {nomes.get(k, k)}: " + txt([p for p in plan if p[campo] == k]), False))
    return out
