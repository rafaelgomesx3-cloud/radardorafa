"""Economia de consultas à Unibet, em MODO SOMBRA (pedido do usuário, 25/12/2026): a cada volta decide se as leituras ao vivo do
basquete e do futebol precisariam mesmo ser feitas, e SÓ ANOTA. O monitor continua lendo tudo e nenhum alerta muda.

Ideia: a maioria dos alertas nasce no minuto em que a cópia da Pinnacle renova (1 a cada ~15); fora dele só a confirmação paga
(confirmar.py) gera alerta. Então a leitura é dispensável quando ela não tem como virar alerta. Duas regras medidas juntas:
  segura: dispensa só o que o próprio método já barraria (basquete antes dos 6 min, vagas cheias, preço velho sem confirmação possível);
  minuto: a segura e, com preço velho e confirmação possível, no máximo 1 leitura por minuto.
Futebol: a lista também alimenta o momento do jogo e o canto limite (que não depende da Pinnacle). Por isso ela é lida pelo menos 1 vez
por minuto, e nos minutos do canto limite nada é dispensado. A foto dos cantos fora desses minutos é só estudo: bastaria 1 a cada 3.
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
_JOGOS_FUT = {}    # futebol: jogos da última lista -> está nos minutos do canto limite?
_ODDS = {}         # futebol: jogo -> {regra: motivo}, da volta atual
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


def _grupo(nome):
    return _DIAS.setdefault(_dia(), {}).setdefault(nome, {"lidas": 0, "perdidos": [], **{r: {} for r in REGRAS}})


def _anota(nome, motivos):
    g = _grupo(nome)
    g["lidas"] += 1
    for r, m in motivos.items():
        if m:
            g[r][m] = g[r].get(m, 0) + 1


def pode_confirmar(cfg, jogos, futebol=False):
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
    if futebol and u.get("futebol", 0) >= int(teto * 0.6):
        return False
    return u.get("usadas", 0) < teto and any(u.get("jogos", {}).get(f"k{i}", 0) < por_jogo for i in jogos)


def preco_velho(cfg, esporte):
    """False com preço novo, na hora de renovar ou de idade desconhecida: nesses casos a leitura é necessária."""
    c, agora = sincronia._PIN.get(sincronia.VIVO[esporte]), time.monotonic()
    return bool(c and agora < c["vence"] and agora - c["gerado"] > cfg.get("aovivo_idade_max_seg", 60))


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
    if not preco_velho(cfg, "Basquete"):
        return None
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
    _anota("basquete: lista ao vivo", _VOLTA[liga])
    for r, m in _VOLTA[liga].items():
        if not m:
            _VISTO[(r, liga)] = {"t": time.monotonic(), "jogos": jogos}


# ---------------------------------------------------------------- DE VERDADE (27/12/2026): só com "economia_ligada": true em config.json
# Só entra o que não tem como virar alerta. Ficou de fora a regra "minuto" do futebol: em 3 dias teria deixado 3 de 12 alertas em risco.
def pula_basquete(cfg, liga):
    """Dispensa a lista ao vivo do basquete agora? Diferente da regra "segura" da sombra, lê pelo menos 1 vez por minuto com o jogo valendo:
    a remontada e o ritmo dos últimos minutos dependem do histórico de placares, que sai desta lista."""
    if not cfg.get("economia_ligada", False):
        return False
    try:
        m = motivo(cfg, "real", liga)
        if not m:
            return False
        return time.monotonic() - _VISTO[("real", liga)]["t"] < (120 if m in ("vagas cheias", "antes dos 6 min") else 55)
    except Exception as e:  # na dúvida, lê
        print(f"economia: {type(e).__name__} {e}", flush=True)
        return False


def leu_basquete(liga, eventos):
    jogos = {}
    for x in eventos:
        rel = (x.get("liveData") or {}).get("matchClock") or {}
        jogos[str(x["event"]["id"])] = float(rel.get("minute") or 0) + float(rel.get("second") or 0) / 60
    _VISTO[("real", liga)] = {"t": time.monotonic(), "jogos": jogos}


def pula_foto(cfg, janela, ultima):
    """Foto dos cantos fora dos minutos do canto limite é só estudo: basta 1 leitura das odds a cada 3 min. `ultima` = relógio da anterior."""
    return bool(cfg.get("economia_ligada", False) and not janela and ultima and time.monotonic() - ultima < 150)


_LIGA_PIN = {}  # liga -> relógio da última consulta dela à Pinnacle (favoritos do monitor)


def lida_agora(cfg, liga_pin):
    """Jogos da liga já lidos nesta mesma rodada do robô (a Pinnacle devolveria a mesma cópia), ou None."""
    t, jogos = coletor.LIDAS_PIN.get(liga_pin, (-1e9, None))
    return jogos if cfg.get("economia_ligada", False) and time.monotonic() - t < 300 else None


def pula_liga(cfg, kpath, robo=False):
    """Odds de antes do jogo (favoritos): o que vale é a última leitura antes do apito. Liga com jogo em 2 h segue a cada 15 min, como
    sempre; as outras, a cada 3 h. Se a agenda da Unibet falhar, lê.
    robo: o robô do pré-jogo é só a reserva do monitor (que roda o dia todo): lê a liga com jogo em 3 h, pois volta a rodar em 2 h."""
    if not cfg.get("economia_ligada", False):
        return False
    if robo:
        return not coletor.jogo_perto(kpath, 3, na_duvida=True)
    agora = time.monotonic()
    if not coletor.jogo_perto(kpath, 2, na_duvida=True) and agora - _LIGA_PIN.get(kpath, -1e9) < 3 * 3600:
        return True
    _LIGA_PIN[kpath] = agora
    return False


# ---------------------------------------------------------------- futebol
def motivo_fut(cfg, regra):
    """Por que esta regra dispensaria a lista do futebol agora (None = leria)."""
    v = _VISTO.get((regra, "futebol"))
    if not v or not v["jogos"] or confirmar._COTA["pago"] or time.monotonic() - v["t"] >= 55:
        return None
    if any(v["jogos"].values()) or not preco_velho(cfg, "Futebol"):  # minuto do canto limite, ou preço novo
        return None
    if not pode_confirmar(cfg, v["jogos"], True):
        return "preço velho, sem confirmação possível, leu há menos de 1 min"
    return "preço velho, leu há menos de 1 min" if regra == "minuto" else None


@_seguro
def antes_fut(cfg):
    _VOLTA.pop("futebol", None)
    _ODDS.clear()
    if cfg.get("economia_sombra", True):
        _VOLTA["futebol"] = {r: motivo_fut(cfg, r) for r in REGRAS}


@_seguro
def depois_fut(jogos):
    """jogos: {id: está nos minutos do canto limite?}, só os das ligas acompanhadas."""
    if "futebol" not in _VOLTA:
        return
    _JOGOS_FUT.clear()
    _JOGOS_FUT.update({str(i): bool(j) for i, j in jogos.items()})
    _anota("futebol: lista ao vivo", _VOLTA["futebol"])
    for r, m in _VOLTA["futebol"].items():
        if not m:
            _VISTO[(r, "futebol")] = {"t": time.monotonic(), "jogos": dict(_JOGOS_FUT)}


@_seguro
def odds_fut(cfg, jogo, foto=False):
    """Chamada a cada consulta das odds de um jogo do futebol na Unibet."""
    if "futebol" not in _VOLTA:
        return
    jogo, agora, motivos = str(jogo), time.monotonic(), {}
    for r in REGRAS:
        ult, m = _VISTO.get((r, "foto" if foto else "odds", jogo), -1e9), None
        if confirmar._COTA["pago"] or _JOGOS_FUT.get(jogo, True):
            pass  # chave paga, minuto do canto limite ou jogo que não estava na lista: lê
        elif foto:
            m = "foto de estudo, bastaria 1 a cada 3 min" if agora - ult < 150 else None
        elif _VOLTA["futebol"][r]:
            m = "a lista seria dispensada"
        elif preco_velho(cfg, "Futebol"):
            if not pode_confirmar(cfg, [jogo], True):
                m = "preço velho, sem confirmação possível"
            elif r == "minuto" and agora - ult < 55:
                m = "preço velho, leu há menos de 1 min"
        motivos[r] = m
        if not m:
            _VISTO[(r, "foto" if foto else "odds", jogo)] = agora
    if not foto:
        _ODDS[jogo] = motivos
    _anota("futebol: foto dos cantos" if foto else "futebol: odds dos jogos", motivos)


# ---------------------------------------------------------------- alertas em risco e gravação
@_seguro
def conferir(linhas):
    """linhas: apostas que viraram alerta nesta volta. Anota as que a regra teria deixado de ver."""
    for p in linhas:
        if p.get("esporte") == "Basquete":
            nome, motivos = "basquete: lista ao vivo", _VOLTA.get("euroleague" if "euroleague" in str(p.get("sport_key")) else "nba") or {}
        elif p.get("esporte") == "Futebol":
            lista, odds = _VOLTA.get("futebol") or {}, _ODDS.get(str(p.get("evento_id")).lstrip("k")) or {}
            nome, motivos = "futebol: lista ao vivo", {r: lista.get(r) or odds.get(r) for r in REGRAS}
        else:
            continue
        g = _grupo(nome)
        g["alertas"] = g.get("alertas", 0) + 1
        g["perdidos"] += [{"regra": r, "motivo": m, **{k: p.get(k) for k in ("jogo", "tipo", "mercado", "selecao", "odd", "minuto", "confirmada", "detectada", "evento_id")}}
                          for r, m in motivos.items() if m]


@_seguro
def gravar():
    if not _DIAS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for dia, grupos in _DIAS.items():
        for nome, n in grupos.items():
            a = d.setdefault(dia, {}).setdefault(nome, {"lidas": 0, "perdidos": [], **{r: {} for r in REGRAS}})
            a["lidas"] += n["lidas"]
            a["alertas"] = a.get("alertas", 0) + n.get("alertas", 0)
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
    out = [f"ECONOMIA DE CONSULTAS À UNIBET (sombra), {len(d)} dia(s): {', '.join(sorted(d))}"]
    for nome in sorted({n for x in d.values() for n in x}):
        gs = [x[nome] for x in d.values() if nome in x]
        lidas = sum(g["lidas"] for g in gs)
        out.append(f"{nome}: {lidas} leituras, {sum(g.get('alertas', 0) for g in gs)} alerta(s)")
        for r in REGRAS:
            mot = {}
            for g in gs:
                for m, q in g[r].items():
                    mot[m] = mot.get(m, 0) + q
            perd = [p for g in gs for p in g["perdidos"] if p["regra"] == r]
            out.append(f"  regra {r}: dispensaria {sum(mot.values())} ({100 * sum(mot.values()) / max(lidas, 1):.0f}%), alertas em risco: {len(perd)}")
            out += [f"     {q:>5}  {m}" for m, q in sorted(mot.items(), key=lambda x: -x[1])]
            out += [f"     RISCO: {p['jogo']} {p['selecao']} @ {p['odd']} ({p['minuto']}; {p['motivo']})" for p in perd]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
