"""Canto ou gol no mesmo jogo: qual alerta sai primeiro (pedido do usuário, 26/12/2026). Nenhum barra o outro: a ordem só decide quem
usa primeiro o dinheiro do teto por jogo e por dia.

Medido em 1.362 jogos com alguém perdendo por 1 ou 2 (backtest/canto_ou_gol.py): os dois perdem juntos em 12% das vezes (10% se fossem
independentes), então com valor nos dois vale sair com os dois. Quem está atacando já entra na conta de cantos (escanteio_time.py).
O valor do gol vem do preço da Pinnacle. O do canto do time vem de conta própria, sem histórico de odds: aqui (só na ordem, não no
alerta) entra a média entre a nossa chance e a da casa. Esse meio a meio é suposição, a rever com os resultados."""

FILTRO_TETO = "teto de exposição (futebol)"

# Campeonatos com mais gol na faixa do over limite, do maior para o menor (pedido do usuário, 28/12/2026: "quando for alertar dê prioridade a eles").
# backtest/campeonatos_over_limite.py: esta temporada junto com 5 antigas; só entra liga com 80+ jogos e acima da média (média 50,7% no 1º tempo e
# 51,8% no 2º; a primeira tem 55% e 56%). A diferença é pequena e a odd já a conhece: muda a ordem e o aviso, nunca o valor nem corta alerta.
# Conferida em 31/12/2026: mesma ordem. Entra a Saudita no fim da lista (450 jogos em 2 temporadas: 52,2% e 53,8%, médias 51,0% e 51,9%).
OVER_LIMITE = {
    "1T": ("soccer_germany_bundesliga", "soccer_netherlands_eredivisie", "soccer_usa_mls", "soccer_spl", "soccer_belgium_first_div", "soccer_germany_bundesliga2", "soccer_uefa_europa_league", "soccer_saudi_arabia_pro_league"),
    "2T": ("soccer_germany_bundesliga", "soccer_netherlands_eredivisie", "soccer_usa_mls", "soccer_mexico_ligamx", "soccer_uefa_europa_league", "soccer_germany_bundesliga2", "soccer_uefa_champs_league", "soccer_saudi_arabia_pro_league"),
}


def campeonato_over(l):
    """Posição do campeonato na lista da faixa (1 = o de mais gols) se a aposta é um over limite; senão, None."""
    m = l.get("minuto")
    if not isinstance(m, (int, float)) or "Over" not in l.get("selecao", ""):
        return None
    k = "1T" if l.get("mercado") == "gols_1t" and 15 <= m <= 33 else "2T" if l.get("mercado") == "totals" and 70 <= m <= 80 else None
    lista = OVER_LIMITE.get(k, ())
    return lista.index(l["sport_key"]) + 1 if l.get("sport_key") in lista else None


# Campeonatos em que mais sai o canto que falta (pedido do usuário, 29/12/2026: "faça o mesmo com os cantos limite"). backtest/cantos_classifica.py, 1.228
# jogos desta temporada: 38-42' (média 50%) e 83-87' (média 66%). Só ligas acima da média com 60+ jogos; a maior parte vem do acréscimo longo, que a
# conta já usa. Muda a ordem e o aviso, nunca o valor, e não corta alerta. A fama do TIME não se repete (correlação 0,07 e 0,02) e fica fora.
# Refeita em 31/12/2026 com 1.946 jogos (ESPN até 08/10, MoviOdds depois): 60+ jogos e 1 ponto acima da média já com o desconto do acaso. Saem Champions e França (1º tempo)
# e o Brasileirão (fim); entra a MLS no fim. A Saudita está acima nos dois tempos, mas só com 56 jogos: rever em 12/01/2027.
CANTO_LIMITE = {"1T": ("soccer_brazil_campeonato", "soccer_mexico_ligamx", "soccer_germany_bundesliga"),
                "2T": ("soccer_mexico_ligamx", "soccer_usa_mls")}


def campeonato_canto(l):
    """Posição do campeonato na lista de cantos (1 = o de mais cantos) se a aposta é um canto limite; senão, None."""
    lista = CANTO_LIMITE["1T" if l.get("mercado") == "escanteios_1t" else "2T"] if l.get("tipo") == "Canto limite" else ()
    return lista.index(l["sport_key"]) + 1 if l.get("sport_key") in lista else None


def assunto(l):
    return "canto" if "escanteio" in l.get("mercado", "") or "canto" in l.get("mercado", "") else "gol"


def nota(l):
    """Valor esperado comparável entre os dois tipos."""
    ev = l.get("ev") or 0
    if l.get("mercado") != "escanteios_time":
        return ev
    return (1 + ev + 0.94) / 2 - 1  # 0,94 = retorno da odd da casa, com uns 6% de margem


def ordenar(al):
    """Futebol da maior nota para a menor; entre os de gols, o critério do contexto vem antes (aovivo._criterio). al = [(linha, mensagens)]; as linhas extras (sem mensagem) seguem coladas na principal."""
    grupos = []
    for l, msg in al:
        n = campeonato_over(l)
        if n and "campeonato_over" not in l:
            l["campeonato_over"] = n
            if msg:
                msg.append((f"🔥 Campeonato de muitos gols nesta faixa ({n}º da lista)", False))
        c = campeonato_canto(l)
        if c and "campeonato_canto" not in l:
            l["campeonato_canto"] = c
            if msg:
                msg.append((f"🔥 Campeonato de muitos cantos nesta faixa ({c}º da lista)", False))
    for x in al:
        if x[1] or not grupos:
            grupos.append([x])
        else:
            grupos[-1].append(x)
    grupos.sort(key=lambda g: -nota(g[0][0]))
    vagas = [i for i, g in enumerate(grupos) if g[0][0].get("mercado") in ("totals", "gols_1t")]
    # entre os alertas de gols (pedido do usuário, 26/12/2026): 1º trocação, 2º favorito ou super favorito sem vencer; depois, nos over limites
    # (28/12/2026), o contexto de quem perde (aovivo._contexto_over) e os campeonatos de mais gols; por fim o valor. A fama de over dos times fica fora:
    # não se repete (backtest/times_over_limite.py, 2.250 e 1.880 jogos: +0,6% e -0,5%, ±5)
    for i, g in zip(vagas, sorted((grupos[i] for i in vagas), key=lambda g: (g[0][0].get("criterio") or 3, g[0][0].get("contexto_over") or 9, g[0][0].get("campeonato_over") or 99))):
        grupos[i] = g
    # entre os cantos limite (29/12/2026): 1º quem perde por 1 pressionando no fim (+8,0 pts ±5,3, igual nas duas metades); 2º o campeonato; por fim o valor
    vagas = [i for i, g in enumerate(grupos) if g[0][0].get("tipo") == "Canto limite"]
    for i, g in zip(vagas, sorted((grupos[i] for i in vagas), key=lambda g: (g[0][0].get("contexto_canto") or 9, g[0][0].get("campeonato_canto") or 99))):
        grupos[i] = g
    return [x for g in grupos for x in g]


def marcar(linha, apostas):
    """Anota se o jogo já tinha aposta ao vivo do outro tipo, para medir o par depois."""
    if any(p.get("evento_id") == linha.get("evento_id") and p.get("esporte") == "Futebol" and assunto(p) != assunto(linha) for p in apostas):
        linha["canto_e_gol"] = True
