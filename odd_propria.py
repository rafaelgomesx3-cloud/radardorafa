"""Odd justa AO VIVO pela NOSSA conta, em MODO SOMBRA (pedido do usuário, 28/12/2026: "você calcula o valor justo"). No basquete SÓ ANOTA:
nenhuma consulta nova, nenhum alerta muda. No futebol, mista() também vale para alertar Overs (aovivo._sem_pinnacle, "odd_propria_futebol"). Serve para decidir se a Pinnacle pode deixar de ser obrigatória ao vivo.

Basquete: projeção nova de projecao.py (placar de agora + expectativa de antes do jogo) com a margem de erro MARGEM. Futebol: aovivo.chance_mais (chance de
Over 2.5 antes do jogo + minuto + gols que faltam), medida dos 20 aos 60' e, em
backtest/calibrar_futebol.py, também dos 10 aos 80' (mesmos 1.820 jogos: disse 55/65/75%, saiu 57/67/76%).
Prova inicial (backtest/conta_propria_linhas.py, NBA, 21 jogos de 26 a 28/12, uma foto a cada 2 min): erro da chance 0,674 na nossa, 0,723 na cópia da
Pinnacle, 0,694 na Unibet (menor = melhor). Melhor que a cópia da Pinnacle; contra a Unibet ainda não está provado.

Vai para o repositório PRIVADO, junto das linhas do basquete (LINHAS_PASTA/justa/AAAA-MM-DD/<rodada>.jsonl); sem a pasta (PC, testes) nada é gravado.
Desligar: "justa_sombra": false. A comparação com o placar final é feita depois, com a base do radar-stats."""
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist

import linhas_nba

# erro da projeção (pontos) por minuto: o ponto que mais acerta a chance em 1.258 jogos da NBA 2025/26, com as fórmulas do monitor
# (backtest/calibrar_margem.py). Em jogos não vistos: disse 25/35/57/65/75/85%, saiu 25/36/57/65/76/86% no total e 25/35/58/66/75/85% no handicap.
# Menor que isto a conta fica confiante demais; maior, deixa passar valor.
MINUTOS = (6, 9, 12, 15, 18, 21, 24, 27, 30, 33, 36, 39, 42, 44, 46)
MARGEM = {"total": (18.1, 17.1, 15.5, 15.3, 14.9, 13.7, 13.3, 12.3, 11.3, 10.5, 9.5, 8.5, 7.1, 6.1, 4.7),
          "hcp": (13.1, 12.9, 12.7, 12.1, 11.5, 10.9, 10.7, 10.1, 9.3, 8.7, 7.9, 6.9, 5.9, 4.9, 3.7),
          "time": (11.5, 11.1, 10.5, 10.3, 9.7, 9.1, 8.7, 8.3, 7.7, 7.1, 6.5, 5.7, 4.7, 3.9, 3.1)}  # pontos de um time: disse 58/65/74/85%, saiu 59/66/76/86%
CADA = 2  # minutos de jogo entre duas anotações do mesmo mercado
_ULT = {}


# EuroLeague: 656 jogos de 2024/25 e 2025/26, medida numa temporada e conferida na outra (backtest/calibrar_margem_el.py). Disse 57/65/75/85%, saiu
# 57/66/77/86% no total, 59/67/76/86% no handicap e, nos pontos de um time, disse 59/66/75/85%, saiu 61/66/76/87%. A projeção de pontos sai baixa nas duas temporadas: soma 1 ponto (0,5 por time), o que menos errou na outra
MINUTOS_EL = (5, 8, 10, 13, 15, 18, 20, 23, 25, 28, 30, 33, 35, 37, 38)
MARGEM_EL = {"total": (15.3, 14.8, 14.4, 13.5, 12.6, 12.3, 11.9, 11.3, 10.3, 9.3, 8.4, 7.3, 6.4, 5.6, 4.9),
             "hcp": (11.1, 10.5, 10.3, 10.1, 9.9, 9.5, 9.1, 8.5, 8.3, 7.9, 7.3, 6.3, 5.5, 4.5, 3.7),
             "time": (9.9, 9.5, 9.1, 8.7, 8.5, 8.1, 7.9, 7.3, 6.9, 6.3, 5.9, 5.1, 4.3, 3.7, 3.1)}
MAIS_EL = {"total": 1.0, "hcp": 0.0, "time": 0.5}


def margem(merc, quartos, el=False):
    minutos, v = (MINUTOS_EL, MARGEM_EL[merc]) if el else (MINUTOS, MARGEM[merc])
    m = min(minutos[-1], max(minutos[0], (10 if el else 12) * quartos))
    for a, b, x, y in zip(minutos, minutos[1:], v, v[1:]):
        if m <= b:
            return x + (y - x) * (m - a) / (b - a)


def chance_basquete(merc, centro, linha, quartos, el=False):
    """Chance de o final passar de `linha`. total: soma dos pontos; time: pontos de um time; hcp: vantagem do mandante somada ao handicap dele passar de zero."""
    centro += MAIS_EL[merc] if el else 0
    folga = centro - linha if merc != "hcp" else centro + linha
    return min(.97, max(.03, .5 + .5 * math.erf(folga / margem(merc, quartos, el) / math.sqrt(2))))


def centro(merc, linha, a, b, quartos):
    """O que a casa espera, pela linha e pelas duas odds dela sem a margem (o contrário de chance_basquete). hcp: linha = handicap do mandante; devolve a vantagem dele."""
    return (-linha if merc == "hcp" else linha) + margem(merc, quartos) * NormalDist().inv_cdf((1 / a) / (1 / a + 1 / b))


def mista(nossa, a, b, peso=.5):
    """Chance usada para medir valor: metade a nossa conta, metade a da Unibet sem a margem dela. Quando as duas discordam muito, o mercado costuma
    saber algo (lesão, reservas): a nossa sozinha aceitaria valor falso. Meio a meio MEDIDO em 29/12/2026
    com odds reais (backtest/precificacao_basquete.py, 742 jogos da NBA e 302 da EuroLeague): erra menos que a casa sozinha nos mercados e minutos
    em uso, e nenhum outro peso ganhou em todos. Não ajuda no total da NBA antes dos 24' nem no total da EuroLeague, que estão fora da regra."""
    u, n = (1 / a) / (1 / a + 1 / b), min(.97, max(.03, nossa))
    z = peso * math.log(n / (1 - n)) + (1 - peso) * math.log(u / (1 - u))
    return round(1 / (1 + math.exp(-z)), 4)


def _gravar(cfg, reg, agora):
    pasta = os.environ.get("LINHAS_PASTA")
    k = (reg["id"], reg["merc"])
    if not pasta or not cfg.get("justa_sombra", True) or reg["min"] - _ULT.get(k, -99) < CADA:
        return False
    arq = Path(pasta) / "justa" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
    arq.parent.mkdir(parents=True, exist_ok=True)
    reg["mista"] = mista(reg["nossa"], *reg["uni"][1:])  # nossa e mista = chance do Over ou do mandante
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
                           "uni": u, "pin": pin[merc], "idade": None if idade is None else round(idade), "centro": round(centro, 1), "nossa": round(chance_basquete(merc, centro, u[0], 4 * dec / tot, tot == 40), 4)}, agora)
    for i, lado in enumerate(("home", "away")):  # pontos de cada time: Unibet em of["parciais"][(0, lado)], Pinnacle em P["times"][lado]
        u = linhas_nba._principal(((of or {}).get("parciais") or {}).get((0, lado)), "Over", "Under")
        if not pontos or not u:
            continue
        x = linhas_nba._par(((P.get("times") or {}).get(lado) or {}).get(u[0]), "over", "under")
        n += _gravar(cfg, {"esp": "basquete", "liga": liga, "id": e["id"], "jogo": f"{e['homeName']} x {e['awayName']}", "inicio": e.get("start"), "min": round(dec, 1), "placar": list(placar), "merc": ("time_casa", "time_fora")[i],
                           "uni": u, "pin": x and [u[0], *x], "idade": None if idade is None else round(idade), "centro": round(pontos[i], 1), "nossa": round(chance_basquete("time", pontos[i], u[0], 4 * dec / tot, tot == 40), 4)}, agora)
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
