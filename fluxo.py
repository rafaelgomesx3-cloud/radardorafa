"""Registro do caminho das odds do basquete ao vivo (usuário, 29/12/2026: "monitore o fluxo de transmissão das odds, podemos calibrar amanhã"). SÓ ANOTA: não muda alerta,
não faz consulta. Vai para o repositório PRIVADO, junto das linhas do basquete (LINHAS_PASTA/fluxo/AAAA-MM-DD/<rodada>.jsonl); sem a pasta (PC, testes) nada é gravado.
Os tipos de linha, com a hora em UTC:
  placar  leitura nova do placar: minuto de jogo e pontos
  odd     preço que MUDOU de hora na PropLine: casa, mercado, linha principal, as duas odds, hora do preço na casa (h) e quando o robô viu (t). t - h = atraso
  caca    odd que paga acima das outras casas e o que a bet365 dizia dela na hora (caca.py); bet365 = o mesmo, nos alertas (movi.py)
  pinn, pinn_alerta  a Pinnacle do pinnodds.com: preço dos jogos, e o valor de cada alerta por ela
  direta, direta_placar  cada mudança de preço e de placar que a ligação direta com a bet365 empurrou (movi_ws.py)
  leitura365  tudo o que veio em cada consulta à bet365, a liga inteira
  conta   aposta com valor no placar de agora: idade da odd, valor agora, valor com o placar da hora da odd e o que o robô fez (seguiu, atrasada sem placar, sem valor na hora)"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

LIGADO = [True]                 # config "fluxo_odds" (fontes.ligar)
_VISTO = {}                     # chave -> último valor gravado: repetição não entra
_z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")


def _gravar(regs):
    pasta = os.environ.get("LINHAS_PASTA")
    if not regs or not pasta:
        return
    agora = datetime.now(timezone.utc)
    arq = Path(pasta) / "fluxo" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in regs)


def _seguro(f):
    """Um erro aqui nunca derruba o monitor. Sem detalhes no log, que é público."""
    def g(*a, **k):
        if LIGADO[0] and os.environ.get("LINHAS_PASTA"):
            try:
                f(*a, **k)
            except Exception as ex:
                print(f"fluxo das odds: {type(ex).__name__}", flush=True)
    return g


@_seguro
def placar(jogo, hora, dec, pc, pf):
    _gravar([{"tipo": "placar", "t": _z(hora), "id": str(jogo), "min": round(dec, 2), "placar": [pc, pf]}])


@_seguro
def nomes(jogo, casa, fora, liga):
    """Uma vez por jogo: liga o número do placar ao nome dos times, que é como a odd chega."""
    if _VISTO.get(("nome", jogo)) is None:
        _VISTO["nome", jogo] = 1
        _gravar([{"tipo": "jogo", "id": str(jogo), "casa": casa, "fora": fora, "liga": liga}])


@_seguro
def odds(sk, casas, agora):
    """casas: função que devolve {casa: {id: jogo}} no formato de propline.converter."""
    import linhas_nba
    regs = []
    for casa, js in casas().items():
        for i, g in js.items():
            for merc, a, b in (("totals", "over", "under"), ("spreads", "home", "away")):
                p = linhas_nba._principal(g[merc], a, b)
                h = p and g["horas"].get((merc, p[0]))
                if not h or _VISTO.get((i, casa, merc)) == (h, *p):
                    continue
                _VISTO[i, casa, merc] = (h, *p)
                regs.append({"tipo": "odd", "t": _z(agora), "h": _z(h), "liga": sk, "id": i, "jogo": f"{g['casa']} x {g['fora']}", "casa": casa, "merc": merc, "linha": p[0], "odds": p[1:]})
    _gravar(regs)


@_seguro
def conta(jogo, dec, placar_, merc, selecao, casa, odd, hora_odd, ev_agora, ev_antes, fez):
    k, v = ("conta", jogo, casa, merc, selecao), (odd, hora_odd, tuple(placar_), fez)
    if _VISTO.get(k) == v:
        return
    _VISTO[k] = v
    agora = datetime.now(timezone.utc)
    _gravar([{"tipo": "conta", "t": _z(agora), "id": str(jogo), "min": round(dec, 2), "placar": list(placar_), "merc": merc, "selecao": selecao, "casa": casa, "odd": odd,
              "idade": round((agora - hora_odd).total_seconds()) if hora_odd else None, "ev": round(ev_agora, 4), "ev_antes": None if ev_antes is None else round(ev_antes, 4), "fez": fez}])


@_seguro
def direta(m):
    """Cada mudança de preço e de placar da ligação direta com a bet365 (movi_ws.py), com a hora em que chegou: mede o atraso de verdade."""
    f, agora = str(m.get("fixture") or ""), _z(datetime.now(timezone.utc))
    if m.get("type") in ("snapshot", "delta"):
        _gravar([{"tipo": "direta", "t": agora, "id": f, "foto": m["type"] == "snapshot", "odds": [[q.get("line"), q.get("side"), q.get("handicap"), q.get("odds_dec"), bool(q.get("suspended")), q.get("ts")]
                                                                                                    for q in m.get("quotes") or []]}])
    elif m.get("type") == "stats":
        s = m.get("stats") or {}
        p = [(s.get(x) or {}).get("points") for x in ("home", "away")]
        if _VISTO.get(("direta", f)) != p:
            _VISTO["direta", f] = p
            _gravar([{"tipo": "direta_placar", "t": agora, "id": f, "placar": p, "relogio": s.get("clock"), "quarto": s.get("period")}])


@_seguro
def leitura365(sk, d):
    """Tudo o que veio numa consulta à bet365 (a liga inteira), para calibrar a conta depois (usuário, 30/12/2026: "vai gravando que sábado sentamos"). Nenhuma consulta a mais."""
    agora = _z(datetime.now(timezone.utc))
    _gravar([{"tipo": "leitura365", "t": agora, "liga": sk, "casa": m["home"], "fora": m["away"], "visto": m.get("last_live_seen"), "servidor": d.get("server_time"), "placar": m.get("score"), "relogio": m.get("clock"),
              "odds": [[q.get("line"), q.get("side"), q.get("handicap"), q.get("odds_dec"), bool(q.get("suspended"))] for q in m.get("quotes") or [] if q.get("group_id") == "112"]}
             for m in d.get("matches") or [] if m.get("in_play")])


@_seguro
def placar365(jogo, nosso, dela):
    """A conta foi refeita com o placar da bet365, que estava à frente do nosso."""
    _gravar([{"tipo": "placar365", "t": _z(datetime.now(timezone.utc)), "id": jogo, "nosso": nosso, "dela": dela}])


@_seguro
def pinn(regs):
    """Pinnacle como referência (pinnodds.py): o preço de cada jogo e o valor dos alertas segundo ela."""
    agora = _z(datetime.now(timezone.utc))
    _gravar([{**r, "t": agora} for r in regs])


@_seguro
def bet365(linha, vez, preco, valor):
    """Consulta de confirmação do alerta (movi.py): o preço da bet365 fica só aqui, no privado."""
    _gravar([{"tipo": "bet365", "t": _z(datetime.now(timezone.utc)), "id": linha["evento_id"], "merc": linha["mercado"], "selecao": linha["selecao"], "casa": linha["casa"], "odd": linha["odd"],
              "vez": vez, "preco": preco, "valor": None if valor is None else round(valor, 4)}])


@_seguro
def caca(regs):
    t = _z(datetime.now(timezone.utc))
    _gravar([{"tipo": "caca", "t": t, **r} for r in regs])
