"""Odd justa AO VIVO pela NOSSA conta, em MODO SOMBRA (pedido do usuário, 28/12/2026: "você calcula o valor justo"). SÓ ANOTA: nenhuma consulta nova,
nenhum alerta muda. Serve para decidir se a Pinnacle pode deixar de ser obrigatória ao vivo.

Basquete: projeção nova de projecao.py (placar de agora + expectativa de antes do jogo) com a margem de erro MARGEM. Futebol: aovivo.chance_mais (chance de
Over 2.5 antes do jogo + minuto + gols que faltam), medida dos 20 aos 60'.
Prova inicial (backtest/conta_propria_linhas.py, NBA, 21 jogos de 26 a 28/12, uma foto a cada 2 min): erro da chance 0,675 na nossa, 0,726 na cópia da
Pinnacle, 0,694 na Unibet (menor = melhor). Melhor que a cópia da Pinnacle; contra a Unibet ainda não está provado.

Vai para o repositório PRIVADO, junto das linhas do basquete (LINHAS_PASTA/justa/AAAA-MM-DD/<rodada>.jsonl); sem a pasta (PC, testes) nada é gravado.
Desligar: "justa_sombra": false. A comparação com o placar final é feita depois, com a base do radar-stats."""
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import linhas_nba

# desvio do que falta fazer, no começo do jogo e no fim de cada quarto: 478 jogos da NBA 2026/27 (backtest/conta_propria.py)
MARGEM = {"total": (17.7, 15.9, 13.2, 9.6, 2.0), "hcp": (14.1, 13.2, 10.8, 7.7, 1.5)}
CADA = 2  # minutos de jogo entre duas anotações do mesmo mercado
_ULT = {}


def margem(merc, quartos):
    t, a = MARGEM[merc], min(3, max(0, int(quartos)))
    return t[a] + (t[a + 1] - t[a]) * (min(quartos, 4) - a)


def chance_basquete(merc, centro, linha, quartos):
    """Chance de o final passar de `linha`. total: soma dos pontos; hcp: vantagem do mandante somada ao handicap dele passar de zero."""
    folga = centro - linha if merc == "total" else centro + linha
    return min(.97, max(.03, .5 + .5 * math.erf(folga / margem(merc, quartos) / math.sqrt(2))))


def _gravar(cfg, reg, agora):
    pasta = os.environ.get("LINHAS_PASTA")
    k = (reg["id"], reg["merc"])
    if not pasta or not cfg.get("justa_sombra", True) or reg["min"] - _ULT.get(k, -99) < CADA:
        return False
    arq = Path(pasta) / "justa" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": agora.strftime("%Y-%m-%dT%H:%M:%SZ"), **reg}, ensure_ascii=False, separators=(",", ":")) + "\n")
    _ULT[k] = reg["min"]
    return True


def _seguro(f):
    def g(*a, **k):
        try:
            return f(*a, **k)
        except Exception as ex:  # sem detalhes: o log é público; um erro aqui nunca derruba o monitor
            print(f"odd justa (sombra): {type(ex).__name__}", flush=True)
            return 0
    return g


@_seguro
def basquete(cfg, e, liga, dec, placar, tot, P, of, idade, pontos, resultado, agora=None):
    """pontos: (casa, fora) projetados; resultado: (casa, fora) para o handicap, ou None sem a linha de antes do jogo."""
    agora, n = agora or datetime.now(timezone.utc), 0
    pin, uni, _ = linhas_nba.montar(P, of, e["homeName"], e["awayName"])
    for merc, centro in (("total", pontos and sum(pontos)), ("hcp", resultado and resultado[0] - resultado[1])):
        u = (uni or {}).get(merc)
        if centro is None or not u:
            continue
        n += _gravar(cfg, {"esp": "basquete", "liga": liga, "id": e["id"], "jogo": f"{e['homeName']} x {e['awayName']}", "inicio": e.get("start"), "min": round(dec, 1), "placar": list(placar), "merc": merc,
                           "uni": u, "pin": pin[merc], "idade": None if idade is None else round(idade), "centro": round(centro, 1), "nossa": round(chance_basquete(merc, centro, u[0], 4 * dec / tot), 4)}, agora)
    return n


@_seguro
def futebol(cfg, ev, liga, minuto, gc, gf, K, P, over25, chance_mais, agora=None):
    agora = agora or datetime.now(timezone.utc)
    vale = {l: o for l, o in (K.get("gols") or {}).items() if l % 1 == .5 and l > gc + gf}
    u = linhas_nba._principal(vale, "Over", "Under")
    if not u or not over25 or not 0 < over25 < 1:
        return 0
    pin = linhas_nba._par((P.get("gols") or {}).get(u[0]), "over", "under")
    return int(_gravar(cfg, {"esp": "futebol", "liga": liga, "id": ev["id"], "jogo": f"{ev['homeName']} x {ev['awayName']}", "inicio": ev.get("start"), "min": minuto, "placar": [gc, gf], "merc": "gols",
                             "uni": u, "pin": pin and [u[0], *pin], "idade": None if P.get("idade") is None else round(P["idade"]), "over25": round(over25, 4),
                             "nossa": round(chance_mais(int(u[0] + .5) - gc - gf, minuto, over25), 4)}, agora))
