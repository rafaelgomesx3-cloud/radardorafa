"""bet365 como FONTE de alerta (usuário, 30/12/2026: "calcular e consultar a 365 ... mais efetivo que pegar odd atrasada, mas claro sem cálculo exagerado"): a odd dela chega com
~4 s, contra 19 a 34 s na PropLine. Só no TOTAL da NBA (24 a 44 min) e no HANDICAP da EuroLeague (30 a 37). O handicap da NBA ficou fora: na noite de 29/12 a nossa conta viu
valor 42 vezes e, 1 a 3 min depois, o bilhete valia -7,4% (no total, 26 vezes e +2,9%; Betano -6,5%, Unibet +0,3%). EuroLeague, histórico de 302 jogos: 72 apostas, +11,0 un.
UMA NOITE SÓ na NBA: rever com os alertas reais.
A conta é a mesma das outras casas (metade nossa, metade o preço da casa, mínimo e teto de sempre): ela só entra como mais uma casa em com_preco.

QUANDO PERGUNTAR (a cota é a sobra da confirmação, ~100 por dia; usuário, 30/12/2026: "calibrar o uso ... ver o uso efetivo"). Medido em 29/12 com todas as casas da PropLine:
- a nossa conta em -2% ou melhor em alguma casa: a cada volta. Em 2 h, 30 consultas e 2 alertas da bet365; só com 0% ou melhor, 14 e 1;
- dos 36 aos 44 min: a cada volta se a cota do dia dá até o fim da noite (59 consultas, 3 alertas); senão, de rotina a cada 2 min;
- nenhuma casa com preço, antes dos 36 min: NÃO pergunta. Eram 2 em cada 3 consultas (85 de 129 na noite) e nenhuma achou valor. Na EuroLeague (janela curta), a cada 45 s.

A planilha e o log são públicos: ali vai a nossa odd MÍNIMA no lugar da odd dela (campo "odd_minima"); a de verdade sai só na mensagem e no repositório privado."""
import time
from datetime import timedelta

import fluxo
import movi

NOME = "bet365"
JANELA = {("basketball_nba", "totals"): (23.98, 44.02), (movi.EL, "spreads"): (29.98, 37)}
FIM = 36                             # NBA: daqui em diante há consulta de rotina
PASSO, SEM, ROTINA = 13, 45, 120     # segundos entre consultas: com valor à vista; sem preço de casa; de rotina
SERVE, RELE = 20, 45                 # a mesma resposta serve aos outros jogos da volta, e à conferência final do placar
_LIDO = {}                           # liga -> (relógio, resposta, hora)
PERTO = -.02                         # valor nas outras casas a partir do qual vale perguntar
SOBRA = 40                           # dos 36 min em diante, toda volta só enquanto sobrar mais que isto no dia
BASE, BASE_EL = (480, 120), 60       # NÃO PODE FALTAR: intervalo garantido até o último jogo do dia (NBA: dos 24 aos 36 min, dos 36 aos 44; EuroLeague)
_EV = {}                             # (jogo, mercado) -> (relógio, melhor valor na bet365)
_REAL = {}                           # (jogo, mercado, seleção) -> odd de verdade


def _freio(sk, dec):
    """Menor intervalo permitido agora para a cota do dia chegar ao último jogo. Com erro na conta, sem freio."""
    import cota_propline as q
    try:
        c = movi.cota()
        if sk == movi.EL:
            return q.freio(min(c["pode"] * movi.PARTE_EL - c.get("caca_el", 0), c["pode"] - c["caca"]), 0, q.minutos_el(), (BASE_EL, BASE_EL))[1]
        agora = movi._agora()
        vira = (agora - timedelta(hours=12)).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=1)      # o dia desta cota vira às 9h de Brasília
        return q.freio(c["pode"] - c["caca"], *q.resta_hoje((JANELA[sk, "totals"][0], FIM, JANELA[sk, "totals"][1]), vira), BASE)[dec >= FIM]
    except Exception as ex:
        print(f"bet365, freio da cota: {type(ex).__name__}", flush=True)
        return 0


def precos(cfg, sk, jogo, casa, fora, merc, dec, melhor, rele=False):
    """[(bet365, jogo)] no formato das outras casas, ou []. melhor = maior valor que a nossa conta achou nas outras (None = nenhuma tinha preço)."""
    j = JANELA.get((sk, merc))
    if not cfg.get("movi_fonte", False) or not movi._chave() or not j or not j[0] <= dec <= j[1]:
        return []
    try:
        t, (ult, d, hora) = time.monotonic(), _LIDO.get(sk, (-1e9, None, None))
        if t - ult > (RELE if rele else SERVE) or d is None:
            if rele:
                return []
            visto = _EV.get((jogo, merc))
            fim = sk != movi.EL and dec >= FIM
            if melhor is not None and melhor >= PERTO or visto and t - visto[0] < 90 and visto[1] >= PERTO or fim and movi.sobra(sk, SOBRA):
                cada = PASSO
            else:
                cada = SEM if melhor is None and (fim or sk == movi.EL) else ROTINA if fim or sk == movi.EL else 1e9
            if t - ult < cada or not movi.sobra(sk) or t - ult < _freio(sk, dec):
                return []
            import pinnodds
            pinnodds.junto(cfg, False)    # se já deu a hora da consulta de rotina à Pinnacle, ela sai junto
            d, hora = movi._ler(sk, caca=True), movi._agora()
            _LIDO[sk] = t, d, hora
            if d is None:
                return []
        p = movi.preco(d, casa, fora, merc, sk)
        if not p:
            return []
        a, b = ("over", "under") if merc == "totals" else ("home", "away")
        return [(NOME, {"casa": casa, "fora": fora, merc: {p[0]: {a: p[1], b: p[2]}}, "horas": {(merc, p[0]): hora - timedelta(seconds=p[3])}})]
    except Exception as ex:
        print(f"bet365 como fonte: {type(ex).__name__}", flush=True)       # sem detalhes: o log é público
        return []


def anotar(jogo, merc, evs):
    if evs:
        _EV[jogo, merc] = time.monotonic(), max(evs)


def guardar(linha, minimo):
    """Tira a odd da bet365 da aposta que vai para a planilha pública; a de verdade vai para o privado."""
    if linha["casa"] != NOME:
        return linha
    _REAL[linha["evento_id"], linha["mercado"], linha["selecao"]] = linha["odd"]
    fluxo.bet365(linha, 0, None, linha["ev"])
    return {**linha, "odd": round(linha["odd_justa"] * (1 + minimo), 2), "ev": round(minimo, 4), "odd_minima": True}


def real(linha):
    """A aposta com a odd de verdade, só para as contas."""
    return {**linha, "odd": _REAL.get((linha["evento_id"], linha["mercado"], linha["selecao"]), linha["odd"])} if linha.get("odd_minima") else linha
