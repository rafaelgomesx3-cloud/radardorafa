"""Caçador de linhas baixas (cantos ao vivo, pedido do usuário em 22/12/2026, "desde que dentro do método").

O alerta comum de escanteios só compara linhas IGUAIS na Unibet e na Pinnacle. Aqui entra o Over de uma linha mais baixa que a
principal da Pinnacle e que ela não oferece: a chance justa é levada da linha mais próxima da Pinnacle até a da Unibet.

A conta usa só os cantos que FALTAM, com variância de 1,5x a média (binomial negativa). A Poisson infla a linha baixa: em 22 jogos
da Pinnacle (22/12/2026), +1,9 ponto de chance a 1 canto de distância e +3,7 a 2, o que viraria EV falso. Com 1,5 a conta repete essa
escada; em 1.261 jogos reais a dispersão foi de ~1,15, então 1,5 erra para o lado seguro (chance menor).

Regras do método mantidas: Pinnacle recente, mesmo placar, momento do jogo, odd mínima e máxima, tetos de exposição. Mais rígido por
ser estimativa: EV a partir de 5%, até 2 cantos de distância, stake até 1% da banca. Desligar: "linha_baixa": false no config.json."""
import math

import coletor

TIPO = "Linha baixa"
DISP = 1.5


def _acima(media, corte):
    """P(faltarem mais de `corte` cantos)."""
    k, q = media / (DISP - 1), 1 / DISP
    p, soma = q ** k, 0.0
    for i in range(math.floor(corte) + 1):
        soma += p
        p *= (k + i) / (i + 1) * (1 - q)
    return 1 - soma


def _justa(media, corte):
    """Chance justa do Over; na linha inteira o empate devolve a aposta e sai da conta."""
    if corte % 1:
        return _acima(media, corte)
    g, p = _acima(media, corte), 1 - _acima(media, corte - 1)
    return g / (g + p) if g + p > 0 else 0.0


def levar(l0, p0, linha, atual):
    """P(Over linha) sabendo que P(Over l0) = p0, com `atual` cantos já batidos."""
    a, b = 0.02, 30.0
    for _ in range(40):
        m = (a + b) / 2
        a, b = (m, b) if _justa(m, l0 - atual) < p0 else (a, m)
    return _justa((a + b) / 2, linha - atual)


def cacar(cfg, uni, pin, atual):
    """Melhor linha baixa com valor: (linha, odd, ev, chance justa, linha de referência, linha principal), ou None.
    uni = {linha: {"Over", "Under"}}; pin = {linha: {"over", "under"}}; atual = cantos já batidos."""
    escada = {l: coletor._shin({"Over": v["over"], "Under": v["under"]})["Over"] for l, v in pin.items()
              if v.get("over") and v.get("under") and round(l * 2) == l * 2 and l > atual}
    if not escada:
        return None
    principal = min(escada, key=lambda l: abs(escada[l] - 0.5))
    melhor = None
    for linha, k in uni.items():
        if linha % 1 != 0.5 or not atual < linha < principal or linha in pin or not k.get("Over") or not k.get("Under"):
            continue
        l0 = min(escada, key=lambda l: (abs(l - linha), abs(escada[l] - 0.5)))
        if abs(l0 - linha) > cfg.get("linha_baixa_distancia_max", 2) or not 0.05 < escada[l0] < 0.95:
            continue
        odd, p = k["Over"], levar(l0, escada[l0], linha, atual)
        if not cfg.get("cantos_odd_minima", 1.57) <= odd <= cfg.get("odd_maxima", 3.5):
            continue
        if abs(coletor._shin(k)["Over"] - p) > cfg.get("aovivo_divergencia_max", 0.10):
            continue  # um dos lados atrasado ou suspenso
        ev = p * odd - 1
        if cfg.get("linha_baixa_ev_minimo", 0.05) <= ev <= cfg.get("ev_maximo", 0.15) and (not melhor or ev > melhor[2]):
            melhor = (linha, odd, ev, p, l0, principal)
    return melhor
