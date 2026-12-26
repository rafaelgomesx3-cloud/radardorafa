"""Economia de consultas à Unibet, em MODO SOMBRA (pedido do usuário, 25/12/2026): a cada volta decide se a lista ao vivo do
basquete precisaria mesmo ser lida, e SÓ ANOTA. O monitor continua lendo tudo e nenhum alerta muda.

Ideia: a maioria dos alertas nasce no minuto em que a cópia da Pinnacle renova (1 a cada ~15); fora dele só a confirmação paga
(confirmar.py) gera alerta. Então a leitura é dispensável quando ela não tem como virar alerta. Duas regras medidas juntas:
  segura: dispensa só o que o próprio método já barraria (jogo antes dos 6 min, vagas cheias, preço velho sem confirmação possível);
  minuto: a segura e, com preço velho e confirmação possível, no máximo 1 leitura por minuto.
Alerta que saiu numa volta que a regra dispensaria fica em "perdidos" (conta contra a regra, mesmo que ela o pegasse na volta seguinte).
Resumo: python economia.py"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

import confirmar
import coletor
import sincronia

ARQ = Path(__file__).parent / "dados" / "economia.json"
REGRAS = ("segura", "minuto")
MIN_JOGO = 6       # o método só avalia o jogo a partir daqui (aovivo_nba.checar)
TETO_SEG = 300     # nunca passa disto sem ler por causa de jogo no começo ou vagas cheias: pode entrar jogo novo na lista
FOLGA_SEG = 20     # o relógio da Unibet pode estar um pouco atrás
_VISTO = {}        # (regra, liga) -> {"t", "jogos": {id: minutos jogados}} da última leitura que a REGRA teria feito
_VOLTA = {}        # liga -> {regra: motivo de dispensar, ou None se leria}, da volta atual
_DIAS = {}         # contagens ainda não gravadas


def _seguro(f):
    """Só anota: um erro aqui nunca pode atrapalhar o monitor."""
    @wraps(f)
    def g(*a):
        try:
            return f(*a)
        except Exception as e:
            print(f"economia (sombra): {type(e).__name__} {e}", flush=True)
    return g


def _dia():
    return (datetime.now(timezone.utc) - timedelta(hours=3)).date().isoformat()


def _conta(chave, regra=None, motivo=None):
    d = _DIAS.setdefault(_dia(), {"lidas": 0, "perdidos": [], **{r: {} for r in REGRAS}})
    if regra:
        d[regra][motivo] = d[regra].get(motivo, 0) + 1
    else:
        d[chave] += 1


def pode_confirmar(cfg, jogos):
    """Ainda há confirmação paga possível para algum destes jogos? Na dúvida, sim."""
    if not cfg.get("aovivo_confirma_dia", 7) or time.monotonic() < confirmar._PAUSA["ate"]:
        return False
    teto = (confirmar._COTA["pago"] or {}).get("vivo") or confirmar._COTA["gratis"]
    if teto is None:
        return True
    try:
        u = json.loads(confirmar.ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if u.get("dia") != (datetime.now(timezone.utc) - timedelta(hours=9)).date().isoformat():  # o dia da cota vira às 6h
        return True
    por_jogo = int(cfg.get("aovivo_confirma_jogo", 4))
    return u.get("usadas", 0) < teto and any(u.get("jogos", {}).get(f"k{i}", 0) < por_jogo for i in jogos)


def motivo(cfg, regra, liga):
    """Por que esta regra dispensaria a leitura agora (None = leria)."""
    v, agora = _VISTO.get((regra, liga)), time.monotonic()
    if not v or not v["jogos"] or confirmar._COTA["pago"]:  # com a chave paga o preço é acompanhado de perto: lê sempre
        return None
    passou = agora - v["t"]
    # o relógio do jogo nunca anda mais rápido que o relógio de verdade
    comecou = [i for i, dec in v["jogos"].items() if dec + (passou + FOLGA_SEG) / 60 >= MIN_JOGO]
    uteis = [i for i in comecou if i not in coletor.CHEIOS]
    if not uteis:
        return ("vagas cheias" if comecou else "antes dos 6 min") if passou < TETO_SEG else None
    c = sincronia._PIN.get(sincronia.VIVO["Basquete"])
    if not c or agora >= c["vence"] or agora - c["gerado"] <= cfg.get("aovivo_idade_max_seg", 60):
        return None  # preço novo, na hora de renovar ou de idade desconhecida
    if not pode_confirmar(cfg, uteis):
        return "preço velho, sem confirmação possível"
    if regra == "minuto" and passou < 55:
        return "preço velho, leu há menos de 1 min"
    return None


@_seguro
def antes(cfg, liga):
    """Chamada logo antes da leitura real da lista."""
    _VOLTA.pop(liga, None)
    if cfg.get("economia_sombra", True):
        _VOLTA[liga] = {r: motivo(cfg, r, liga) for r in REGRAS}


@_seguro
def depois(liga, eventos):
    """Leitura real feita: conta, e atualiza o que cada regra saberia (só se ela também teria lido)."""
    if liga not in _VOLTA:
        return
    jogos = {}
    for x in eventos:
        rel = (x.get("liveData") or {}).get("matchClock") or {}
        jogos[str(x["event"]["id"])] = float(rel.get("minute") or 0) + float(rel.get("second") or 0) / 60
    _conta("lidas")
    for r, m in _VOLTA[liga].items():
        if m:
            _conta(None, r, m)
        else:
            _VISTO[(r, liga)] = {"t": time.monotonic(), "jogos": jogos}


@_seguro
def conferir(linhas):
    """linhas: apostas de basquete que viraram alerta nesta volta. Anota as que a regra teria deixado de ver."""
    for p in linhas:
        liga = "euroleague" if "euroleague" in str(p.get("sport_key")) else "nba"
        for r, m in (_VOLTA.get(liga) or {}).items():
            if p.get("esporte") == "Basquete" and m:
                _DIAS.setdefault(_dia(), {"lidas": 0, "perdidos": [], **{x: {} for x in REGRAS}})["perdidos"].append(
                    {"regra": r, "motivo": m, "jogo": p.get("jogo"), "selecao": p.get("selecao"), "odd": p.get("odd"), "minuto": p.get("minuto"),
                     "confirmada": bool(p.get("confirmada")), "detectada": p.get("detectada"), "evento_id": p.get("evento_id"), "mercado": p.get("mercado")})


@_seguro
def gravar():
    if not _DIAS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for dia, n in _DIAS.items():
        a = d.setdefault(dia, {"lidas": 0, "perdidos": [], **{r: {} for r in REGRAS}})
        a["lidas"] += n["lidas"]
        a["perdidos"] += n["perdidos"]
        for r in REGRAS:
            for m, q in n[r].items():
                a[r][m] = a[r].get(m, 0) + q
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    _DIAS.clear()


def resumo():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "economia (sombra): nada anotado ainda"
    lidas = sum(x["lidas"] for x in d.values())
    out = [f"ECONOMIA DE CONSULTAS (sombra), {len(d)} dia(s): {lidas} leituras da lista ao vivo do basquete"]
    for r in REGRAS:
        mot = {}
        for x in d.values():
            for m, q in x[r].items():
                mot[m] = mot.get(m, 0) + q
        perd = [p for x in d.values() for p in x["perdidos"] if p["regra"] == r]
        out.append(f"  regra {r}: dispensaria {sum(mot.values())} ({100 * sum(mot.values()) / max(lidas, 1):.0f}%), alertas em risco: {len(perd)}")
        out += [f"     {q:>5}  {m}" for m, q in sorted(mot.items(), key=lambda x: -x[1])]
        out += [f"     RISCO: {p['jogo']} {p['selecao']} @ {p['odd']} ({p['minuto']}; {p['motivo']})" for p in perd]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
