"""NBA ao vivo sem odds pagas (29/12/2026: o plano da balldontlie que traz odds não cabe no bolso do usuário; config "nba_creditos").

Placar e relógio: balldontlie (lista de jogos, vale em qualquer plano). A nossa conta dá a odd justa e 1 crédito grátis da The Odds API busca a odd de 9 casas.
Só TOTAL de pontos, aos 36, 39 e 42 minutos, até sair o alerta (mais uma aos 42 se nenhuma casa tinha preço). Medido em 577 jogos com a odd da Unibet
(backtest/nba_creditos.py): 215 apostas, 65% de acerto, +46,8 un com 2,5 créditos por jogo, o mesmo que ler todo minuto; só aos 42' +29,6 com 1 crédito.
A leitura dos 42' tem crédito garantido; as dos 36' e 39' usam a sobra. Handicap não paga o crédito. Pontos de um time: a fonte não traz.
SEM CRÉDITO OU SEM PREÇO (usuário, 29/12/2026: "se der pra usar créditos use, se não você calcula a odd justa", "não podemos perder oportunidades"): aos 42' sai um
alerta com a odd mínima da nossa conta (10% de valor), em planilha própria (sem_preco.py). Jogo em que a casa tinha preço e não pagava não recebe esse alerta.
Os créditos do mês são primeiro da NBA: a EuroLeague (el_vivo.py) para quando só resta a parte guardada aqui."""
import calendar
import math
from datetime import datetime, timezone

import analista
import bot
import coletor
import el_vivo
import nba_perfil
import odd_propria
import projecao
import sem_preco
import turno

SK, NOME, TOT, QM = "basketball_nba", "NBA", 48, 12
MARCAS, DURA = (36, 39, 42), 1.5     # minuto de jogo em que lê, e até quando essa leitura ainda vale
JOGOS_DIA = 7.5                     # média da temporada: 1.230 jogos em uns 165 dias
_ODDS = {"t": -1e9, "jogos": []}
_LIDAS = {}                         # (jogo, marca) -> leituras feitas
_FIM = set()
_COM_PRECO = set()                  # jogos em que alguma casa já mostrou preço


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


def com_preco(cfg, e, dec, pc, pf, pts, reserva=el_vivo.RESERVA):
    """((aposta, mensagem) ou None, quantos preços de casa vieram)."""
    casa, fora, soma, ops, vistas = e["homeName"], e["awayName"], sum(pts), [], 0
    for nome, js in el_vivo._casas(_ODDS, SK, "totals", NOME, reserva):
        g = next((g for g in js.values() if analista.casar(casa, [g["casa"]], .6) and analista.casar(fora, [g["fora"]], .6)), None)
        for l, o in (g or {}).get("totals", {}).items():
            vistas += 1
            n = odd_propria.chance_basquete("total", soma, l, 4 * dec / TOT)
            p = odd_propria.mista(n, o["over"], o["under"])
            ops += [(p * o["over"] - 1, "Over", l, o["over"], p, nome, n), ((1 - p) * o["under"] - 1, "Under", l, o["under"], 1 - p, nome, 1 - n)]
    minimo = cfg.get("nba_ev_rolando", .04)
    ok = [x for x in ops if minimo <= x[0] <= cfg.get("ev_maximo", .15) and x[6] >= .5 and cfg.get("aovivo_odd_minima", 1.5) <= x[3] <= cfg.get("odd_maxima", 3.5)]
    print(f"NBA: {casa} {pc}x{pf} {fora}, {dec:.1f} min | {vistas} preço(s) de casa, melhor valor {max((x[0] for x in ops), default=0):+.1%} | créditos: {el_vivo._ODDS['resta']}", flush=True)
    if not ok:
        return None, vistas
    ev, lado, l, odd, p, nome, _ = max(ok)
    un = .5 if ev < .06 else 1.0 if ev < .10 else 1.5
    stake, falta = un * cfg.get("unidade", 100), TOT - dec
    quando = f"Q4 {int(falta)}:{int(falta % 1 * 60):02d}"
    conta = f"projeção {soma:.0f} pontos ({casa} {pts[0]:.0f} x {pts[1]:.0f} {fora})"
    linha = {"esporte": "Basquete", "detectada": _agora().isoformat(), "inicio": e["start"], "liga": NOME, "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{casa} x {fora}",
             "casa_time": casa, "fora_time": fora, "tipo": "Total", "mercado": "totals", "selecao": f"{lado} {l:g}", "casa": nome, "odd": round(odd, 3), "odd_justa": round(1 / p, 3), "ev": round(ev, 4),
             "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": quando, "placar_alerta": f"{pc} x {pf}", "idade_justa": None, "momento": conta, "placar": "",
             "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, "quartos": round(dec / QM, 2), "projecao": round(soma, 1), "folga": round((soma - l) * (1 if lado == "Over" else -1), 1),
             "conta_propria": True, "nba_credito": True}
    return (linha, [("", False), (f"🔴 🏀 Total de pontos · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · {quando}", False),
                    (f"➡️ {lado} {l:g} @ {odd:.2f} ({nome}) · mín {1 / p * (1 + minimo):.2f}", True), (f"EV {ev * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                    (f"📌 {conta}. Preço justo pela nossa conta. Vale com este placar", False)]), vistas


def sem_odd(cfg, e, dec, pc, pf, pts):
    """Sem crédito ou sem preço: a odd mínima dos dois lados pela nossa conta. Um por jogo. Devolve True se saiu."""
    casa, fora, soma = e["homeName"], e["awayName"], sum(pts)
    chance = lambda l: odd_propria.chance_basquete("total", soma, l, 4 * dec / TOT)
    baixo = lambda m: math.ceil(max(1.5, m) * 100 - 1e-9) / 100
    base = {"inicio": e["start"], "esporte": "Basquete", "liga": NOME, "sport_key": SK, "evento_id": f"k{e['id']}", "jogo": f"{casa} x {fora}", "casa_time": casa, "fora_time": fora,
            "tipo": "Total", "mercado": "totals", "minuto": round(dec, 1), "placar_alerta": f"{pc} x {pf}", "projecao": round(soma, 1)}
    regs, txt = [], []
    for lado, ls in (("Over", el_vivo.linhas(chance, 1)), ("Under", el_vivo.linhas(lambda l: 1 - chance(l), -1))):
        if ls:
            txt.append((f"➡️ {lado}: " + " | ".join(f"{l:g} com {baixo(m):.2f}+" for l, m, _ in ls), True))
            l, m, p = min(ls, key=lambda x: abs(x[1] - 1.87))
            regs.append({**base, "selecao": f"{lado} {l:g}", "prob": round(p, 3), "odd_minima": baixo(m)})
    if not regs:
        return False
    return sem_preco.enviar(cfg, regs, [("", False), (f"🔴 🏀 Total de pontos · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · Q4 {int(TOT - dec)}:{int((TOT - dec) % 1 * 60):02d}", False),
                                        ("Sem a odd da casa agora: entre só se a sua pagar a mínima", False), *txt, (f"📌 projeção {soma:.0f} pontos, pela nossa conta. No máximo 1 aposta. Vale com este placar", False)])


def checar(cfg, avisados):
    """Uma volta do monitor: [(aposta, mensagem)]."""
    import fontes
    import ponte
    out = []
    for x in ponte.lista_nba(fontes._nba())["events"]:
        e, ld = x["event"], x["liveData"]
        c, s = ld["matchClock"], ld["score"]
        dec, pc, pf, chave = c["minute"] + c["second"] / 60, int(s["home"]), int(s["away"]), f"nba|{e['id']}|credito"
        if str(c.get("periodId")) not in ("QUARTER1", "QUARTER2", "QUARTER3", "QUARTER4") or dec <= 0:
            continue
        coletor.RITMO["jogos"] += 1
        turno.basquete(e["id"], dec, c.get("running"), TOT)
        m = next((m for m in MARCAS if m - .02 <= dec <= m + DURA), None)
        ultima = m == MARCAS[-1]
        if m is None or chave in avisados or e["id"] in _FIM or _LIDAS.get((e["id"], m), 0) >= (2 if ultima else 1):
            continue
        pts = projetar(cfg, e["homeName"], e["awayName"], dec, pc, pf)
        if not pts:                  # sem conta não se gasta crédito
            _FIM.add(e["id"])
            print(f"NBA: {e['homeName']} x {e['awayName']} sem perfil dos times, sem alerta", flush=True)
            continue
        _LIDAS[e["id"], m] = _LIDAS.get((e["id"], m), 0) + 1
        al, vistas = com_preco(cfg, e, dec, pc, pf, pts, el_vivo.RESERVA + (0 if ultima else guardar()))
        if vistas:
            _COM_PRECO.add(e["id"])
        if al or ultima and vistas:
            _FIM.add(e["id"])
            avisados.append(chave)   # vale também para o próximo turno do monitor
        if al:
            out.append(al)
        elif ultima and _LIDAS[e["id"], m] >= 2 and e["id"] not in _COM_PRECO:
            avisados.append(chave)
            sem_odd(cfg, e, dec, pc, pf, pts)
    return out
