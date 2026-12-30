"""PINNACLE COMO REFERÊNCIA do preço justo no basquete ao vivo, EM SILÊNCIO (usuário, 30/12/2026: "pinacle como referencia"). pinnodds.com, plano grátis: 100 consultas por dia,
20 por minuto, sem cartão; o dia deles vira à meia-noite UTC (21h de Brasília). Uma consulta traz todos os jogos de basquete ao vivo. Serviço independente: não diz quem o opera e lê
a mesma fonte do site da Pinnacle, então pode sair do ar ou nunca confirmar a velocidade prometida. Por isso NENHUM ALERTA MUDA: só anota, no repositório privado (fluxo.py, tipo "pinn").

Onde gasta: (1) em cada alerta da NBA e da EuroLeague, logo depois do envio e de novo 1 a 3 min depois (o mesmo bilhete ainda vale?); (2) a sobra, a cada 4 min com jogo na janela,
para medir na calibragem quem erra menos: a Pinnacle daqui, a da PropLine (~28 s), a bet365 ou a nossa conta. Sem a chave PINNODDS_KEY não faz nada.
DEMONSTRAÇÃO de 3 dias, sem o limite de 100, liberada à mão por eles (usuário: "são 3 dias de full demo", "depois limita-se a requisições"): config "pinn_demo_ate" com a hora em que ela
acaba (UTC). Até lá lê a cada volta do monitor; depois volta sozinho às 100 por dia. Desligar: "pinn_sombra": false."""
import json
import os
import time
import urllib.request
from datetime import datetime

import analista
import coletor
import fluxo
import linhas_nba
import movi

NOME, URL, PRAZO = "PinnOdds", "https://pinnodds.com/kit/v1/markets?sport_id=3&event_type=live", 4
DIA, ALERTAS = 95, 45                # consultas por dia deles (a folga cobre queda no meio), e quantas ficam guardadas para os alertas
DEPOIS, GERAL, VELHA = 75, 240, 60   # segundos: do alerta à 2ª consulta; entre as de rotina; idade do quadro acima da qual eles mesmos mandam não usar
DEMO_DIA, DEMO_GERAL = 5000, 15      # na demonstração: teto nosso por dia, e uma consulta por volta (~18 s)
_EST = {"ate": 0.0, "t": -1e9}
_FILA = []                           # [aposta, relógio do envio, vez]
MERC = {"totals": ("over", "under"), "spreads": ("home", "away")}


def _chave():
    return os.environ.get("PINNODDS_KEY", "").strip()


def usadas(mais=0):
    """Consultas do dia (UTC), guardadas junto da cota da MoviOdds para valer nos próximos turnos."""
    c, dia = movi.cota(), f"{movi._agora():%Y-%m-%d}"
    n = c["pinn"]["n"] if (c.get("pinn") or {}).get("dia") == dia else 0
    if mais:
        c["pinn"] = {"dia": dia, "n": n + mais}
        movi.ARQ.write_text(json.dumps(c), encoding="utf-8")
    return n + mais


def _abrir():
    req = urllib.request.Request(URL, headers={"x-portal-apikey": _chave(), "User-Agent": "python-client"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
        return json.loads(r.read()), r.headers.get("X-Data-Status"), r.headers.get("X-Data-Age-Ms")


def demo(cfg):
    """A demonstração está valendo agora? Data ausente ou mal escrita = não."""
    try:
        return movi._agora() < datetime.fromisoformat(cfg["pinn_demo_ate"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def ler(guarda=0, dia=DIA):
    """[(jogo, {mercado: [linha, odd, odd]}, segundos desde a última mudança)] ou None. A chave vai no cabeçalho e nunca aparece no log."""
    if not _chave() or time.monotonic() < _EST["ate"] or usadas() >= dia - guarda:
        return None
    s = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    usadas(1)
    try:
        d, estado, idade = _abrir()
        s["ok"] += 1
    except Exception as ex:
        cod = getattr(ex, "code", None)
        s["recusas" if cod in (401, 403, 429) else "falhas"] += 1
        _EST["ate"] = time.monotonic() + (1800 if cod in (401, 403, 429) else 60)
        print(f"{NOME}: {type(ex).__name__} {cod or ''}", flush=True)
        return None
    if estado != "fresh" or idade is not None and int(idade) > VELHA * 1000:
        return []
    out, agora = [], movi._agora().timestamp()
    for j in d.get("events") or []:
        p = (j.get("periods") or {}).get("num_0") or {}
        if p.get("status") != "open" or j.get("special") or j.get("event_type") != "live":
            continue
        ms = {m: x for m, lados in MERC.items() if (x := linhas_nba._principal({float(l): o for l, o in (p.get(m) or {}).items()}, *lados))}
        out.append((j, ms, round(agora - j["updated_at"] / 1000, 1) if j.get("updated_at") else None))
    return out


def _achar(js, casa, fora):
    return next((x for x in js if analista.casar(casa, [x[0]["home"]], .6) and analista.casar(fora, [x[0]["away"]], .6)), None)


def _anotar(js, vivos):
    """O preço de todos os jogos nossos que vieram na consulta."""
    regs = []
    for i, casa, fora, dec, pc, pf in vivos:
        x = _achar(js, casa, fora)
        regs += [{"tipo": "pinn", "id": str(i), "min": round(dec, 2), "placar": [pc, pf], "merc": m, "linha": p[0], "odds": p[1:], "mudou": x[2]} for m, p in (x[1] if x else {}).items()]
    fluxo.pinn(regs)


def _vivos():
    import el_vivo
    import nba_creditos
    import propline
    out = [(e["id"], e["homeName"], e["awayName"], dec, pc, pf) for e, dec, pc, pf in nba_creditos.VIVOS if nba_creditos.HANDICAP[0] <= dec <= nba_creditos.HANDICAP[1]]
    for j in el_vivo._AGENDA["jogos"]:
        p = propline._PLACAR.get(f"el{j[0]}")
        if p and (propline._agora() - p[-1][0]).total_seconds() < 60 and el_vivo.MARCAS[0][0] - .02 <= p[-1][1] <= el_vivo.MARCAS[-1][1]:
            out.append((f"el{j[0]}", j[3], j[4], *p[-1][1:4]))
    return out


def rodar(cfg, enviadas=()):
    """Uma vez por volta do monitor, depois dos alertas. No máximo 1 consulta. Um erro aqui nunca derruba nada."""
    if not cfg.get("pinn_sombra", False) or not os.environ.get("LINHAS_PASTA") or not _chave():
        return 0
    try:
        t, livre = time.monotonic(), demo(cfg)
        _FILA.extend([p, t, 1] for p in enviadas if p.get("sport_key") in movi.LIGAS and p.get("mercado") in MERC)
        _FILA[:] = [x for x in _FILA if t - x[1] < 200]                        # passou da hora: a 2ª consulta já não serve
        prontos = [x for x in _FILA if x[2] == 1 or t - x[1] >= DEPOIS]
        vivos = _vivos() if prontos or t - _EST["t"] >= (DEMO_GERAL if livre else GERAL) else []
        if not prontos and not vivos:
            return 0
        js = ler(0 if prontos else ALERTAS, DEMO_DIA if livre else DIA)
        if js is None:
            return 0
        _EST["t"] = t
        _anotar(js, vivos)
        regs = []
        for x in prontos:
            p, _, vez = x
            real = fonte_real(p)
            j = _achar(js, p["casa_time"], p["fora_time"])
            c = j and j[1].get(p["mercado"])
            regs.append({"tipo": "pinn_alerta", "id": p["evento_id"], "merc": p["mercado"], "selecao": p["selecao"], "casa": p["casa"], "odd": real["odd"], "vez": vez,
                         "preco": c, "mudou": j[2] if j else None, "valor": round(movi.valor(movi.centro(c, real), real), 4) if c else None})
            x[2] += 1
        _FILA[:] = [x for x in _FILA if x[2] <= 2]
        fluxo.pinn(regs)
        return 1
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}", flush=True)       # sem detalhes: o log é público
        return 0


def fonte_real(p):
    import fonte365
    return fonte365.real(p)
