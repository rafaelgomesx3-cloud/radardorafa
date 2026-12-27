"""Economia de consultas à ESPN, em MODO SOMBRA (pedido do usuário, 26/12/2026). SÓ ANOTA: o monitor lê tudo como antes e nenhum
alerta muda. Só ligar se nenhum alerta for perdido.

Futebol: leria a cada 25 s (como hoje) quando pode sair aposta (preço da Pinnacle recente) e no fim de cada tempo (placa de acréscimos);
no intervalo, uma vez; no resto, 1 vez por minuto. Alerta em risco = saiu logo depois de uma leitura que a regra dispensaria E com chutes
diferentes dos que ela conheceria.
Regra dos 45 s (ideia do usuário), medida ao lado: no futebol, nunca reler antes de 45 s, em qualquer momento do jogo.
Basquete: leria só com aposta de algum valor à vista (ou virada vista no placar) e na primeira vez (linha pré-jogo). Compara os últimos
3 min contados pelo placar da Unibet com os da ESPN, que é a REFERÊNCIA (pedido do usuário): diferença = erro do placar.
Resumo: python sombra_espn.py"""
import json
import sys
import time
from pathlib import Path

import economia
import sincronia

ARQ = Path(__file__).parent / "dados" / "economia_espn.json"
CHUTES = ("chutes_c", "chutes_f", "gol_c", "gol_f")
_JOGO = {}   # jogo -> {"lida": última leitura real, "t": última que a regra faria, "snap", "motivo", "intervalo"}
_DIAS = {}   # contagens ainda não gravadas


def quando(eid, liga):
    """Relógio da última leitura real da ficha deste jogo na ESPN (None = não leu)."""
    c = sincronia._ESPN.get(f"https://site.api.espn.com/apis/site/v2/sports/{liga}/summary?event={eid}")
    return c and c[0]


def _g(esporte):
    return _DIAS.setdefault(economia._dia(), {}).setdefault(esporte, {})


def _mais(esporte, campo, n=1):
    g = _g(esporte)
    g[campo] = round(g.get(campo, 0) + n, 1)


def _nova(jogo, lida):
    """Estado do jogo, se esta é uma leitura real que ainda não foi contada."""
    j = _JOGO.setdefault(str(jogo), {"lida": None, "t": -1e9, "snap": None, "motivo": None, "intervalo": False})
    if lida is None or lida == j["lida"]:
        return None
    j["lida"] = lida
    return j


def _decidir(esporte, j, motivo, lida, snap):
    j["motivo"] = motivo
    _mais(esporte, "lidas")
    if motivo:
        _mais(esporte, f"dispensaria: {motivo}")
    else:
        j.update(t=lida, snap=snap)


@economia._seguro
def futebol(cfg, jogo, periodo, minuto, correndo, esp, lida):
    j = _nova(jogo, lida) if esp else None
    if not j:
        return
    p1, p2 = periodo == "FIRST_HALF", periodo == "SECOND_HALF"
    parou = p1 and minuto >= 45 and correndo is False
    motivo = None
    if parou and j["intervalo"]:
        motivo = "intervalo"
    elif not parou and not (p1 and minuto >= 40 or p2 and minuto >= 85) and economia.preco_velho(cfg, "Futebol") and lida - j["t"] < 55:
        motivo = "preço velho, leu há menos de 1 min"
    j["intervalo"] = parou
    j["agora"] = {k: esp.get(k) for k in CHUTES}
    _decidir("futebol", j, motivo, lida, j["agora"])
    j["cedo45"] = lida - j.get("t45", -1e9) < 45
    if j["cedo45"]:
        _mais("futebol", "regra dos 45 s dispensaria")
    else:
        j.update(t45=lida, snap45=j["agora"])


@economia._seguro
def basquete(jogo, dec, esp, placar, valor, igual, lida):
    """esp: últimos 3 min da ESPN; placar: os mesmos pelo placar da Unibet; valor: há aposta de algum valor (ou virada pelo placar);
    igual: as decisões (virada e corrida contra) sairiam iguais com os dois."""
    if str(jogo) in _JOGO:
        _JOGO[str(jogo)]["valor"] = valor  # com valor à vista a regra leria na hora: o alerta desta volta não corre risco
    j = _nova(jogo, lida) if esp and "fonte" not in esp else None
    if not j:
        return
    _decidir("basquete", j, None if valor or j["snap"] is None else "nenhuma aposta com valor", lida, {})
    if not placar or esp.get("amostra_min", 0) < 3:
        _mais("basquete", "sem comparação")
        return
    erro = abs((placar["ult3_casa"] - placar["ult3_fora"]) - (esp["ult3_casa"] - esp["ult3_fora"]))
    _mais("basquete", "comparadas")
    _mais("basquete", "soma do erro (pontos)", erro)
    _mais("basquete", "erro de até 3 pontos", int(erro <= 3))
    if not igual:
        _mais("basquete", "decisão diferente")
        _g("basquete").setdefault("exemplos", []).append(f"{jogo} aos {dec:.1f} min: ESPN {esp['ult3_casa']} x {esp['ult3_fora']}, placar {placar['ult3_casa']} x {placar['ult3_fora']}")


@economia._seguro
def conferir(linhas):
    """linhas: apostas que viraram alerta nesta volta."""
    for p in linhas:
        esporte = {"Futebol": "futebol", "Basquete": "basquete"}.get(p.get("esporte"))
        j = _JOGO.get(str(p.get("evento_id")).lstrip("k"))
        if not esporte or not j:
            continue
        _mais(esporte, "alertas")
        if esporte == "futebol" and j["cedo45"] and j["agora"] != j["snap45"]:
            _g(esporte).setdefault("em risco com 45 s", []).append({k: p.get(k) for k in ("jogo", "tipo", "selecao", "odd", "minuto", "detectada")})
        if j["motivo"] and (not j.get("valor") if esporte == "basquete" else j["agora"] != j["snap"]):
            _g(esporte).setdefault("em risco", []).append({"motivo": j["motivo"], **{k: p.get(k) for k in ("jogo", "tipo", "selecao", "odd", "minuto", "detectada")}})


@economia._seguro
def gravar():
    if not _DIAS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for dia, esportes in _DIAS.items():
        for e, g in esportes.items():
            a = d.setdefault(dia, {}).setdefault(e, {})
            for k, v in g.items():
                a[k] = a.get(k, []) + v if isinstance(v, list) else round(a.get(k, 0) + v, 1)
            if "exemplos" in a:
                a["exemplos"] = a["exemplos"][-40:]
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    _DIAS.clear()


def resumo():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "economia da ESPN (sombra): nada anotado ainda"
    out = [f"ECONOMIA DE CONSULTAS À ESPN (sombra), {len(d)} dia(s): {', '.join(sorted(d))}"]
    for e in ("futebol", "basquete"):
        s = {}
        for x in d.values():
            for k, v in x.get(e, {}).items():
                s[k] = s.get(k, []) + v if isinstance(v, list) else s.get(k, 0) + v
        lidas, disp = s.get("lidas", 0), {k[13:]: v for k, v in s.items() if k.startswith("dispensaria: ")}
        out.append(f"{e}: {lidas:.0f} leituras, dispensaria {sum(disp.values()):.0f} ({100 * sum(disp.values()) / max(lidas, 1):.0f}%), "
                   f"{s.get('alertas', 0):.0f} alerta(s), em risco: {len(s.get('em risco', []))}")
        out += [f"   {v:>6.0f}  {k}" for k, v in sorted(disp.items(), key=lambda x: -x[1])]
        out += [f"   RISCO: {p['jogo']} {p['selecao']} @ {p['odd']} ({p['minuto']}; {p['motivo']})" for p in s.get("em risco", [])]
        if e == "futebol":
            r, m = s.get("em risco com 45 s", []), s.get("regra dos 45 s dispensaria", 0)
            out.append(f"   regra dos 45 s: dispensaria {m:.0f} ({100 * m / max(lidas, 1):.0f}%), em risco: {len(r)}")
            out += [f"   RISCO 45 s: {p['jogo']} {p['selecao']} @ {p['odd']} ({p['minuto']})" for p in r]
        n = s.get("comparadas", 0)
        if n:
            out.append(f"   placar x ESPN (referência): {n:.0f} comparações, erro médio {s.get('soma do erro (pontos)', 0) / n:.1f} ponto(s), "
                       f"até 3 pontos em {100 * s.get('erro de até 3 pontos', 0) / n:.0f}%, decisão diferente {s.get('decisão diferente', 0):.0f}x")
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
