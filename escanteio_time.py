"""Escanteios do TIME que está perdendo por 1 ou 2 e é o mais forte (pedido do usuário, 26/12/2026). Entrou no lugar do total de escanteios
ao vivo, que segue em modo sombra (FILTRO_ANTIGA, nas quase entradas).

Medido em 1.583 jogos com o minuto de cada canto (backtest/cantos_placar.py): o placar quase não muda o total de cantos, muda quem bate.
Quem perde fica com 57% (1º tempo) e 60% (2º) dos que ainda saem; se é o mais forte, 74% e 72%. A chance vem de backtest/cantos_time.py:
em jogos que a conta não viu, previu 40% e saiu 42%, 50% e 51%, 60% e 60%. Não há histórico de odds ao vivo deste mercado, nem preço da
Pinnacle: o lucro só o teste mostra. Por isso o valor mínimo é maior e a aposta, menor."""
import math

import coletor

TIPO = "Escanteios do time"
FILTRO_ANTIGA = "regra antiga de escanteios (sombra)"
BASE, TEMPO, FORCA, CASA, R = -2.6478, 0.9437, 0.2769, 0.2177, 7.6


def chance(faltam, minuto, forca, casa):
    """Chance de o time que perde bater `faltam` cantos ou mais até o fim (binomial negativa)."""
    mu = math.exp(BASE + TEMPO * math.log(97 - minuto) + FORCA * forca + CASA * bool(casa))
    p = R / (R + mu)
    termo = p ** R
    soma = termo
    for k in range(1, faltam):
        termo *= (R + k - 1) / k * (1 - p)
        soma += termo
    return 1 - soma if faltam > 0 else 1.0


def forca(lg, casa, fora, atras):
    """Saldo de gols por jogo de quem perde menos o do adversário, na temporada (ESPN). None sem 5 jogos de cada."""
    import analista
    import contexto
    import futebol_perfil
    jogos = futebol_perfil._jogos(lg) if lg else []
    times = list({j[1] for j in jogos} | {j[2] for j in jogos})
    saldo = []
    for nome in (casa, fora):
        k = contexto.achar(nome, times) or analista.casar(nome, times, 0.8)
        g = [(j[3] - j[4]) if j[1] == k else (j[4] - j[3]) for j in jogos if k and k in (j[1], j[2])]
        if len(g) < 5:
            return None
        saldo.append(sum(g) / (len(g) + 5))
    return saldo[0] - saldo[1] if atras == "casa" else saldo[1] - saldo[0]


def avaliar(cfg, linhas, batidos, minuto, f, casa):
    """(linha, odd, ev, chance, motivo para só anotar ou None) do melhor Over do time, ou None. `linhas`: {linha: {Over, Under}} da Unibet."""
    melhor = None
    for linha, k in linhas.items():
        odd = k.get("Over", 0)
        if len(k) != 2 or linha % 1 != 0.5 or linha < batidos or not cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5):
            continue
        p = chance(int(linha + 0.5) - batidos, minuto, f, casa)
        ev = p * odd - 1
        if ev < cfg.get("escanteio_time_ev_minimo", 0.08):
            continue
        # conta muito longe da casa: quase sempre é canto que uma das leituras ainda não contou
        longe = ev > cfg.get("desajuste_ev_maximo", 0.25) or abs(p - coletor._shin(k)["Over"]) > cfg.get("escanteio_time_divergencia_max", 0.15)
        motivo = "chance muito longe da casa" if longe else None if f > 0 else "quem perde é o mais fraco"
        if melhor is None or (motivo is None, ev) > (melhor[4] is None, melhor[2]):
            melhor = (linha, odd, ev, p, motivo)
    return melhor
