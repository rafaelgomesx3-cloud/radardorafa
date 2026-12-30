"""CAÇA AO VALOR na NBA ao vivo, EM SILÊNCIO (usuário, 30/12/2026: "não deixa sobrar créditos, não ultrapassando os 5 mil", "veja onde usar de forma assertiva",
"oportunidade + valor"). Gasta a sobra da MoviOdds (movi.py) onde ela mais separa valor real de falso: quando a Unibet, a Betano ou a Betway pagam MINIMO ou mais acima do
preço das outras casas (consenso.py), pergunta à bet365 na mesma hora. Medido em 29/12 (4 jogos com a bet365), pelo preço do mercado 1 a 3 min depois: nas de 5% ou mais,
+6,0% quando ela concorda e +1,7% quando não; nas de 1 a 3%, prejuízo dos dois jeitos: ali não se gasta.
Com a bet365 como fonte de alerta (fonte365.py), sobram para cá só as 10 primeiras consultas do dia.
SÓ ANOTA, no repositório privado (fluxo.py, tipo "caca"). Nenhum alerta muda. Serve para decidir se o mercado passa a gerar alertas. Desligar: "caca_sombra": false.
As odds são as que o monitor já leu da PropLine: nenhuma consulta a mais nela."""
import os
import time

import analista
import consenso
import fluxo
import movi
import nba_creditos
import propline

SK, ALVOS = "basketball_nba", ("unibet", "stoiximan", "betway")
MINIMO, TETO_EV, NOVA = .05, .15, 40        # NOVA: segundos que a leitura da PropLine ainda vale aqui
GERAL, MESMO = 45, 120                      # segundos entre consultas, e até perguntar de novo pelo mesmo jogo e mercado
_ULT = {"lida": None, "t": -1e9}
_PERGUNTOU = {}


def _leitura():
    """(relógio, jogos) da última consulta da NBA na PropLine, se é nova e ainda não foi vista aqui."""
    t, r = max(((v[0], v[1]) for k, v in propline._COPIA.items() if k[0] == SK), key=lambda x: x[0], default=(None, None))
    if t is None or t == _ULT["lida"] or time.monotonic() - t > NOVA:
        return None
    _ULT["lida"] = t
    return r


def candidatas(r, vivos, agora):
    """[(e, dec, mercado, casa, linha, lado, odd, valor)] que pagam de MINIMO a TETO_EV acima das outras casas."""
    fora = propline.FORA[0]
    por = {}
    for k in [*propline.CASAS, *propline._sombra()]:
        for i, g in propline.converter(r, SK, k, agora, 90).items():
            por.setdefault(i, {})[k] = g
    propline.FORA[0] = fora                 # esta conta é só dos preços usados nos alertas
    out = []
    for cs in por.values():
        g = next(iter(cs.values()))
        v = next((v for v in vivos if analista.casar(g["casa"], [v[0]["homeName"]], .6) and analista.casar(g["fora"], [v[0]["awayName"]], .6)), None)
        if not v or not nba_creditos.HANDICAP[0] <= v[1] <= nba_creditos.HANDICAP[1]:
            continue
        for merc in consenso.LADOS:
            for casa in ALVOS:
                x = consenso.principal(cs.get(casa), merc)
                c = x and consenso.centro(cs, merc, casa, x[3], v[1] / 12)
                for lado, odd, p in zip(consenso.LADOS[merc], x[1:3], consenso.chances(c[0], merc, x[0], v[1] / 12)) if c else ():
                    if MINIMO <= p * odd - 1 <= TETO_EV:
                        out.append((v[0], v[1], merc, casa, x[0], lado, odd, p * odd - 1))
    return out


def rodar(cfg):
    """Uma volta do monitor, depois dos alertas. Um erro aqui nunca derruba nada."""
    if not cfg.get("caca_sombra", False) or not os.environ.get("LINHAS_PASTA") or not movi._chave():
        return 0
    try:
        t, vivos = time.monotonic(), nba_creditos.VIVOS
        if not vivos or t - _ULT["t"] < GERAL:
            return 0
        r = _leitura()
        novas = [c for c in candidatas(r, vivos, propline._agora()) if t - _PERGUNTOU.get((c[0]["id"], c[2]), -1e9) >= MESMO] if r else []
        if not novas or not movi.sobra(guarda=movi.cota()["pode"] - 10 if cfg.get("movi_fonte", False) else 0):
            return 0
        d = movi._ler(SK, caca=True)
        _ULT["t"] = t
        if d is None:
            return 0
        regs = []
        for e, dec, merc, casa, l, lado, odd, ev in novas:
            _PERGUNTOU[e["id"], merc] = t
            alvo = l if merc == "totals" or lado == "home" else -l
            sel = f"{lado.capitalize()} {l:g}" if merc == "totals" else f"{e['homeName'] if lado == 'home' else e['awayName']} {alvo:+g}"
            linha = {"sport_key": SK, "mercado": merc, "quartos": dec / 12, "selecao": sel, "casa_time": e["homeName"], "odd": odd}
            p = movi.preco(d, e["homeName"], e["awayName"], merc)
            regs.append({"id": str(e["id"]), "min": round(dec, 2), "merc": merc, "selecao": sel, "casa": casa, "odd": odd, "mercado": round(ev, 4), "preco": p,
                         "bet365": round(movi.valor(movi.centro(p, linha), linha), 4) if p else None})
        fluxo.caca(regs)
        return len(regs)
    except Exception as ex:
        print(f"caça ao valor: {type(ex).__name__}", flush=True)      # sem detalhes: o log é público
        return 0
