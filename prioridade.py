"""Canto ou gol no mesmo jogo: qual alerta sai primeiro (pedido do usuário, 26/12/2026). Nenhum barra o outro: a ordem só decide quem
usa primeiro o dinheiro do teto por jogo e por dia.

Medido em 1.362 jogos com alguém perdendo por 1 ou 2 (backtest/canto_ou_gol.py): os dois perdem juntos em 12% das vezes (10% se fossem
independentes), então com valor nos dois vale sair com os dois. Com 4 ou mais chutes de quem perde em 10 min saem 11% (±4) mais cantos
dele do que a conta prevê, e os gols não sobem.
O valor do gol vem do preço da Pinnacle. O do canto do time vem de conta própria, sem histórico de odds: aqui (só na ordem, não no
alerta) entra a média entre a nossa chance e a da casa. Esse meio a meio é suposição, a rever com os resultados."""

FILTRO_TETO = "teto de exposição (futebol)"


def assunto(l):
    return "canto" if "escanteio" in l.get("mercado", "") or "canto" in l.get("mercado", "") else "gol"


def nota(l):
    """Valor esperado comparável entre os dois tipos."""
    ev = l.get("ev") or 0
    if l.get("mercado") != "escanteios_time":
        return ev
    nossa = (1 + ev) * (1.05 if (l.get("chutes_atras") or 0) >= 4 else 1)  # +11% de cantos = uns 5% a mais de chance
    return (nossa + 0.94) / 2 - 1  # 0,94 = retorno da odd da casa, com uns 6% de margem


def ordenar(al):
    """Futebol da maior nota para a menor. al = [(linha, mensagens)]; as linhas extras (sem mensagem) seguem coladas na principal."""
    grupos = []
    for x in al:
        if x[1] or not grupos:
            grupos.append([x])
        else:
            grupos[-1].append(x)
    return [x for g in sorted(grupos, key=lambda g: -nota(g[0][0])) for x in g]


def marcar(linha, apostas):
    """Anota se o jogo já tinha aposta ao vivo do outro tipo, para medir o par depois."""
    if any(p.get("evento_id") == linha.get("evento_id") and p.get("esporte") == "Futebol" and assunto(p) != assunto(linha) for p in apostas):
        linha["canto_e_gol"] = True
