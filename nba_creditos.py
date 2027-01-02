"""NBA ao vivo sem odds pagas (29/12/2026: o plano da balldontlie que traz odds não cabe no bolso do usuário; config "nba_creditos").

Placar e relógio: balldontlie (lista de jogos, vale em qualquer plano). A nossa conta dá a odd justa e 1 crédito grátis da The Odds API busca a odd de 9 casas.
DESDE 29/12/2026 A ODD VEM DA PROPLINE (propline.py, sem gastar crédito); a The Odds API só cobre buraco.
Só TOTAL de pontos, aos 36, 39 e 42 minutos, até sair o alerta (mais uma aos 42 se nenhuma casa tinha preço). Medido em 577 jogos com a odd da Unibet
(backtest/nba_creditos.py): 215 apostas, 65% de acerto, +46,8 un com 2,5 créditos por jogo, o mesmo que ler todo minuto; só aos 42' +29,6 com 1 crédito.
A leitura dos 42' tem crédito garantido; as dos 36' e 39' usam a sobra. Handicap não paga o crédito.
COM A PROPLINE (usuário, 29/12/2026: "quero continuar trabalhando os mercados de pontos e o handicap", "vamos nos prender ao tempo?"), todo minuto, mesmos 577 jogos:
handicap dos 6 aos 44 min 233 apostas, 64%, +45,4 un; total dos 36 aos 44, 335, 60%, +46,2 (antes dos 36: 175, +5,5); pontos de um time dos 36 aos 44, 567, 57%, +37,7.
SEM CRÉDITO OU SEM PREÇO (usuário, 29/12/2026: "se der pra usar créditos use, se não você calcula a odd justa", "não podemos perder oportunidades"): sai o alerta
com a odd mínima da nossa conta (10% de valor), em planilha própria (sem_preco.py): um aos 36 ou 39 e um aos 42. Só não sai se a casa tinha preço novo e não pagava.
Os créditos do mês são primeiro da NBA: a EuroLeague (el_vivo.py) para quando só resta a parte guardada aqui."""
import calendar
import json
import math
import statistics
import time
from datetime import datetime, timezone

import aovivo_nba
import bot
import coletor
import cota_propline
import el_vivo
import fluxo
import fonte365
import linha_pre
import nba_perfil
import nba_pre
import odd_propria
import projecao
import linhas_nba
import propline
import sem_preco
import turno

SK, NOME, TOT, QM = "basketball_nba", "NBA", 48, 12
MARCAS, DURA = (36, 39, 42), 1.5     # minuto de jogo em que lê, e até quando essa leitura ainda vale
# A tabela de 28-29/12/2026, que o usuário mandou seguir: Over do total e pontos de um time (só Over) desde os 24 min, Under desde os 36 (nba_filtro), handicap no jogo todo. Pontos de um time: só dos 36 aos 44 desde 31/12/2026 (config nba_time_over_novo)
HANDICAP, PONTOS, RETA = (6, 44.02), (24, 44.02), 35
JOGOS_DIA = 7.5                     # média da temporada: 1.230 jogos em uns 165 dias
_ODDS = {"t": -1e9, "jogos": []}
_ODDS_H = {"t": -1e9, "jogos": []}   # a do handicap: cada mercado é uma consulta
_HCP = {"t": -1e9, "dia": None, "pode": 0, "n": 0}
_APOIO_T = {}                       # jogo -> (vezes, relógio) em que a The Odds API ajudou nos pontos de um time
TIME_VEZES, TIME_ESPERA = 2, 180    # por jogo; segundos entre uma e outra
_LIDAS = {}                         # (jogo, marca) -> leituras feitas
_FIM = set()
_LOG = set()
VALE = [None]                       # segundos entre consultas à PropLine nesta volta, para a segunda chance (segunda.py)
VIVOS = []                          # jogos desta volta, para a caça ao valor (caca.py)


def _agora():
    return datetime.now(timezone.utc)


def guardar(agora=None):
    """Créditos que a EuroLeague deixa para a NBA até a cota renovar (dia 1º, UTC)."""
    d = (agora or _agora()).astimezone(timezone.utc)
    return math.ceil(JOGOS_DIA * (calendar.monthrange(d.year, d.month)[1] - d.day + 1))


def projetar(cfg, casa, fora, dec, pc, pf):
    """(pontos da casa, do visitante) no fim do jogo, ou None sem o perfil dos times."""
    quartos = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
    perfil = lambda n, adv, lado: sum(f * nba_perfil.esperado_time(n, adv, lado, f"q{i + 1}") for i, f in quartos if f > 0)
    try:
        return projecao.nova(cfg, pc, pf, TOT - dec, TOT, perfil(casa, fora, "casa"), perfil(fora, casa, "fora"))
    except TypeError:                # time sem jogos na temporada
        return None


def _pre(e):
    """Vantagem esperada do mandante antes do jogo: o handicap da Pinnacle guardado (fontes.pre_nba) ou a força dos times. None sem os dois."""
    v = linha_pre.pinnacle(e["id"])
    return v if v is not None else linha_pre.forca(e["homeName"], e["awayName"], "nba")


def _centro(cfg, e, merc, dec, pc, pf, pts=None):
    """O que a nossa conta espera no fim: soma dos pontos, ou vantagem do mandante. None se não der."""
    pts = pts or projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
    if not pts or merc == "totals":
        return sum(pts) if pts else None
    r = projecao.resultado(cfg, pc, pf, TOT - dec, TOT, _pre(e), pts)
    return r[0] - r[1] if r else None


def com_preco(cfg, e, dec, pc, pf, pts, *a, **k):
    """_com_preco com o placar mais novo: o nosso ou o da bet365, quando ela está à frente."""
    import fonte365

    def conta(d, c, f, velho):
        p = pts if (d, c, f) == (dec, pc, pf) else projetar(cfg, e["homeName"], e["awayName"], d, c, f) if d <= PONTOS[1] else None
        return _com_preco(cfg, e, d, c, f, p, *a, velho=velho, **k) if p else (None, 0)

    return fonte365.com_placar(cfg, SK, e["id"], e["homeName"], e["awayName"], (dec, pc, pf), QM, conta)


def _com_preco(cfg, e, dec, pc, pf, pts, reserva=el_vivo.RESERVA, credito=True, merc="totals", vale=None, livre=True, so=None, velho=None, so_casa=None):
    """so = só esta seleção (a conferência final); so_casa = só o preço desta casa. ((aposta, mensagem) ou None, quantos preços novos de casa vieram)."""
    casa, fora, centro, ops, vistas = e["homeName"], e["awayName"], _centro(cfg, e, merc, dec, pc, pf, pts), [], 0
    if centro is None:
        return None, 0
    tot, centro_velho = merc == "totals", _centro(cfg, e, merc, *velho) if velho else None
    # Total: 5% (ok do usuário, 30/12/2026). 742 jogos, Unibet (backtest/preco_regra_no_ar.py): 4% 353 apostas +53,3 un (+3,5 entrando 30 s depois); 5% 320, +59,4 (+13,5). O handicap piora: segue em 4%.
    # LONGO PRAZO (usuário, 30/12/2026; backtest/preco_longo_prazo.py): antes dos 36 min, 8%. Valor pequeno e cedo gastava a única aposta do jogo num preço que não se segurava:
    # entrando 30 s depois, 173 apostas +11,5 un -> 146, +29,2; na hora, 363 +57,2 -> 340 +65,4. Melhor nas 4 fases da temporada; de 7% a 12% também melhora com atraso.
    minimo = (max(cfg.get("nba_total_ev", .05), cfg.get("nba_total_ev_cedo", 0)) if dec < 35.98 else cfg.get("nba_total_ev", .05)) if tot else cfg.get("nba_ev_rolando", .04)
    chance = lambda c, l, d: odd_propria.chance_basquete("total" if tot else "hcp", c, l, 4 * d / TOT)
    lados, pre = (("over", "Over"), ("under", "Under")) if tot else (("home", casa), ("away", fora)), None if tot else _pre(e)
    def todas():
        if livre or credito:         # nenhum dos dois = só a bet365 (so_bet365)
            yield from el_vivo.precos(casa, fora, credito, _ODDS if tot else _ODDS_H, SK, merc, NOME, reserva, vale, livre)
        yield from fonte365.precos(cfg, SK, e["id"], casa, fora, merc, dec, max((x[0] for x in ops), default=-1) if vistas else None, so is not None, not livre and not credito)   # por último: depende das outras

    for nome, g in todas():
        if so_casa and nome != so_casa:
            continue
        for l, o in g[merc].items():
            n, hora, (x, y) = chance(centro, l, dec), propline.atrasada(g, merc, l), (o[k] for k, _ in lados)
            a = b = p = odd_propria.mista(n, x, y)
            if centro_velho is not None and nome != fonte365.NOME:
                w = odd_propria.mista(chance(centro_velho, l, velho[0]), x, y)
                a, b = min(p, w), max(p, w)
            havia = True, True
            vistas += not hora and nome != fonte365.NOME      # ela não tira a mensagem de "sem a odd da casa"
            conf = hora or propline.a_conferir(g, merc, l)
            antes = propline.placar_em(e["id"], conf) if conf else None
            c = _centro(cfg, e, merc, *antes) if antes else None
            if c is not None:        # o valor tem de existir também com o placar da hora da odd
                z = odd_propria.mista(chance(c, l, antes[0]), x, y)
                teto = cfg.get("ev_maximo", .15)
                if hora:             # atrasada: a pior das duas contas; nova: basta que houvesse algum valor
                    a, b = min(a, z), max(b, z)
                else:
                    havia = propline.havia_valor(z, x, teto), propline.havia_valor(1 - z, y, teto)
            minimo_ = cfg.get("nba_ev_rolando", .04)     # no total, de 4 a 5% fica só anotado, para medir o corte
            for k, (odd_, agora_, rot_) in enumerate(((x, p, f"{lados[0][1]} {l:g}"), (y, 1 - p, f"{lados[1][1]} {l if tot else -l:g}"))):
                if agora_ * odd_ - 1 >= minimo_:
                    antes_ = None if c is None else (z if k == 0 else 1 - z) * odd_ - 1
                    fluxo.conta(e["id"], dec, (pc, pf), merc, rot_, nome, odd_, g.get("horas", {}).get((merc, l)), agora_ * odd_ - 1, antes_,
                                "atrasada sem placar" if hora and c is None else "sem valor na hora" if (not havia[k] or hora and antes_ < minimo_) else
                                "abaixo do mínimo do total" if agora_ * odd_ - 1 < minimo else "seguiu")
            if hora and c is None:   # atrasada e sem o placar daquela hora
                continue
            for (lado, rot), odd, q, nossa, hcp, tinha in ((lados[0], x, a, n, l, havia[0]), (lados[1], y, 1 - b, 1 - n, l if tot else -l, havia[1])):
                if tinha and not aovivo_nba.fora_do_filtro(cfg, "nba", dec, merc, rot if tot else lado, hcp, pc - pf, pre):
                    ops.append((q * odd - 1, f"{rot} {l:g}" if tot else f"{rot} {hcp:+g}", odd, q, nome, nossa, hora, (centro - l) * (1 if lado == "over" else -1) if tot else None, aovivo_nba.destaque(cfg, "nba", dec, merc, rot if tot else lado, hcp)))
    fonte365.anotar(e["id"], merc, [x[0] for x in ops if x[4] == fonte365.NOME])
    ok = [x for x in ops if minimo <= x[0] <= cfg.get("ev_maximo", .15) and x[5] >= .5 and cfg.get("aovivo_odd_minima", 1.5) <= x[2] <= cfg.get("odd_maxima", 3.5) and so in (None, x[1])]
    if (e["id"], merc, int(dec)) not in _LOG:
        _LOG.add((e["id"], merc, int(dec)))
        print(f"NBA: {casa} {pc}x{pf} {fora}, {dec:.1f} min | {'total' if tot else 'handicap'}: {vistas} preço(s) de casa, melhor valor {max((x[0] for x in ops), default=0):+.1%} | créditos: {el_vivo._ODDS['resta']}", flush=True)
    if not ok:
        return None, vistas
    ev, sel, odd, p, nome, _, hora, folga, estrela = max(ok, key=lambda x: (not x[6], x[0]))   # a odd de agora vem na frente da atrasada
    un = .5 if ev < .06 else 1.0 if ev < .10 else 1.5
    stake, quando, tipo = un * cfg.get("unidade", 100), _quando(dec), "Total" if tot else "Handicap"
    conta = f"projeção {sum(pts):.0f} pontos ({casa} {pts[0]:.0f} x {pts[1]:.0f} {fora})" if tot else f"projeção: {casa if centro >= 0 else fora} por {abs(centro):.0f}"
    linha = {"esporte": "Basquete", "detectada": _agora().isoformat(), "inicio": e["start"], "liga": NOME, "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{casa} x {fora}",
             "casa_time": casa, "fora_time": fora, "tipo": tipo, "mercado": merc, "selecao": sel, "casa": nome, "odd": round(odd, 3), "odd_justa": round(1 / p, 3), "ev": round(ev, 4),
             "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": quando, "placar_alerta": f"{pc} x {pf}", "idade_justa": round((_agora() - hora).total_seconds()) if hora else None,
             "momento": conta, "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, "quartos": round(dec / QM, 2), "projecao": round(sum(pts), 1),
             **({"folga": round(folga, 1)} if tot else {}), "conta_propria": True, "nba_credito": True}
    return (fonte365.guardar(linha, minimo), [("", False), (f"🔴 🏀 {'Total de pontos' if tot else 'Handicap'} · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · {quando}", False),
                    (f"➡️ {sel} @ {odd:.2f} ({nome}) · mín {1 / p * (1 + minimo):.2f}", True), (bot.pule(1 / p * (1 + minimo)), False), (f"EV {ev * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                    *([(propline.aviso(hora), False)] if hora else []), (f"📌 {conta}. Preço justo pela nossa conta", False), *([(estrela, False)] if estrela else [])]), vistas


def confirmar(cfg, al, e, dec, pc, pf, merc, credito, livre, avisados, so_casa=None):
    """Última conferência: relê o placar e refaz a conta com as mesmas odds. Só segue a aposta que ainda tem valor, já com o placar novo na mensagem.
    Sem resposta do placar, segue como estava: a conta já foi feita com a última leitura."""
    import fontes
    import ponte
    try:
        x = next((x for x in ponte.lista_nba(fontes.reler_nba())["events"] if x["event"]["id"] == e["id"]), None)
    except Exception as ex:
        print(f"NBA, conferência final: {type(ex).__name__}, segue com o placar da volta", flush=True)
        return al
    if not x:
        return al
    c, s = x["liveData"]["matchClock"], x["liveData"]["score"]
    novo = c["minute"] + c["second"] / 60, int(s["home"]), int(s["away"])
    if novo == (dec, pc, pf):
        return al
    propline.anotar(e["id"], *novo, fontes.nba_lida_ha())
    pts = projetar(cfg, e["homeName"], e["awayName"], *novo) if novo[0] <= PONTOS[1] else None
    r = com_preco(cfg, e, *novo, pts, credito=credito, merc=merc, vale=600, livre=livre, so=al[0]["selecao"], so_casa=so_casa)[0] if pts else None
    if not r:
        print(f"NBA, conferência final: {al[0]['jogo']} {al[0]['selecao']} @ {al[0]['odd']} segurada, o placar foi de {pc}x{pf} para {novo[1]}x{novo[2]}", flush=True)
        try:
            aovivo_nba.quase(avisados, f"placar|{e['id']}|{merc}|{al[0]['selecao']}|{pc}x{pf}", al[0], "releitura: placar mudou e o valor sumiu")
        except Exception as ex:
            print(f"quase entrada: {type(ex).__name__}", flush=True)
    return r


def segurar(cfg, al, e, pc, pf, merc, avisados):
    """True = o valor existe, mas o jogo está correndo: espera o relógio parar (config "nba_relogio_parado", em segundos; 0 desliga). Não gasta a vez do jogo: cada volta refaz a conta.
    Usuário, 30/12/2026: "vamos calibrar, deixar perto dos 100%", "temos que passar confiança pros usuários". Com o jogo correndo, a odd some antes de a pessoa abrir a casa.
    Temporada 2025/26 (backtest/pega_parado.py), odd ainda lá 32 s depois, antes -> com 32 s de relógio parado: handicap Unibet 27% -> 40%, Pinnacle 30% -> 41%; total 34% -> 54% e
    45% -> 58%. Lucro de quem entra pela mensagem: handicap +1,5 -> +9,0 un e +20,8 -> +43,4; total +8,0 -> +0,5 (±20) e +8,9 -> +49,8. Sai 1 em cada 4 alertas.
    Noites reais de 29 e 30/12 (existia_parado.py): 30 s depois ainda pagava em 9 de 10 com o relógio parado e em 14 de 31 andando. Na EuroLeague não melhorou o lucro: fica de fora."""
    pede = cfg.get("nba_relogio_parado", 0)
    ha = propline.parado_ha(e["id"])
    if merc == "totals" and pede and fonte365.ainda_paga(al[0], cfg.get("nba_total365_correndo", 0)):
        return False                 # bet365 direta: preço, placar e relógio de agora (usuário, 31/12/2026: "tira só do total da NBA")
    if not pede or ha >= pede and al[0]["placar_alerta"] == f"{pc} x {pf}":      # placar da bet365 à frente do nosso = o jogo andou
        return False
    print(f"NBA: {al[0]['jogo']} {al[0]['selecao']} espera o relógio parar ({ha:.0f} s)", flush=True)
    try:
        aovivo_nba.quase(avisados, f"relogio|{e['id']}|{merc}|{al[0]['selecao'].rsplit(' ', 1)[0]}", al[0], "esperando o relógio parar")
    except Exception as ex:
        print(f"quase entrada: {type(ex).__name__}", flush=True)
    return True


def _correndo(cfg, al, jogo):
    """Saiu com o jogo andando (só o total da bet365 pode): avisa quem recebe e marca, para medir separado."""
    if propline.parado_ha(jogo) < cfg.get("nba_relogio_parado", 0):
        al[0]["correndo"] = True
        al[1].append(("⏱️ Jogo correndo: a odd pode sumir em segundos", False))
    return al


def _quando(dec):
    q = min(int(dec // QM) + 1, 4)
    falta = q * QM - dec
    return f"Q{q} {int(falta)}:{int(falta % 1 * 60):02d}"


POUCAS_CASAS, TORTA = 3, .12          # menos casas que isto: só com a Pinnacle confirmando; lado com chance mais longe de 50% que isto = não é a linha principal


def pontos_pelas_casas(ofertas, dec):
    """([pontos do mandante, do visitante] que as casas esperam, quantas casas): o do meio entre as casas, pelo total e handicap com as odds. 01/01/2027, Pistons Over 116.5: valia só a 1ª casa da
    lista e só a linha, sem as odds. Nas gravações de 30/12 a 01/01, dos 36 aos 44 min, contra a Pinnacle: por uma casa o erro chegou a 8,8 pontos; pelo meio de 3 ou mais, 60 leituras, típico 0,6 e pior 2,0."""
    q, cs = 4 * dec / TOT, []
    for g in ofertas:
        novas = {m: {l: o for l, o in g[m].items() if not propline.atrasada(g, m, l)} for m in ("totals", "spreads")}
        t, h = linhas_nba._principal(novas["totals"], "over", "under"), linhas_nba._principal(novas["spreads"], "home", "away")
        if t and h and all(min(a, b) > 1 and abs((1 / a) / (1 / a + 1 / b) - .5) <= TORTA for _, a, b in (t, h)):
            t, h = odd_propria.centro("total", *t, q), odd_propria.centro("hcp", *h, q)
            cs.append(((t + h) / 2, (t - h) / 2))
    return [statistics.median(x) for x in zip(*cs)], len(cs)


def apoio_time(cfg, e, dec, pts, ref):
    """{casa: jogo} da The Odds API para os pontos de um time quando a PropLine não traz casas que bastem (usuário, 02/01/2027: "coloque o the odds api no suporte dos mercados do basket"; no total
    e no handicap ela já entrava). 2 créditos (total e handicap), tirados da parte diária da NBA (movi.pode_apoio), só se ainda pode sair alerta: dentro da janela, sem alerta no jogo e, havendo
    referência, com a nossa projeção acima dela. No máximo TIME_VEZES por jogo."""
    import movi
    n, t = _APOIO_T.get(e["id"], (0, -1e9))
    if (not cfg.get("nba_time_creditos", False) or not aovivo_nba.dentro(cfg, "nba_time_over", "nba", dec) or sem_preco.ja(f"k{e['id']}", "pontos_time") or n >= TIME_VEZES
            or time.monotonic() - t < TIME_ESPERA or ref and not any(p > r for p, r in zip(pts, ref)) or not nba_pre._chave()):
        return {}
    out = {}
    for merc in ("totals", "spreads"):
        copia = movi._COPIA.setdefault((SK, merc), {"t": -1e9, "jogos": []})         # a mesma cópia de 20 s da segunda opinião
        if time.monotonic() - copia["t"] >= el_vivo.VALE_ODDS:
            if not movi.pode_apoio(SK):
                return {}
            c = movi.cota()
            c["apoio"] = c.get("apoio", 0) + 1
            movi.ARQ.write_text(json.dumps(c), encoding="utf-8")
            _APOIO_T[e["id"]] = n + 1, time.monotonic()
        for nome, g in el_vivo.achar(el_vivo._casas(copia, SK, merc, NOME, el_vivo.RESERVA), e["homeName"], e["awayName"], merc):
            out.setdefault(nome.split(" (")[0], {"horas": {}})[merc] = g[merc]        # Unibet e Unibet (Suécia): um voto só
        if not out:
            return {}                 # nenhuma casa com o total: não gasta o crédito do handicap
    return {k: g for k, g in out.items() if len(g) == 3}


def pontos_de_um_time(cfg, e, dec, pc, pf, pts, vale):
    """A PropLine não diz de qual time é o total: a linha sai do total e do handicap da casa, e o alerta traz a odd mínima. Um por jogo (aovivo_nba._time_sem_preco)."""
    # espera o relógio parar, como o total e o handicap (usuário, 30/12/2026, Bulls Over 103.5 com o jogo correndo). Temporada, a linha ainda pagava a mínima 32 s depois:
    # Unibet 26% -> 49%, Pinnacle 30% -> 44% (backtest/time_parado.py). Não gasta a vez do jogo: cada volta refaz a conta.
    if propline.parado_ha(e["id"]) < cfg.get("nba_relogio_parado", 0):
        return False
    import pinnodds
    casa, fora = e["homeName"], e["awayName"]
    sair = lambda casas, bastam: aovivo_nba._time_sem_preco(cfg, e, NOME, SK, None, dec, pc, pf, pts, TOT, _quando(dec), sem_preco.enviar, casas,
                                                             lambda: pinnodds.time_agora(cfg, e["id"], casa, fora, dec, bastam))
    todas = el_vivo.precos(casa, fora, False, _ODDS, SK, "totals", NOME, None, vale) if vale and propline.ativa() else []
    delas, n = pontos_pelas_casas([g for _, g in todas], dec)
    if n < POUCAS_CASAS:
        try:
            mais = apoio_time(cfg, e, dec, pts, delas or cfg.get("pinn_time", False) and pinnodds.time_antes(casa, fora, dec))
        except Exception as ex:      # o apoio nunca derruba a volta: os outros alertas seguem. Sem a mensagem: ela pode trazer o endereço com a chave
            print(f"NBA, pontos de um time, The Odds API: {type(ex).__name__}", flush=True)
            mais = {}
        if mais:
            delas, n = pontos_pelas_casas([*mais.values(), *(g for nome, g in todas if nome.split(" (")[0] not in mais)], dec)
            print(f"NBA, pontos de um time: {casa} x {fora}, {n} casa(s) com a The Odds API | créditos: {el_vivo._ODDS['resta']}", flush=True)
    if n:
        return sair(delas, n >= POUCAS_CASAS)
    dela = pinnodds.time_antes(casa, fora, dec) if cfg.get("pinn_time", False) else None      # sem a PropLine, a própria Pinnacle acha o candidato
    return sair(dela, False) if dela else False


def sem_odd(cfg, e, dec, pc, pf, pts, vez="fim", hcp=True):
    """Sem crédito ou sem preço: a odd mínima dos dois lados pela nossa conta. Um por jogo e vez. Devolve True se saiu."""
    casa, fora, soma = e["homeName"], e["awayName"], sum(pts)
    chance = lambda l: odd_propria.chance_basquete("total", soma, l, 4 * dec / TOT)
    baixo = lambda m: math.ceil(max(1.5, m) * 100 - 1e-9) / 100
    base = {"inicio": e["start"], "esporte": "Basquete", "liga": NOME, "sport_key": SK, "evento_id": f"k{e['id']}-{vez}", "jogo": f"{casa} x {fora}", "casa_time": casa, "fora_time": fora,
            "tipo": "Total", "mercado": "totals", "minuto": round(dec, 1), "placar_alerta": f"{pc} x {pf}", "projecao": round(soma, 1)}
    regs, txt = [], []
    for lado, ls in (("Over", el_vivo.linhas(chance, 1)), ("Under", el_vivo.linhas(lambda l: 1 - chance(l), -1))):
        if ls:
            txt.append((f"➡️ {lado}: " + " | ".join(f"{l:g} com {baixo(m):.2f}+" for l, m, _ in ls), True))
            l, m, p = min(ls, key=lambda x: abs(x[1] - 1.87))
            regs.append({**base, "selecao": f"{lado} {l:g}", "prob": round(p, 3), "odd_minima": baixo(m)})
    d, pre = _centro(cfg, e, "spreads", dec, pc, pf, pts) if hcp else None, _pre(e)
    if d is not None:                # handicap: só os lados que deram lucro no histórico
        baseh = {**base, "tipo": "Handicap", "mercado": "spreads"}
        for nome, lado, centro in ((casa, "home", d), (fora, "away", -d)):
            ls = [x for x in el_vivo.linhas(lambda l, c=centro: odd_propria.chance_basquete("hcp", c, l, 4 * dec / TOT), -1) if not aovivo_nba.fora_do_filtro(cfg, "nba", dec, "spreads", lado, x[0], pc - pf, pre)]
            if ls:
                txt.append((f"➡️ {nome}: " + " | ".join(f"{l:+g} com {baixo(m):.2f}+" for l, m, _ in ls), True))
                l, m, p = min(ls, key=lambda x: abs(x[1] - 1.87))
                regs.append({**baseh, "selecao": f"{nome} {l:+g}", "prob": round(p, 3), "odd_minima": baixo(m)})
    if not regs:
        return False
    return sem_preco.enviar(cfg, regs, [("", False), (f"🔴 🏀 Pontos e handicap · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · Q4 {int(TOT - dec)}:{int((TOT - dec) % 1 * 60):02d}", False),
                                        ("Sem a odd da casa agora: entre só se a sua pagar a mínima", False), *txt, (f"📌 projeção {soma:.0f} pontos, pela nossa conta. No máximo 1 aposta por mercado. Vale com este placar", False)],
                            manda=cfg.get("sem_odd_varias", False))      # traz os dois lados e várias odds: só anota (usuário, 31/12/2026: "não precisa várias odds")


def so_bet365(cfg, e, dec, pc, pf, avisados):
    """PropLine sem cota ou fora do ar: o total pela bet365 a cada volta, não só nas MARCAS (usuário, 31/12/2026: "gasta toda cota na NBA", "e o moviodds?"). A ligação direta não gasta
    cota; sem ela, as consultas da MoviOdds, no ritmo de fonte365. Nunca usa crédito da The Odds API. Mesma conta e mesmos limites. O handicap fica fora: a bet365 não serve de fonte nele."""
    pts = projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
    al = com_preco(cfg, e, dec, pc, pf, pts, credito=False, livre=False, so_casa=fonte365.NOME)[0] if pts else None
    if not al or segurar(cfg, al, e, pc, pf, "totals", avisados):
        return None
    al = confirmar(cfg, al, e, dec, pc, pf, "totals", False, False, avisados, fonte365.NOME)
    return al if al and not segurar(cfg, al, e, pc, pf, "totals", avisados) else None


def hcp_creditos(cfg, e, dec, pc, pf, avisados):
    """PropLine sem cota ou fora do ar: o handicap com os créditos da The Odds API (usuário, 31/12/2026: "usa a the odds api"). Antes ficava parado até as 21h.
    Só pergunta com o relógio parado há 30 s: antes disso o alerta de handicap não pode sair (segurar). 1 crédito traz todos os jogos; uma consulta por minuto, no máximo.
    Os créditos do total (guardar) não entram; o resto é dividido pelos dias até renovar, e no último dia do mês vai tudo."""
    pede = cfg.get("nba_relogio_parado", 0)
    if not cfg.get("nba_hcp_creditos", False) or propline.parado_ha(e["id"]) < pede:
        return None
    t, d, reserva, resta = time.monotonic(), _agora().date(), el_vivo.RESERVA + guardar(), el_vivo._ODDS["resta"]
    if t - _ODDS_H["t"] >= el_vivo.VALE_ODDS:        # a cópia de 20 s serve aos outros jogos sem gastar
        if resta is not None and _HCP["dia"] != d:
            _HCP.update(dia=d, n=0, pode=max(0, resta - reserva) // (calendar.monthrange(d.year, d.month)[1] - d.day + 1))
        if t - _HCP["t"] < 60 or resta is not None and _HCP["n"] >= _HCP["pode"]:
            return None
        _HCP.update(t=t, n=_HCP["n"] + (resta is not None))
    pts = projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
    al = com_preco(cfg, e, dec, pc, pf, pts, reserva, livre=False, merc="spreads")[0] if pts else None
    if not al or segurar(cfg, al, e, pc, pf, "spreads", avisados):
        return None
    al = confirmar(cfg, al, e, dec, pc, pf, "spreads", True, False, avisados)
    return al if al and not segurar(cfg, al, e, pc, pf, "spreads", avisados) else None


def checar(cfg, avisados, por_jogo=None):
    """Uma volta do monitor: [(aposta, mensagem)]. Com a PropLine, lê a cada volta: handicap o jogo todo, total dos 24 aos 44 min (o Under só desde os 36), pontos de um time dos 36 aos 44.
    Sem ela, só o total, nas MARCAS, com os créditos grátis."""
    import fontes
    import ponte
    out, vivos = [], []
    cota_propline.renovar()
    try:
        fontes.pre_nba()             # o handicap da Pinnacle de antes do jogo, base da nossa conta
    except Exception as ex:
        print(f"NBA, linha de antes do jogo: {type(ex).__name__}", flush=True)
    for x in ponte.lista_nba(fontes._nba())["events"]:
        e, c, s = x["event"], x["liveData"]["matchClock"], x["liveData"]["score"]
        dec, pc, pf = c["minute"] + c["second"] / 60, int(s["home"]), int(s["away"])
        if str(c.get("periodId")) not in ("QUARTER1", "QUARTER2", "QUARTER3", "QUARTER4") or dec <= 0:
            continue
        coletor.RITMO["jogos"] += 1
        fluxo.nomes(e["id"], e["homeName"], e["awayName"], "nba")
        propline.anotar(e["id"], dec, pc, pf, fontes.nba_lida_ha())
        turno.basquete(e["id"], dec, c.get("running"), TOT)
        vivos.append((e, dec, pc, pf))
    VIVOS[:] = vivos
    passo = cota_propline.nba(fontes._nba(), {v[0]["id"]: v[1] for v in vivos}, (HANDICAP[0], RETA, PONTOS[1])) if vivos else None   # divide as 1.000 do dia (cota_propline.py)
    vale = passo and passo[1 if any(RETA <= v[1] <= PONTOS[1] for v in vivos) else 0]
    VALE[0] = vale
    for e, dec, pc, pf in vivos:
        chave, i, livre = f"nba|{e['id']}|credito", e["id"], bool(passo) and propline.ativa()   # sem a PropLine, valem as MARCAS com os créditos da The Odds API
        if (por_jogo or {}).get(i, 0) >= int(cfg.get("basquete_max_jogo", 2)) or i in _FIM or not HANDICAP[0] - .02 <= dec <= HANDICAP[1]:
            continue
        reta, m = PONTOS[0] - .02 <= dec <= PONTOS[1], next((m for m in MARCAS if m - .02 <= dec <= m + DURA), None)
        if not livre and f"nba|{i}|hcp" not in avisados:
            al = hcp_creditos(cfg, e, dec, pc, pf, avisados)
            if al:
                avisados.append(f"nba|{i}|hcp")
                out.append(al)
        if not livre and (m is None or _LIDAS.get((i, m), 0) >= (2 if m == MARCAS[-1] else 1)):      # fora da marca, ou marca já lida
            pts = projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf) if reta else None
            if pts:
                pontos_de_um_time(cfg, e, dec, pc, pf, pts, None)
            al = so_bet365(cfg, e, dec, pc, pf, avisados) if reta and chave not in avisados else None
            if al:
                avisados.append(chave)
                out.append(_correndo(cfg, al, i))
            continue
        pts = projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
        if not pts:                  # sem conta não se gasta consulta nem crédito
            _FIM.add(i)
            print(f"NBA: {e['homeName']} x {e['awayName']} sem perfil dos times, sem alerta", flush=True)
            continue
        if livre:
            hcp = f"nba|{i}|hcp"
            al = com_preco(cfg, e, dec, pc, pf, pts, credito=False, merc="spreads", vale=vale)[0] if hcp not in avisados else None
            al = al if al and not segurar(cfg, al, e, pc, pf, "spreads", avisados) else None
            al = al and confirmar(cfg, al, e, dec, pc, pf, "spreads", False, True, avisados)
            if al and not segurar(cfg, al, e, pc, pf, "spreads", avisados):       # a releitura pode mostrar que o jogo voltou
                avisados.append(hcp)
                out.append(al)
            if reta:
                pontos_de_um_time(cfg, e, dec, pc, pf, pts, vale)
        ultima = m == MARCAS[-1]
        limite = 2 if livre or ultima else 1      # com a PropLine, a segunda olhada dos 42' sem preço já pode usar crédito
        if chave in avisados or not reta or not livre and _LIDAS.get((i, m), 0) >= limite:
            continue
        vez = _LIDAS[i, m] = _LIDAS.get((i, m), 0) + 1
        credito = not livre or ultima and vez == limite
        al, vistas = com_preco(cfg, e, dec, pc, pf, pts, el_vivo.RESERVA + (0 if ultima else guardar()), credito, vale=vale, livre=livre)
        if al:
            espera, so365 = livre and segurar(cfg, al, e, pc, pf, "totals", avisados), None
            if espera and al[0]["casa"] != fonte365.NOME and cfg.get("nba_total365_correndo", 0):      # a melhor é de outra casa e tem de esperar: a da bet365 pode sair já
                outra = com_preco(cfg, e, dec, pc, pf, pts, credito=False, vale=vale, so_casa=fonte365.NOME)[0]
                if outra and not segurar(cfg, outra, e, pc, pf, "totals", avisados):
                    al, espera = outra, False
            if not espera and al[0]["casa"] == fonte365.NOME:
                so365 = fonte365.NOME        # a conferência final não troca de casa
            al = None if espera else confirmar(cfg, al, e, dec, pc, pf, "totals", credito, livre, avisados, so365)
            if al and livre and segurar(cfg, al, e, pc, pf, "totals", avisados):
                al = None
            if not al and livre:     # o placar mudou agora: a próxima volta refaz tudo, sem perder a vez
                _LIDAS[i, m] = vez - 1
                continue
        if vistas:
            _LIDAS[i, m] = 9         # esta marca já teve preço
        if al or ultima and vistas and not livre:
            avisados.append(chave)   # vale também para o próximo turno do monitor
        if al and livre:
            _correndo(cfg, al, i)
        conta = f"nba|{i}|conta|{'fim' if ultima else 'antes'}"
        if al:
            out.append(al)
        elif m and vez == limite and not vistas and conta not in avisados:   # odd atrasada ou sem odd não segura o alerta: vale a nossa odd justa (usuário, 29/12/2026)
            avisados.append(conta)   # até 2 por jogo: um aos 36 ou 39 e um aos 42, com o placar novo
            sem_odd(cfg, e, dec, pc, pf, pts, "fim" if ultima else "antes", f"nba|{i}|hcp" not in avisados)
    return out
