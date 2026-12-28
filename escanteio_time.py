"""Escanteios do TIME que está perdendo por 1 ou 2 e é o mais forte (pedido do usuário, 26/12/2026). Entrou no lugar do total de escanteios
ao vivo, que segue em modo sombra (FILTRO_ANTIGA, nas quase entradas).

Medido em 1.583 jogos com o minuto de cada canto (backtest/cantos_placar.py): o placar quase não muda o total de cantos, muda quem bate.
Quem perde fica com 57% (1º tempo) e 60% (2º) dos que ainda saem; se é o mais forte, 74% e 72%. A chance vem de backtest/cantos_time.py:
em jogos que a conta não viu, previu 40% e saiu 42%, 50% e 51%, 60% e 60%. Não há histórico de odds ao vivo deste mercado, nem preço da
Pinnacle: o lucro só o teste mostra. Por isso o valor mínimo é maior e a aposta, menor.

Quem está atacando (pedido do usuário, 26/12/2026; backtest/quem_ganha_propoe.py, 898 jogos): se só quem GANHA ataca (3+ chutes a 0-1 em
10 min), ele bate 14% (±7) mais cantos do que o esperado e quem perde, 7% (±4) menos. Em jogos que a conta não viu, sem o ajuste ela dava 50% para
quem perde e saiu 46%; para quem ganha dava 50% e saiu 61% (com ajuste, 54%). Daí o ajuste e o Over de quem ganha nesse cenário.
Perder por 2 (backtest/dois_gols_atras.py, 1.073 jogos): quem perde bate 29% mais cantos do que a força dele diz, contra 21% perdendo por 1.
A conta já nasce de jogos assim; o peso a mais do 2º gol (4%) não se confirmou em jogos não vistos e ficou de fora. 3 gols: fora da regra.

Precisão (pedido do usuário, 26/12/2026: "os reds não podem ser maiores que os greens"; backtest/cantos_time_risco.py, 901 jogos): sem chance mínima
a regra daria 149 greens x 204 reds, porque escolhia odds altas. Para quem perde a conta era otimista (dizia 60%, saiu 55%): desconta 5 pontos.
Favorito empatando só passa com 55% de chance ou mais; abaixo disso, só anota.

Quem perde: a exigência acompanha a odd (pedido do usuário, 27/12/2026: "uma odd 3 com 37% de chance vale a pena a entrada"). Com menos de 55%,
passa a partir de 35% se o valor for de 10% ou mais, com até 0,5% da banca. backtest/cantos_chance_x_odd.py, 1.078 jogos não vistos, odd da casa
simulada: a chance baixa é confiável (dizia 40%, saiu 44%); quem perde deu 48 greens x 50 reds e +27% ±16 por aposta, contra 14 x 9 e +16% ±23 só com
55%. Favorito empatando, na mesma regra, deu 17 x 38 e -21%: ficou de fora.

Vale em todos os jogos para quem perde por 1 ou 2 (previsto 63%, saiu 67% em 879 jogos; simulação 30 greens x 18 reds) e para o favorito ou super
favorito (odd de antes até 1.80) empatando. Contexto pesa mais (pedidos do usuário, 26/12/2026; backtest/cantos_favorito.py): ser o favorito, ou o
jogo valer título, vaga em copas, rebaixamento, ou ser de copa. Como o contexto não aumentou os cantos (-3% ±6% entre favoritos), ele não entra na
chance: pesa no valor da aposta (sem contexto, metade). Favorito empatando também fica na metade: previsto 63%, saiu 60%, simulação 18 x 29. Quem ganha atacando sozinho saiu da regra (escanteio_time_quem_ganha).

Stats (pedido do usuário, 26/12/2026; backtest/cantos_time_risco.py, parte K): dos 40' ao intervalo alerta como nos outros minutos, sem a espera do
Over 1.5: previsto 66%, saiu 71% em 602 jogos. Sem os chutes dos últimos minutos não alerta. Dos 46' em diante, time com menos de 1 chute a cada 10 min no jogo perde mais
3 pontos: previsto 65% e saiu 62%, contra 70 a 72% de quem chuta mais.

Força (pedido do usuário, 26/12/2026: "o Hull não é favorito contra o Liverpool"; backtest/cantos_favorito.py, parte H, 450 jogos): só pelo saldo de gols
da temporada o Hull (odd 5.10) saía igual ao Liverpool (1.68). Agora a odd de antes do jogo entra junto com o saldo. Em azarões com saldo parecido
(40 jogos) a conta antiga previa 65% e saiu 58%; com a odd, 65% e 64%. No geral o ganho é pequeno e não está provado (+5,8 ±6,9). Sem a odd, conta antiga.

Odd mínima própria de 1.80 (pedido do usuário, 26/12/2026: "1.57 não quero, o risco x retorno é alto nesse mercado"): a 1.57, 4 reds pedem 7 greens; a 1.80,
5. O canto limite segue com cantos_odd_minima. Valor mínimo de 8% (era 5%), também a pedido."""
import math

import coletor

TIPO = "Escanteios do time"
FILTRO_SOMBRA = "escanteios do time: modo sombra (passou na regra)"
FILTRO_A_MAIS = "escanteios do favorito com jogador a mais (sombra)"  # antes dos 65' ou fora dos critérios
FILTRO_ANTIGA = "regra antiga de escanteios (sombra)"
# base, tempo, força, casa, só ele ataca, só o outro ataca, dispersão
PERDE = (-2.5707, 0.9227, 0.2508, 0.1915, 0.1122, -0.0785, 8.0)
PERDE_ODD = (-2.1868, 0.9060, 0.1421, 0.0328, 0.0304, -0.0839, 8.5)  # com a odd de antes do jogo
PESO_ODD = -0.2693  # x ln(odd de antes de quem perde)
GANHA = (-4.186, 1.2297, 0.1213, 0.2081, 0.1474, -0.1004, 5.0)
EMPATA = (-3.2673, 1.0479, 0.1716, 0.2485, 0.0922, -0.1017, 8.0)


def ataque(meu, dele):
    """1 = só ele ataca (3+ chutes a 0-1 nos últimos 10 min), -1 = só o outro, 0 = nenhum dos dois casos ou sem dados."""
    if meu is None or dele is None:
        return 0
    return 1 if meu >= 3 and dele <= 1 else -1 if dele >= 3 and meu <= 1 else 0


def chance(faltam, minuto, forca, casa, atq=0, ganha=False, empata=False, odd=None):
    """Chance de o time bater `faltam` cantos ou mais até o fim (binomial negativa). odd: a de antes do jogo, só para quem perde."""
    com_odd = bool(odd) and not ganha and not empata
    base, tempo, fo, ca, ele, outro, r = GANHA if ganha else EMPATA if empata else PERDE_ODD if com_odd else PERDE
    base += PESO_ODD * math.log(max(odd, 1.01)) if com_odd else 0
    mu = math.exp(base + tempo * math.log(97 - minuto) + fo * forca + ca * bool(casa) + (ele if atq > 0 else outro if atq < 0 else 0))
    p = r / (r + mu)
    termo = p ** r
    soma = termo
    for k in range(1, faltam):
        termo *= (r + k - 1) / k * (1 - p)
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


def disputa(sk, nec):
    """O jogo vale algo para o time? Título, vaga em copas ou rebaixamento na tabela (contexto.necessidade), ou é jogo de copa."""
    if nec and nec["precisa"]:
        return True
    return not (nec and nec["sem_objetivo"]) and any(x in sk for x in ("_cup", "copa", "coppa", "coupe", "pokal", "taca", "beker", "uefa", "conmebol"))


def chance_ok(cfg, p, ev, perde):
    """A chance basta para passar? 55% ou mais; para quem perde, também a partir de 35% quando o valor é de 10% ou mais."""
    if p >= cfg.get("escanteio_time_chance_min", 0.55):
        return True
    return perde and p >= cfg.get("escanteio_time_chance_min_perde", 0.35) and ev >= cfg.get("escanteio_time_ev_chance_baixa", 0.10)


def avaliar(cfg, linhas, batidos, minuto, f, casa, atq=0, ganha=False, empata=False, odd_antes=None):
    """(linha, odd, ev, chance, motivo para só anotar ou None) do melhor Over do time, ou None. `linhas`: {linha: {Over, Under}} da Unibet."""
    melhor = None
    for linha, k in linhas.items():
        odd = k.get("Over", 0)
        if len(k) != 2 or linha % 1 != 0.5 or linha < batidos or not cfg.get("escanteio_time_odd_minima", 1.80) <= odd <= cfg.get("odd_maxima", 3.5):
            continue
        p = chance(int(linha + 0.5) - batidos, minuto, f, casa, atq, ganha, empata, odd_antes) - (0 if ganha or empata else cfg.get("escanteio_time_desconto_perde", 0.05))
        ev = p * odd - 1
        if ev < cfg.get("escanteio_time_ev_minimo", 0.08):
            continue
        # conta muito longe da casa: quase sempre é canto que uma das leituras ainda não contou
        longe = ev > cfg.get("desajuste_ev_maximo", 0.25) or abs(p - coletor._shin(k)["Over"]) > cfg.get("escanteio_time_divergencia_max", 0.15)
        motivo = "chance muito longe da casa" if longe else "chance abaixo do mínimo" if not chance_ok(cfg, p, ev, not ganha and not empata) else None
        nota = (motivo is None, p >= cfg.get("escanteio_time_chance_min", 0.55), ev)  # a linha de 55% ou mais tem preferência sobre a de odd alta
        if melhor is None or nota > (melhor[4] is None, melhor[3] >= cfg.get("escanteio_time_chance_min", 0.55), melhor[2]):
            melhor = (linha, odd, ev, p, motivo)
    return melhor
