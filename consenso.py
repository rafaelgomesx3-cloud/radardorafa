"""Preço justo do basquete ao vivo pelas OUTRAS casas (usuário, 29/12/2026: "seus cálculos estão superestimando o valor das odds"; config "nba_justa_mercado").

Medido na noite de 29/12: nas contas em que a nossa projeção via +7 a +9% de valor, as outras casas davam -3% (handicap) e -12% (total). Aqui a projeção não cria valor:
- cada casa vira um centro (total ou vantagem esperada no fim) pela linha principal dela, sem a margem; vale a mediana, com peso dobrado para Pinnacle e FanDuel;
- as casas da mesma plataforma (Unibet, BetRivers, betPARX, Bally) dão a mesma odd: contam como UM voto e nunca julgam uma à outra;
- o alerta só sai se a casa ATUALIZOU o preço e continuou pagando: em 77% das vezes o valor some na atualização seguinte."""
from datetime import datetime, timezone
from statistics import NormalDist

import linhas_nba
import odd_propria

IRMAS = ({"unibet", "unibet_ro", "betrivers", "betparx", "ballybet"},)
PESO = {"pinnacle": 2, "fanduel": 2}
VOTOS = 3                            # casas independentes, no mínimo
JUNTO = 20                           # a odd das outras pode ser até tantos segundos mais velha que a da casa julgada
SEGUE, ESPERA = .98, 150             # "continua pagando": mesma linha, pelo menos 98% da odd, vista de novo em até 150 s
LADOS = {"totals": ("over", "under"), "spreads": ("home", "away")}
TIPO = {"totals": "total", "spreads": "hcp"}
_N = NormalDist()
_VISTAS = {}                         # (jogo, mercado, casa) -> (hora da odd, linha, {lado: odd}, {lados com valor})


def _grupo(k):
    return next((min(g) for g in IRMAS if k in g), k)


def principal(g, merc):
    """(linha, odd, odd, hora) da linha principal da casa, ou None."""
    x = linhas_nba._principal(g.get(merc), *LADOS[merc]) if g else None
    h = g["horas"].get((merc, x[0])) if x else None
    return (*x[:3], h) if h else None


def centro(precos, merc, casa, hora, quartos):
    """(centro, votos) pelas outras casas; None com menos de VOTOS independentes."""
    votos, dp = {}, odd_propria.margem(TIPO[merc], quartos)
    for k, g in precos.items():
        x, gr = principal(g, merc), _grupo(k)
        if gr == _grupo(casa) or not x or (hora - x[3]).total_seconds() > JUNTO or gr in votos and votos[gr][0] >= x[3]:
            continue
        z = dp * _N.inv_cdf((1 / x[1]) / (1 / x[1] + 1 / x[2]))
        votos[gr] = x[3], (x[0] if merc == "totals" else -x[0]) + z, PESO.get(k, 1)
    if len(votos) < VOTOS:
        return None
    vs = sorted(c for _, c, p in votos.values() for _ in range(p))
    m = len(vs) // 2
    return (vs[m] if len(vs) % 2 else (vs[m - 1] + vs[m]) / 2), len(votos)


def chances(c, merc, linha, quartos):
    p = odd_propria.chance_basquete(TIPO[merc], c, linha, quartos)
    return p, 1 - p


def olhar(jogo, precos, merc, casa, quartos, minimo=.01, teto=.15, agora=None):
    """Lados que a casa paga acima das outras E continuou pagando depois de atualizar: [(lado, linha, odd, chance, hora, centro, votos)]."""
    x = principal(precos.get(casa), merc)
    if not x:
        return []
    linha, a, b, hora = x
    k, antes = (jogo, merc, casa), _VISTAS.get((jogo, merc, casa))
    if antes and hora <= antes[0]:       # a casa não atualizou: vale o que já se sabia dela
        return antes[4] if antes[4] and ((agora or datetime.now(timezone.utc)) - hora).total_seconds() <= 60 else []
    c, out, bons = centro(precos, merc, casa, hora, quartos), [], set()
    for lado, odd, p in zip(LADOS[merc], (a, b), chances(c[0], merc, linha, quartos)) if c else ():
        if minimo <= p * odd - 1 <= teto:
            bons.add(lado)
            if antes and antes[1] == linha and lado in antes[3] and odd >= SEGUE * antes[2][lado] and (hora - antes[0]).total_seconds() <= ESPERA:
                out.append((lado, linha, odd, p, hora, c[0], c[1]))
    _VISTAS[k] = hora, linha, dict(zip(LADOS[merc], (a, b))), bons, out
    return out
