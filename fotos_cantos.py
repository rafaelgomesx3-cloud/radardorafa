"""Foto por minuto dos cantos ao vivo (futebol das ligas do monitor): cantos, placar, chutes, linhas e odds da Unibet e da
Pinnacle. Só guarda, não gera nem muda alerta: serve para testar um modelo de cantos contra preços de verdade.

Um arquivo por hora de Brasília (dados/cantos/AAAA-MM-DD/HH.jsonl), 1 linha por jogo e minuto. Quando o jogo acaba, a última
leitura entra de novo com "fim": true (cantos finais). Odds = {linha: [Over, Under]}; null = não consultada nesse minuto."""
import json
import time
from datetime import datetime
from pathlib import Path

import canto_limite
import coletor

PASTA = Path(__file__).resolve().parent / "dados" / "cantos"
VISTOS = {}   # evento -> leitura desta volta
PIN = {}      # evento -> (linhas, idade em segundos, cantos segundo a Pinnacle) desta volta
ULTIMA = {}   # evento -> última leitura (para a linha final)
FEITA = {}    # evento -> (período, minuto, placa de acréscimos já vista?) da última foto
COM_ODD = {}  # evento -> relógio da última consulta à Unibet: quem espera há mais tempo passa na frente
LIDA = [False]  # a lista de jogos ao vivo foi lida nesta volta?


def comecar():
    VISTOS.clear()
    PIN.clear()
    LIDA[0] = True


def ver(e, liga, minuto, gc, gf, snap):
    ev = e["event"]
    par = lambda k: None if snap.get(f"{k}_c") is None and snap.get(f"{k}_f") is None else [snap.get(f"{k}_c"), snap.get(f"{k}_f")]
    VISTOS[ev["id"]] = {"id": ev["id"], "liga": liga, "jogo": f"{ev.get('homeName')} x {ev.get('awayName')}", "inicio": ev.get("start"),
                        "per": ((e.get("liveData") or {}).get("matchClock") or {}).get("periodId"), "min": minuto, "placar": [gc, gf],
                        "corre": ((e.get("liveData") or {}).get("matchClock") or {}).get("running"),
                        **{k: par(k) for k in ("cantos", "verm", "chutes", "gol", "cruz", "posse")}}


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
    fotos = []
    for i in novos:
        K = prontas.get(i)
        if K is None and resta > 0 and time.monotonic() - inicio < 10:
            resta -= 1
            try:
                K = consultar(i)
            except Exception:
                resta = 0  # a Unibet falhou ou recusou: não insiste nesta volta
        if K is not None:
            COM_ODD[i] = time.monotonic()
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
        FEITA.pop(i, None)
        COM_ODD.pop(i, None)
        if u["min"] >= 85:
            linhas.append({"hora": hora, **u, "fim": True})
    if linhas:
        arq = PASTA / f"{agora:%Y-%m-%d}" / f"{agora:%H}.jsonl"
        arq.parent.mkdir(parents=True, exist_ok=True)
        with arq.open("a", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(l, ensure_ascii=False, separators=(",", ":")) + "\n" for l in linhas)
    return len(linhas)
