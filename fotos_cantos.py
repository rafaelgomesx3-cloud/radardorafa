"""Foto por minuto dos cantos ao vivo (futebol das ligas do monitor): cantos, placar, chutes, linhas e odds da Unibet e da
Pinnacle. Só guarda, não gera nem muda alerta: serve para testar um modelo de cantos contra preços de verdade.

Um arquivo por hora de Brasília (cantos/AAAA-MM-DD/HH.jsonl, no repositório privado: vivo.py), 1 linha por jogo e minuto. Quando o jogo acaba, a última
leitura entra de novo com "fim": true (cantos finais). Odds = {linha: [Over, Under]}; null = não consultada nesse minuto."""
import json
import time
from datetime import datetime

import canto_limite
import coletor
import economia
import vivo

PASTA = vivo.PASTA / "cantos"  # repositório privado (vivo.py)
VISTOS = {}   # evento -> leitura desta volta
PIN = {}      # evento -> (linhas, idade em segundos, cantos segundo a Pinnacle) desta volta
ULTIMA = {}   # evento -> última leitura (para a linha final)
FEITA = {}    # evento -> (período, minuto, placa de acréscimos já vista?) da última foto
COM_ODD = {}  # evento -> relógio da última consulta à Unibet: quem espera há mais tempo passa na frente
ABERTO = {}   # evento -> tempo em que a última leitura ainda tinha a linha do canto limite
LIDA = [False]  # a lista de jogos ao vivo foi lida nesta volta?


PLACARES = PASTA / "placares.json"  # placar, cantos e cartões por tempo, vistos na Unibet: resultado de quem não tem narração/ESPN
_PLACAR = {"d": None, "mudou": False}


def _placares():
    if _PLACAR["d"] is None:
        try:
            _PLACAR["d"] = json.loads(PLACARES.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _PLACAR["d"] = {}
    return _PLACAR["d"]


def anotar_placar(v):
    """Última leitura de cada tempo. "ok" = o tempo acabou à vista do monitor (sem isso a leitura não vira resultado).
    A Unibet não tem período de intervalo nem de fim: ela para o relógio (visto em 22/12/2026) e depois troca de tempo ou tira o jogo."""
    p = _placares().setdefault(str(v["id"]), {"jogo": v["jogo"], "liga": v["liga"], "inicio": v["inicio"]})
    antes, per = json.dumps(p), str(v["per"] or "").upper()
    lido = {"placar": v["placar"], "cantos": v["cantos"], "amar": v.get("amar"), "min": v["min"], "parado": v.get("corre") is False}
    if per == "FIRST_HALF":
        p["1T"] = {**lido, "ok": lido["parado"] and v["min"] >= 45}
    elif per == "SECOND_HALF":
        a = p.get("1T")
        if a and "FT" not in p and not a["ok"]:
            # não viu o intervalo: só vale se nada mudou entre o fim do 1º tempo e o comecinho do 2º
            a["ok"] = v["min"] <= 47 and a["min"] >= 45 and all(a[k] == lido[k] for k in ("placar", "cantos"))
        p["FT"] = {**lido, "ok": False}
    elif per and "FT" in p:  # prorrogação ou pênaltis: vale o que estava no apito dos 90
        _fechar(p)
    _PLACAR["mudou"] = _PLACAR["mudou"] or json.dumps(p) != antes


def _fechar(p):
    """O 2º tempo acabou. Só confirma se o relógio parou à vista: sumindo com a bola rolando, um lance final pode ter escapado."""
    f = p.get("FT")
    if f and f["parado"] and f["min"] >= 90 and not f["ok"]:
        f["ok"] = _PLACAR["mudou"] = True


def salvar_placares(agora):
    if not _PLACAR["mudou"]:
        return
    d = _placares()
    for i, p in list(d.items()):
        try:
            velho = (agora - datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))).days >= 4
        except (TypeError, ValueError, AttributeError):
            velho = True  # sem horário válido não serve para resultado
        if velho:
            d.pop(i)
    PLACARES.parent.mkdir(parents=True, exist_ok=True)
    PLACARES.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    _PLACAR["mudou"] = False


def cantos_vistos(evento_id, tempo):
    """Total de cantos do 1º tempo ("1T") ou do jogo ("FT") pela Unibet, só se o tempo acabou à vista; senão None."""
    t = _placares().get(str(evento_id).lstrip("k"), {}).get(tempo) or {}
    c = t.get("cantos")
    return sum(c) if t.get("ok") and c and None not in c else None


def mesmo_jogo(p):
    """O placar guardado é mesmo do jogo desta aposta? Mesmos times e início a até 90 min."""
    v = _placares().get(str(p.get("evento_id")).lstrip("k"), {})
    try:
        dif = datetime.fromisoformat(v["inicio"].replace("Z", "+00:00")) - datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        return v["jogo"] == f"{p['casa_time']} x {p['fora_time']}" and abs(dif.total_seconds()) <= 5400
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def resumo_unibet(evento_id):
    """O jogo no formato do resumo da ESPN (para analista.resultado_espn), ou None se o fim não foi visto."""
    p = _placares().get(str(evento_id).lstrip("k"), {})
    a, b = p.get("1T") or {}, p.get("FT") or {}
    if not b.get("ok"):
        return None
    lados = []
    for i, k in enumerate(("home", "away")):
        g = b["placar"][i]
        ls = [{"displayValue": str(a["placar"][i])}, {"displayValue": str(g - a["placar"][i])}] if a.get("ok") else []
        lados.append({"homeAway": k, "score": str(g), "team": {"id": k}, "linescores": ls})
    c = b.get("cantos") or [None, None]
    return {"header": {"competitions": [{"status": {"type": {"name": "UNIBET", "completed": True}}, "competitors": lados}]},
            "boxscore": {"teams": [{"team": {"id": k}, "statistics": [] if c[i] is None else [{"name": "wonCorners", "displayValue": str(int(c[i]))}]}
                                   for i, k in enumerate(("home", "away"))]}}


def comecar():
    VISTOS.clear()
    PIN.clear()
    LIDA[0] = True


def ver(e, liga, minuto, gc, gf, snap):
    ev = e["event"]
    par = lambda k: None if snap.get(f"{k}_c") is None and snap.get(f"{k}_f") is None else [snap.get(f"{k}_c"), snap.get(f"{k}_f")]
    st = ((e.get("liveData") or {}).get("statistics") or {}).get("football") or {}
    amar = [(st.get(k) or {}).get("yellowCards") for k in ("home", "away")]
    VISTOS[ev["id"]] = {"amar": None if None in amar else amar, "id": ev["id"], "liga": liga, "jogo": f"{ev.get('homeName')} x {ev.get('awayName')}", "inicio": ev.get("start"),
                        "per": ((e.get("liveData") or {}).get("matchClock") or {}).get("periodId"), "min": minuto, "placar": [gc, gf],
                        "corre": ((e.get("liveData") or {}).get("matchClock") or {}).get("running"),
                        **{k: par(k) for k in ("cantos", "verm", "chutes", "gol", "cruz", "posse")}}
    anotar_placar(VISTOS[ev["id"]])


def _acr(v):
    t = canto_limite.PERIODO.get(v["per"])
    try:
        return canto_limite.acrescimo(v, t) if t else None
    except Exception:
        return None


def _chave(v):
    return v["per"], v["min"], (_acr(v) or ("", ""))[1] == "anunciado"


def pinnacle(evento_id, P):
    PIN[evento_id] = ({f"{l:g}": [o.get("over"), o.get("under")] for l, o in sorted((P.get("escanteios") or {}).items())},
                      None if P.get("idade") is None else round(P["idade"]), P.get("cantos"))


def gravar(cfg, prontas, consultar, momento=lambda i: None, agora=None):
    """Guarda a foto dos jogos que mudaram de minuto. `prontas`: odds da Unibet já consultadas nesta volta pelo monitor; as
    outras são consultadas aqui, no máximo cantos_foto_consultas por volta (para não pesar na Unibet nem atrasar alertas)."""
    if not LIDA[0] or not cfg.get("cantos_foto", True):
        return 0
    LIDA[0] = False
    agora = agora or datetime.now(coletor.TZ_BR)
    hora = agora.isoformat(timespec="seconds")
    novos = sorted((i for i, v in VISTOS.items() if FEITA.get(i) != _chave(v)), 
                   key=lambda i: (not canto_limite.na_janela(VISTOS[i]), COM_ODD.get(i, 0)))  # janela do canto limite primeiro
    resta, inicio, linhas = cfg.get("cantos_foto_consultas", 8), time.monotonic(), []
    odds = lambda K, campo: None if K is None else {f"{l:g}": [o.get("Over"), o.get("Under")] for l, o in sorted((K.get(campo) or {}).items())}
    fotos, plano = [], canto_limite.ler() if novos else []
    for i in novos:
        K = prontas.get(i)
        curta = cfg.get("canto_limite_leitura_curta", False)
        na_hora = canto_limite.vale_ler(cfg, VISTOS[i], ABERTO.get(i) == VISTOS[i]["per"], plano) or not (curta or cfg.get("cantos_foto_so_janela", False))  # fora da janela do canto limite era só estudo
        if K is None and na_hora and resta > 0 and time.monotonic() - inicio < 10 and not economia.pula_foto(cfg, canto_limite.na_janela(VISTOS[i]), COM_ODD.get(i)):
            resta -= 1
            try:
                K = consultar(i)
            except Exception:
                resta = 0  # a Unibet falhou ou recusou: não insiste nesta volta
        if K is not None:
            COM_ODD[i] = time.monotonic()
            ABERTO[i] = VISTOS[i]["per"] if canto_limite.tem_linha(VISTOS[i], K) else None
        pin, idade, cantos_pin = PIN.get(i, (None, None, None))
        linhas.append({"hora": hora, **VISTOS[i],
                       "uni": odds(K, "escanteios"), "uni_1t": odds(K, "escanteios_1t"),
                       "pin": pin, "pin_idade": idade, "pin_cantos": cantos_pin, "acrescimo": _acr(VISTOS[i])})
        fotos.append((VISTOS[i], K))
        FEITA[i] = _chave(VISTOS[i])
    try:
        canto_limite.rodar(cfg, fotos, momento)
    except Exception as ex:
        print(f"canto limite: {ex}", flush=True)
    ULTIMA.update(VISTOS)
    for i in [i for i in ULTIMA if i not in VISTOS]:  # saiu da lista ao vivo
        u = ULTIMA.pop(i)
        _fechar(_placares().get(str(i)) or {})
        FEITA.pop(i, None)
        COM_ODD.pop(i, None)
        ABERTO.pop(i, None)
        if u["min"] >= 85:
            linhas.append({"hora": hora, **u, "fim": True})
    salvar_placares(agora)
    if linhas:
        arq = PASTA / f"{agora:%Y-%m-%d}" / f"{agora:%H}.jsonl"
        arq.parent.mkdir(parents=True, exist_ok=True)
        with arq.open("a", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(l, ensure_ascii=False, separators=(",", ":")) + "\n" for l in linhas)
    return len(linhas)
