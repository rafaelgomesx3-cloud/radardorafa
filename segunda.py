"""DESLIGADA em 30/12/2026 (usuário: "tira essa segunda chance", "não existe apostar no mesmo mercado 2x"): uma aposta, um alerta. Não religar sem ele pedir.

SEGUNDA CHANCE do handicap da NBA (usuário, 30/12/2026: "pode programar a segunda chance"). O preço da casa anda rápido: muitas vezes o alerta chega e ela já não paga a mínima.
Se isso acontece e o valor volta para o MESMO time, sai outra mensagem, no máximo MAX por jogo contando a primeira, ESPERA segundos depois da anterior.
Temporada 2025/26 (backtest/segunda_chance.py; só quem dá pontos; odd com 32 s, entrada até 48 s depois, com o placar da mensagem): só o 1º alerta, Unibet +1,5 un e
Pinnacle +20,8; até 3, +6,4 (±10 de diferença) e +52,3 (±20), com o dobro de mensagens. No total de pontos não ajudou: fica de fora.

NÃO é aposta nova: a vaga do jogo é a mesma e nada entra a mais na planilha; a linha da primeira guarda o que saiu depois em "segunda", para medir.
O robô não sabe se o usuário apostou. Olha se deu para pegar: a casa pagou a mínima até JANELA segundos depois da mensagem, com o mesmo placar? Então cala. Sem preço dela nesse
tempo e com o placar parado, não dá para saber: também cala. Reiniciou o monitor, as chances abertas se perdem.
Os preços são os que o monitor já leu na volta."""
import re
import time
from datetime import timedelta

import bot
import movi
import nba_creditos as n
import propline

MAX, ESPERA, JANELA = 3, 96, 48
_J = {}                              # id do jogo -> a última mensagem e o que a casa pagou depois dela


def minimo(cfg):
    return cfg.get("nba_ev_rolando", .04)


def _guardar(cfg, i, p, ultima, vezes):
    pc, pf = (int(x) for x in ultima["placar_alerta"].split(" x "))
    _J[i] = {"p": p, "u": ultima, "vezes": vezes, "t": time.monotonic(), "h": n._agora(), "placar": (pc, pf), "minima": max(cfg.get("aovivo_odd_minima", 1.5), ultima["odd_justa"] * (1 + minimo(cfg))),
             "pagou": False, "viu": False, "mudou": False}


def anotar(cfg, enviadas):
    """Depois do envio normal: o handicap da NBA que saiu pode ter segunda chance."""
    for p in enviadas:
        if cfg.get("nba_segunda_chance", False) and p.get("sport_key") == n.SK and p.get("mercado") == "spreads" and p.get("nba_credito") and not p.get("odd_minima"):
            _guardar(cfg, int(p["evento_id"][1:]), p, p, 1)


def _time(selecao):
    return selecao.rsplit(" ", 1)[0]


def _na_linha(casa, linha, l, o):
    """O que a casa pagaria na linha do alerta, pelo preço de outra linha dela (ela costuma manter as antigas com outra odd)."""
    primeiro, alvo = _time(linha["selecao"]) == linha["casa_time"], float(linha["selecao"].split()[-1])
    if l == (alvo if primeiro else -alvo):
        return o["home" if primeiro else "away"]
    justa = movi.valor(movi.centro((l, o["home"], o["away"]), linha), {**linha, "odd": 1}) + 1
    return 1 / (max(.01, justa) * (1 / o["home"] + 1 / o["away"]))


def _olhar(x, e, precos, pc, pf):
    """Atualiza se a mensagem ainda valia: preço da mesma casa, de depois dela e com o mesmo placar."""
    x["mudou"] |= (pc, pf) != x["placar"]
    for casa, g in precos:
        if casa != x["u"]["casa"]:
            continue
        for l, o in g["spreads"].items():
            h = g.get("horas", {}).get(("spreads", l))
            if not h or not timedelta(0) <= h - x["h"] <= timedelta(seconds=JANELA):
                continue
            na_hora = propline.placar_em(e["id"], h)
            if na_hora and tuple(na_hora[1:]) != x["placar"]:
                continue
            x["viu"] = True
            x["pagou"] |= _na_linha(casa, x["u"], l, o) >= x["minima"] - .005


def _mensagem(cfg, linha, linhas):
    """O mesmo modelo do alerta (usuário, 30/12/2026: "mande só o alerta"); só o título diz que é a segunda chance."""
    un = linha["stake"] / cfg.get("unidade", 100)
    out = []
    for t, b in linhas:
        if t.startswith("🔴"):
            t = t.replace("🔴 🏀 Handicap", "🔁 🏀 Segunda chance · Handicap")
        elif t.startswith("EV"):
            t = re.sub(r"· [^·]*R\$ ?[\d.,]+.*$", f"· {un:.2g} un = R$ {linha['stake']:.0f}", t)
        out.append((t, b))
    return out


def rodada(cfg, avisados):
    """Uma por volta do monitor, depois dos alertas novos. Devolve as apostas cuja linha na planilha mudou. Um erro aqui nunca derruba o monitor."""
    mudou = []
    if not cfg.get("nba_segunda_chance", False) or not _J:
        return mudou
    for e, dec, pc, pf in list(n.VIVOS):
        x = _J.get(e["id"])
        if not x or x["pagou"] or x["vezes"] >= MAX or not n.HANDICAP[0] <= dec <= n.HANDICAP[1]:
            continue
        try:
            _olhar(x, e, n.el_vivo.precos(e["homeName"], e["awayName"], False, n._ODDS, n.SK, "spreads", n.NOME, None, n.VALE[0]), pc, pf)
            if x["pagou"] or time.monotonic() - x["t"] < ESPERA or not (x["viu"] or x["mudou"]):
                continue
            pts = n.projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
            al = pts and n.com_preco(cfg, e, dec, pc, pf, pts, credito=False, merc="spreads", vale=n.VALE[0])[0]
            al = al and _time(al[0]["selecao"]) == _time(x["p"]["selecao"]) and n.confirmar(cfg, al, e, dec, pc, pf, "spreads", False, True, avisados)
            if not al or _time(al[0]["selecao"]) != _time(x["p"]["selecao"]):
                continue
            linha, linhas = al
            linha["stake"] = min(linha["stake"], x["p"]["stake"])      # a vaga é a mesma: nunca mais que a primeira
            bot.enviar(cfg, movi.confirmar(cfg, linha, _mensagem(cfg, linha, linhas)), push=4)
            p, vezes = x["p"], x["vezes"] + 1
            p.setdefault("segunda", []).append({k: linha[k] for k in ("detectada", "selecao", "casa", "odd", "odd_justa", "ev", "minuto", "placar_alerta")})
            _guardar(cfg, e["id"], p, linha, vezes)
            mudou.append(p)
            print(f"NBA, {vezes}ª mensagem do jogo: {linha['jogo']} {linha['selecao']} @ {linha['odd']}", flush=True)
        except Exception as ex:
            print(f"segunda chance: {type(ex).__name__}", flush=True)
    return mudou
