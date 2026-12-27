"""The Odds API como GATILHO das consultas por jogo à Unibet no futebol, em MODO SOMBRA (pedido do usuário, 27/12/2026). SÓ ANOTA: o monitor
lê tudo como antes, nenhuma consulta e nenhum alerta mudam. Só ligar se nenhum alerta for perdido.

A lista geral segue no ritmo de hoje. As odds DE UM JOGO (o maior gasto na Unibet) seriam lidas só quando:
  - a Pinnacle trouxe preço novo para o jogo (The Odds API, ou a cópia grátis quando renova);
  - saiu gol ou cartão vermelho;
  - a odd principal do jogo mexeu na lista geral da Unibet, ou o mercado abriu ou fechou;
  - são os minutos do canto limite;
  - ou, por segurança, passou 1 minuto desde a última leitura que a regra faria.
Sem crédito na liga não há preço novo pago, e a regra anda com o que é grátis: por isso cada dia separa "com chave paga" de "chave grátis".
Alerta em risco = saiu numa volta em que a regra não leria as odds do jogo.
A foto dos cantos e a placa são estudo e ficam de fora (economia.py já mede). ESPN: sombra_espn.py.
Resumo: python gatilho.py"""
import json
import sys
import time
from pathlib import Path

import confirmar
import economia

ARQ = Path(__file__).parent / "dados" / "gatilho.json"
SEGURANCA = 55  # segundos; com a volta de ~25 a 30 s dá 1 leitura por minuto
_ANTES = {}   # jogo -> {"t", "pin", "placar", "verm", "odd"} da última leitura que a REGRA faria
_AGORA = {}   # jogo -> o que se sabe nesta volta sem ler as odds do jogo
_LIDO = {}    # jogo -> (relógio, minuto do canto limite?) das odds lidas nesta volta, ainda sem decisão
_VOLTA = {}   # jogo -> motivo de ler, ou None se a regra dispensaria (só os jogos lidos nesta volta)
_DIAS = {}    # contagens ainda não gravadas


def _g():
    chave = "com chave paga" if confirmar._COTA["pago"] else "chave grátis"
    return _DIAS.setdefault(economia._dia(), {}).setdefault(chave, {"lidas": 0, "leria": {}, "alertas": 0, "em risco": []})


def _principal(e):
    """Odds do mercado principal do jogo na lista geral (None = fechado)."""
    b = e.get("mainBetOffer") or next(iter(e.get("betOffers") or []), None)
    if not b or b.get("suspended"):
        return None
    return tuple((o.get("type"), o.get("line"), o.get("odds")) for o in b.get("outcomes", []) if o.get("status", "OPEN") == "OPEN")


@economia._seguro
def lista(cfg, eventos):
    """Lista geral lida: o que ela sozinha já conta de cada jogo."""
    _fechar()  # a volta anterior pode ter parado no meio
    _AGORA.clear()
    _VOLTA.clear()
    if not cfg.get("gatilho_sombra", True):
        return
    for e in eventos:
        live = e.get("liveData") or {}
        p, st = live.get("score") or {}, (live.get("statistics") or {}).get("football") or {}
        verm = tuple((st.get(k) or {}).get("redCards") for k in ("home", "away"))
        _AGORA[str(e.get("event", {}).get("id"))] = {"placar": (p.get("home"), p.get("away")), "verm": verm, "odd": _principal(e), "pin": {}}


@economia._seguro
def pinnacle(jogo, fonte, gols, escanteios=None):
    """Preço da Pinnacle que o monitor tem para o jogo nesta volta. fonte: "perto" (The Odds API) ou "copia" (grátis)."""
    a = _AGORA.get(str(jogo))
    if a:
        a["pin"][fonte] = json.dumps([sorted((gols or {}).items()), sorted((escanteios or {}).items())])


def _motivo(jogo, a, t, canto):
    v = _ANTES.get(jogo)
    if v is None:
        return "primeira leitura"
    if a["placar"] != v["placar"] or a["verm"] != v["verm"]:
        return "gol ou vermelho"
    if canto:
        return "minuto do canto limite"
    if any(x != v["pin"].get(f) for f, x in a["pin"].items()):
        return "preço novo da Pinnacle"
    if a["odd"] != v["odd"]:
        return "odd mexeu na lista"
    return "segurança (1 por minuto)" if t - v["t"] >= SEGURANCA else None


@economia._seguro
def odds(jogo, canto):
    """Chamada a cada leitura real das odds de um jogo. canto: está nos minutos do canto limite?"""
    jogo = str(jogo)
    if jogo in _AGORA and jogo not in _VOLTA:
        _LIDO.setdefault(jogo, (time.monotonic(), canto))


def _fechar():
    """Decide no fim da volta: algumas regras leem as odds do jogo antes de o monitor chegar ao preço da Pinnacle."""
    for jogo, (t, canto) in _LIDO.items():
        a = _AGORA[jogo]
        m = _VOLTA[jogo] = _motivo(jogo, a, t, canto)
        g = _g()
        g["lidas"] += 1
        if m:
            g["leria"][m] = g["leria"].get(m, 0) + 1
            _ANTES[jogo] = {**a, "t": t, "pin": {**(_ANTES.get(jogo) or {}).get("pin", {}), **a["pin"]}}
    _LIDO.clear()


@economia._seguro
def conferir(linhas):
    """linhas: apostas que viraram alerta nesta volta."""
    _fechar()
    for p in linhas:
        jogo = str(p.get("evento_id")).lstrip("k")
        if p.get("esporte") != "Futebol" or jogo not in _VOLTA:
            continue
        g = _g()
        g["alertas"] += 1
        if _VOLTA[jogo] is None:
            g["em risco"].append({k: p.get(k) for k in ("jogo", "tipo", "selecao", "odd", "minuto", "detectada")})


@economia._seguro
def gravar():
    _fechar()
    if not _DIAS:
        return
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for dia, chaves in _DIAS.items():
        for c, n in chaves.items():
            a = d.setdefault(dia, {}).setdefault(c, {"lidas": 0, "leria": {}, "alertas": 0, "em risco": []})
            for k in ("lidas", "alertas", "em risco"):
                a[k] += n[k]
            for m, q in n["leria"].items():
                a["leria"][m] = a["leria"].get(m, 0) + q
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    _DIAS.clear()


def resumo():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "gatilho The Odds API (sombra): nada anotado ainda"
    out = [f"GATILHO THE ODDS API, odds por jogo do futebol na Unibet (sombra), {len(d)} dia(s): {', '.join(sorted(d))}"]
    for c in ("com chave paga", "chave grátis"):
        gs = [x[c] for x in d.values() if c in x]
        if not gs:
            continue
        lidas, mot, risco = sum(g["lidas"] for g in gs), {}, [p for g in gs for p in g["em risco"]]
        for g in gs:
            for m, q in g["leria"].items():
                mot[m] = mot.get(m, 0) + q
        poupa = lidas - sum(mot.values())
        out.append(f"{c}: {lidas} leituras, dispensaria {poupa} ({100 * poupa / max(lidas, 1):.0f}%), {sum(g['alertas'] for g in gs)} alerta(s), em risco: {len(risco)}")
        out += [f"   {q:>6}  leria: {m}" for m, q in sorted(mot.items(), key=lambda x: -x[1])]
        out += [f"   RISCO: {p['jogo']} {p['selecao']} @ {p['odd']} ({p['minuto']})" for p in risco]
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
