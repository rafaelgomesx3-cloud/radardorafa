"""EuroLeague ao vivo no modelo de 30/12/2026 (aprovado pelo usuário em 28/12): nenhuma fonte traz a odd dela. Placar e relógio vêm do site oficial da
liga e o alerta diz a odd MÍNIMA do handicap e dos pontos de cada time; a pessoa confere na casa. O total fica fora: deu prejuízo em 302 jogos.

Duas mensagens por jogo, no máximo: na pausa do fim do 3º quarto (30') e dos 33 aos 37'. Mínima = 10% de valor na nossa conta. Acima de 30% a mensagem
manda desconfiar: nas odds reais o ganho dali vinha de linha velha. Entre 10 e 30% (backtest/el_sem_preco.py): handicap Unibet 96V 72D +17,2 e
Pinnacle 130V 75D +38,2; Over de um time +6,5 e +16,4.

COM OS CRÉDITOS GRÁTIS DA THE ODDS API (pedido do usuário, 29/12/2026; config "el_creditos"): a nossa conta é o gatilho e 1 crédito busca a odd de 9 casas. Só handicap, dos 30 aos
37', 1 leitura por minuto de jogo até sair o alerta. Medido em 302 jogos (backtest/el_creditos.py): todo minuto +27,8 un com 5,7 créditos por jogo; só aos 30' +5,6; aos 30, 33 e 36' +6,0.
Uma leitura traz todos os jogos rolando: a rodada inteira divide os créditos. Sem preço novo de casa nenhuma não há alerta.

Consultas: a tabela da liga a cada 3 h e, por jogo, uma leitura quando ele pode ter chegado aos 30' (o relógio do jogo não anda mais rápido que o de verdade)."""
import json
import math
import time
from datetime import datetime, timedelta, timezone

import analista
import bot
import coletor
import fluxo
import linha_pre
import nba_perfil
import odd_propria
import projecao
import propline
import sem_preco
import turno

URL = "https://live.euroleague.net/api/Header?gamecode={}&seasoncode=E{}"
SK, NOME, TOT, QM = "basketball_euroleague", "EuroLeague", 40, 10
MARCAS = ((30, 33), (33, 37))    # 30' = pausa do fim do 3º quarto
FOLGA, TETO = 1.10, 1.30
SEM_PRECO_DE = 32                # com os créditos: até aqui espera a odd da casa; depois, sem nenhuma, sai a odd mínima
_AGENDA = {"t": -1e9, "jogos": []}
NA_JANELA = [-1e9]              # relógio da última vez com jogo na janela: o monitor dá voltas curtas (aovivo.pausa)
_VOLTA = {}                      # jogo -> relógio da próxima leitura
_FEITAS = set()                  # (jogo, marca) resolvidas neste turno
_COM_PRECO = set()               # jogos com preço novo de alguma casa na última leitura: odd atrasada não segura o alerta (usuário, 29/12/2026)
_EST = {"falhas": 0, "ate": 0.0}


def _agora():
    return datetime.now(timezone.utc)


def _saude(campo):
    c = coletor._SAUDE.setdefault("EuroLeague (site oficial)", {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    c[campo] += 1


def _falhou(ex):
    """Recusa ou 3 falhas seguidas: 10, 20, 40, até 60 min sem consultar."""
    recusa = getattr(ex, "code", None) in (401, 403, 429, 451)
    _saude("recusas" if recusa else "falhas")
    _EST["falhas"] += 1
    if recusa or _EST["falhas"] >= 3:
        espera = min(600 * 2 ** max(0, _EST["falhas"] - (1 if recusa else 3)), 3600)
        _EST["ate"] = time.monotonic() + espera
        print(f"EuroLeague, site oficial: {type(ex).__name__}; sem consultar por {espera // 60} min", flush=True)


def _ok():
    _saude("ok")
    _EST["falhas"] = 0


def agenda():
    """[(código, temporada, início, casa, fora)] dos jogos ainda não disputados, com a cópia de 3 h. Cópia vencida serve se o site falhar."""
    t = time.monotonic()
    if t - _AGENDA["t"] > 3 * 3600 and t >= _EST["ate"]:
        try:
            js = analista._euroleague_jogos()
            _ok()
            _AGENDA.update(t=t, jogos=[(g["gameCode"], g["season"]["year"], datetime.fromisoformat(g["utcDate"].replace("Z", "+00:00")), g["local"]["club"]["name"], g["road"]["club"]["name"])
                                       for g in js if not g.get("played") and g.get("utcDate")])
        except Exception as ex:
            _falhou(ex)
    return _AGENDA["jogos"]


def placar(h):
    """(minutos jogados, pontos da casa, do visitante) da resposta do site, ou None. O relógio só vale se as duas contas dele combinam: GameTime conta o jogo
    para a frente, em minutos CHEIOS ("36:00" vale de 36:00 a 36:59; visto ao vivo em 29/12/2026), e RemainingPartialTime diz os segundos que faltam do quarto."""
    try:
        seg = lambda x: int(x.split(":")[0]) * 60 + int(x.split(":")[1])
        jogado, falta = seg(h["GameTime"].strip()), seg(h["RemainingPartialTime"].strip())
        pc, pf = int(h["ScoreA"]), int(h["ScoreB"])
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None
    # o fim de quarto que combina com os dois; a folga cobre o site trocar o minuto alguns segundos antes ou depois
    dec = next((q * 600 - falta for q in range(1, 5) if -5 <= q * 600 - falta - jogado <= 70), None) if 0 <= falta <= 600 and jogado <= TOT * 60 else None
    return None if dec is None else (dec / 60, pc, pf)


def linhas(chance, sinal):
    """[(linha, odd mínima, chance)] das linhas ,5 em volta da que a casa costuma dar (mínima perto de 1,87), da mais fácil para a mais difícil."""
    ok = [(l + .5, FOLGA / p, p) for l in range(-60, 330) for p in [chance(l + .5)] if .05 < p < .95]
    if not ok:
        return []
    meio = min(range(len(ok)), key=lambda i: abs(ok[i][1] - 1.87))
    perto = [x for x in ok[max(0, meio - 4):meio + 5:2] if 1.5 <= x[1] <= 2.6]
    return sorted(perto, key=lambda x: sinal * x[0])


def _projetar(cfg, casa, fora, dec, pc, pf):
    """(casa, visitante, pontos) no fim do jogo; None sem o perfil dos times ou a força deles."""
    resta = TOT - dec
    quartos = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
    perfil = lambda n, adv, lado: sum(f * nba_perfil.esperado_time(n, adv, lado, f"q{i + 1}", liga="euroleague") for i, f in quartos if f > 0)
    try:
        pontos = projecao.nova(cfg, pc, pf, resta, TOT, perfil(casa, fora, "casa"), perfil(fora, casa, "fora"))
    except TypeError:                # time sem jogos na temporada
        return None
    res = projecao.resultado(cfg, pc, pf, resta, TOT, linha_pre.forca(casa, fora), pontos) if pontos else None
    return (*res, pontos) if res else None


def contas(cfg, casa, fora, dec, pc, pf):
    """{"spreads": [(time, linhas)], "pontos_time": [(time, linhas, projeção)]} pela nossa conta, ou None sem o perfil dos times ou a força deles."""
    res = _projetar(cfg, casa, fora, dec, pc, pf)
    if not res:
        return None
    pontos = res[2]
    d, q = res[0] - res[1], 4 * dec / TOT
    hcp = lambda centro: lambda l: odd_propria.chance_basquete("hcp", centro, l, q, True)
    time_ = lambda centro: lambda l: odd_propria.chance_basquete("time", centro, l, q, True)
    return {"spreads": [(casa, linhas(hcp(d), -1)), (fora, linhas(hcp(-d), -1))],
            "pontos_time": [(casa, linhas(time_(pontos[0]), 1), pontos[0]), (fora, linhas(time_(pontos[1]), 1), pontos[1])]}


def alertar(cfg, jogo, marca, dec, pc, pf, so=None):
    """so = um mercado só (o usuário tirou os pontos de um time da EuroLeague em 29/12/2026)."""
    cod, _, ini, casa, fora = jogo
    c = contas(cfg, casa, fora, dec, pc, pf)
    if c and so:
        c = {so: c[so]}
    if not c:
        print(f"EuroLeague: {casa} x {fora} sem perfil ou força dos times, sem alerta", flush=True)
        return False
    baixo = lambda m: math.ceil(max(1.5, m) * 100 - 1e-9) / 100
    base = {"inicio": ini.isoformat(timespec="seconds").replace("+00:00", "Z"), "esporte": "Basquete", "liga": NOME, "sport_key": SK, "evento_id": f"el{cod}-{marca}", "jogo": f"{casa} x {fora}",
            "casa_time": casa, "fora_time": fora, "minuto": round(dec, 1), "placar_alerta": f"{pc} x {pf}"}
    regs, msg = [], [("", False), (f"🔴 🏀 EuroLeague, SEM PREÇO · {bot.com_bandeira(NOME, SK)}", True),
                     (f"{casa} {pc}x{pf} {fora} · {'⏸️ fim do 3º quarto' if abs(dec - 30) < .05 else f'{int(dec)} min de jogo'}", False),
                     ("Entre só se a sua casa pagar a odd mínima ou mais:", False)]
    for merc, itens in c.items():
        msg.append(("➡️ Handicap" if merc == "spreads" else "➡️ Pontos de um time", True))
        for nome, ls, *proj in itens:
            if not ls:
                continue
            rot = (lambda l: f"{l:+g}") if merc == "spreads" else (lambda l: f"Over {l:g}")
            msg.append((f"{nome}: " + " | ".join(f"{rot(l)} com {baixo(m):.2f}+" for l, m, _ in ls), False))
            l, m, p = min(ls, key=lambda x: abs(x[1] - 1.87))
            regs.append({**base, "tipo": "Handicap" if merc == "spreads" else "Pontos do time", "mercado": merc, "selecao": f"{nome} {rot(l)}", "prob": round(p, 3), "odd_minima": baixo(m),
                         **({"projecao": round(proj[0], 1)} if proj else {})})
    if not regs:
        return False
    msg += [(f"No máximo 1 aposta por mercado. Odd {TETO / FOLGA - 1:.0%} acima da mínima ou mais: desconfie, a linha pode estar velha", False),
            ("Vale só com este placar. Se mudou, não entre", False)]
    return sem_preco.enviar(cfg, regs, msg, manda=cfg.get("sem_odd_varias", False))      # vários mercados e odds na mesma mensagem: só anota (usuário, 31/12/2026)


# ---------------------------------------------------------------- com a odd das casas (The Odds API, créditos grátis)
_ODDS = {"t": -1e9, "jogos": [], "resta": None}
VALE_ODDS, PRECO_MAX, RESERVA = 20, 60, 5   # segundos da cópia; idade máxima do preço da casa; créditos que ficam


def achar(lista, casa, fora, mercado):
    """[(casa de aposta, jogo)] deste jogo, só de quem tem o mercado."""
    return [(n, g) for n, js in lista for g in [next((g for g in js.values() if analista.casar(casa, [g["casa"]], .6) and analista.casar(fora, [g["fora"]], .6)), None)] if g and g.get(mercado)]


def precos(casa, fora, credito, copia=None, sk=SK, mercado="spreads", nome=NOME, reserva=None, vale=None, livre=True):
    """[(casa de aposta, jogo)] de agora (a da PropLine pode vir atrasada: propline.atrasada). Primeiro a PropLine (sobra consulta); a The Odds API só cobre buraco: PropLine fora do ar, ou sem este jogo com `credito`."""
    r = propline.casas(sk, "spreads,totals", propline.ATRASO, vale) if livre else None   # os dois mercados na mesma consulta
    out = achar(r, casa, fora, mercado) if r is not None else []
    return out if out or r is not None and not credito else achar(_casas(copia, sk, mercado, nome, reserva), casa, fora, mercado)


def _casas(copia=None, sk=SK, mercado="spreads", nome=NOME, reserva=None):
    """[(casa, {id: jogo})] com o preço de agora de cada casa num mercado, por 1 crédito. [] sem crédito ou com falha. A NBA (nba_creditos.py) usa a mesma
    leitura com a cópia dela; o saldo é um só (_ODDS["resta"]), e a EuroLeague deixa a parte da NBA."""
    import cobertura
    import fontes
    import nba_pre
    t = time.monotonic()
    o = _ODDS if copia is None else copia
    if t - o["t"] < VALE_ODDS:
        return o["jogos"]
    if reserva is None:
        import nba_creditos
        reserva = RESERVA + (nba_creditos.guardar() if fontes.NBA_CREDITOS[0] else 0)
    if not nba_pre._chave() or _ODDS["resta"] is not None and _ODDS["resta"] <= reserva:
        return []
    c = coletor._SAUDE.setdefault(f"The Odds API ({nome})", {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    o.update(t=t, jogos=[])
    fontes.ODDS_API[0] = True
    try:
        r, resta, _ = bot._get(f"/sports/{sk}/odds", {"apiKey": nba_pre._chave(), "bookmakers": ",".join(nba_pre.CASAS), "markets": mercado, "oddsFormat": "decimal", "commenceTimeTo": f"{_agora():%Y-%m-%dT%H:%M:%SZ}"})
    except Exception as ex:              # sem a mensagem: ela pode trazer o endereço com a chave
        cod = getattr(ex, "code", "")
        c["recusas" if cod in (401, 429) else "falhas"] += 1
        o["t"] = t + (3600 if cod in (401, 429) else 60)
        print(f"{nome}, The Odds API: {type(ex).__name__} {cod}", flush=True)
        return []
    finally:
        fontes.ODDS_API[0] = False
    c["ok"] += 1
    _ODDS["resta"] = int(float(resta)) if resta else None
    o["jogos"] = [(rot, cobertura.converter(r, _agora(), idade_max=PRECO_MAX, casa=k)) for k, rot in nba_pre.CASAS.items()]
    return o["jogos"]


def _minimo(cfg, dec):
    """Valor mínimo do handicap: 3% dos 30 aos 33 min, 5% dali em diante (longo prazo, 30/12/2026, backtest/preco_longo_prazo.py, 302 jogos, Unibet: 162 apostas +19,4 un -> 143, +30,8;
    entrando 30 s depois, -3,4 -> +1,6; a bet365 também melhora)."""
    v = cfg.get("el_gatilho_ev", .03)
    return max(v, cfg.get("el_gatilho_ev_fim", 0)) if dec >= 33.98 else v


def com_preco(cfg, jogo, dec, pc, pf, credito=True):
    """_com_preco com o placar mais novo: o nosso ou o da bet365, quando ela está à frente."""
    import fonte365

    def conta(d, c, f, velho):
        return _com_preco(cfg, jogo, d, c, f, credito, velho) if d <= MARCAS[-1][1] and abs(c - f) < 20 else None

    return fonte365.com_placar(cfg, SK, f"el{jogo[0]}", *jogo[3:5], (dec, pc, pf), QM, conta)


def _com_preco(cfg, jogo, dec, pc, pf, credito=True, velho=None):
    import cota_propline                     # aqui dentro: ele também importa este arquivo
    """(aposta, mensagem) se alguma casa paga 3 a 15% acima da nossa conta agora; senão None."""
    cod, _, ini, casa, fora = jogo
    res = _projetar(cfg, casa, fora, dec, pc, pf)
    if not res:
        return None
    ops, vistas, res_velho = [], 0, _projetar(cfg, casa, fora, *velho) if velho else None
    q = lambda r, d, l: odd_propria.chance_basquete("hcp", r[0] - r[1], l, 4 * d / TOT, True)
    import fonte365

    def todas():
        yield from precos(casa, fora, credito and dec >= SEM_PRECO_DE - 1, vale=cota_propline.ritmo_el(_AGENDA["jogos"], _FEITAS))
        yield from fonte365.precos(cfg, SK, f"el{cod}", casa, fora, "spreads", dec, max((x[0] for x in ops), default=-1) if vistas else None)

    for nome, g in todas():
        for l, o in g["spreads"].items():
            p, hora = odd_propria.mista(q(res, dec, l), o["home"], o["away"]), propline.atrasada(g, "spreads", l)
            a = b = p
            if res_velho and nome != fonte365.NOME:
                w = odd_propria.mista(q(res_velho, velho[0], l), o["home"], o["away"])
                a, b = min(p, w), max(p, w)
            havia = True, True
            vistas += not hora and nome != fonte365.NOME
            conf = hora or propline.a_conferir(g, "spreads", l)
            antes = propline.placar_em(f"el{cod}", conf) if conf else None
            r = _projetar(cfg, casa, fora, *antes) if antes else None
            if r:                    # o valor tem de existir também com o placar da hora da odd
                x = odd_propria.mista(q(r, antes[0], l), o["home"], o["away"])
                teto = cfg.get("ev_maximo", .15)
                if hora:
                    a, b = min(a, x), max(b, x)
                elif cfg.get("el_sincronia", True):   # desligada em 29/12/2026: até 60 s ela cortava metade dos alertas e a odd não ficava mais firme (backtest/sincronia_el.py)
                    havia = propline.havia_valor(x, o["home"], teto), propline.havia_valor(1 - x, o["away"], teto)
            minimo_ = _minimo(cfg, dec)
            for k, (odd_, agora_, rot_) in enumerate(((o["home"], p, f"{casa} {l:+g}"), (o["away"], 1 - p, f"{fora} {-l:+g}"))):
                if agora_ * odd_ - 1 >= minimo_:
                    antes_ = None if not r else (x if k == 0 else 1 - x) * odd_ - 1
                    fluxo.conta(f"el{cod}", dec, (pc, pf), "spreads", rot_, nome, odd_, g.get("horas", {}).get(("spreads", l)), agora_ * odd_ - 1, antes_,
                                "atrasada sem placar" if hora and not r else "sem valor na hora" if (not havia[k] or hora and antes_ < minimo_) else "seguiu")
            if hora and not r:       # atrasada e sem o placar daquela hora
                continue
            ops += [z for z, tinha in zip([(a * o["home"] - 1, f"{casa} {l:+g}", o["home"], a, nome, hora), ((1 - b) * o["away"] - 1, f"{fora} {-l:+g}", o["away"], 1 - b, nome, hora)], havia) if tinha]
    if vistas:
        _COM_PRECO.add(cod)
    fonte365.anotar(f"el{cod}", "spreads", [x[0] for x in ops if x[4] == fonte365.NOME])
    ok = [x for x in ops if _minimo(cfg, dec) <= x[0] <= cfg.get("ev_maximo", .15) and cfg.get("aovivo_odd_minima", 1.5) <= x[2] <= cfg.get("odd_maxima", 3.5)]
    print(f"EuroLeague: {casa} {pc}x{pf} {fora}, {dec:.1f} min | {vistas} preço(s) de casa, melhor valor {max((x[0] for x in ops), default=0):+.1%} | créditos: {_ODDS['resta']}", flush=True)
    if not ok:
        return None
    ev, sel, odd, p, nome, hora = max(ok, key=lambda x: (not x[5], x[0]))   # a odd de agora vem na frente da atrasada
    un = .5 if ev < .06 else 1.0 if ev < .10 else 1.5
    stake = un * cfg.get("unidade", 100)
    q = min(int(dec // QM) + 1, 4)
    quando = "fim do Q3" if abs(dec - 30) < .05 else f"Q{q} {int(q * QM - dec)}:{int((q * QM - dec) % 1 * 60):02d}"
    conta = f"projeção {casa} {res[0]:.0f} x {res[1]:.0f} {fora}"
    linha = {"esporte": "Basquete", "detectada": _agora().isoformat(), "inicio": ini.isoformat(timespec="seconds").replace("+00:00", "Z"), "liga": NOME, "sport_key": SK, "evento_id": f"el{cod}", "jogo": f"{casa} x {fora}",
             "casa_time": casa, "fora_time": fora, "tipo": "Handicap", "mercado": "spreads", "selecao": sel, "casa": nome, "odd": round(odd, 3), "odd_justa": round(1 / p, 3), "ev": round(ev, 4),
             "stake": round(stake, 2), "stake_pct": round(stake / cfg["banca"], 4), "minuto": quando, "placar_alerta": f"{pc} x {pf}", "idade_justa": round((_agora() - hora).total_seconds()) if hora else 0, "momento": conta, "placar": "", "resultado": "pendente",
             "lucro": 0.0, "lucro_unidade": 0.0, "quartos": round(dec / QM, 2), "conta_el": True}
    return fonte365.guardar(linha, _minimo(cfg, dec)), [("", False), (f"🔴 🏀 Handicap · {bot.com_bandeira(NOME, SK)}", True), (f"{casa} {pc}x{pf} {fora} · {quando}", False),
                   (f"➡️ {sel} @ {odd:.2f} ({nome}) · mín {1 / p * (1 + _minimo(cfg, dec)):.2f}", True), (bot.pule(1 / p * (1 + _minimo(cfg, dec))), False), (f"EV {ev * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                   *([(propline.aviso(hora), False)] if hora else []), (f"📌 {conta}. Preço justo pela nossa conta", False)]


def _marca(dec):
    return next((a for a, b in MARCAS if a - .02 <= dec < b or a == MARCAS[-1][0] <= dec <= b), None)


def checar(cfg, avisados=()):
    """Uma volta do monitor. Com os créditos, devolve [(aposta, mensagem)] para o caminho normal dos alertas; sem eles, os alertas sem preço saem direto, em planilha própria."""
    import fontes
    creditos, out = fontes.EL_CREDITOS[0], []
    t, agora = time.monotonic(), _agora()
    for j in agenda():
        cod, ano, ini = j[:3]
        if not ini + timedelta(minutes=45) <= agora <= ini + timedelta(hours=3) or (cod, "fim") in _FEITAS:
            continue
        if t < _VOLTA.get(cod, 0) or t < _EST["ate"]:
            coletor.RITMO["jogos"] += t >= _EST["ate"]
            continue
        try:
            h = json.loads(analista._get(URL.format(cod, ano), 12))
            _ok()
        except Exception as ex:
            _falhou(ex)
            _VOLTA[cod] = t + 60
            continue
        p = placar(h)
        if p is None:
            _VOLTA[cod] = t + 60
            if (cod, "relógio") not in _FEITAS:
                _FEITAS.add((cod, "relógio"))
                print(f"EuroLeague: relógio não entendido (GameTime {h.get('GameTime')!r}, resta {h.get('RemainingPartialTime')!r}, ao vivo {h.get('Live')!r})", flush=True)
            continue
        dec, pc, pf = p
        coletor.RITMO["jogos"] += 1
        fluxo.nomes(f"el{cod}", j[3], j[4], "euroleague")
        propline.anotar(f"el{cod}", dec, pc, pf)
        turno.basquete(f"el{cod}", dec, None, TOT)
        if dec > MARCAS[-1][1]:
            _FEITAS.add((cod, "fim"))
            continue
        if creditos:
            chave, minuto = f"nba|el{cod}|conta", (cod, f"min {int(dec + .02)}")
            if chave in avisados:
                _FEITAS.add((cod, "fim"))
                continue
            novo, livre = minuto not in _FEITAS, propline.ativa()
            if dec >= MARCAS[0][0] - .02:
                NA_JANELA[0] = t
            if dec >= MARCAS[0][0] - .02 and (novo or livre) and abs(pc - pf) < 20:
                _FEITAS.add(minuto)      # crédito da The Odds API: 1 leitura por minuto de jogo. PropLine: toda volta (usuário, 30/12/2026: "não tem por que espaçar")
                if novo:
                    _COM_PRECO.discard(cod)
                x = com_preco(cfg, j, dec, pc, pf, novo)
                if x:
                    avisados.append(chave)
                    _FEITAS.add((cod, "fim"))
                    out.append(x)
                elif dec < SEM_PRECO_DE - 1 and cod not in _COM_PRECO and propline.ativa():
                    _FEITAS.discard(minuto)   # preço velho ou ainda sem preço: olha de novo na próxima volta, sem gastar crédito
                elif dec >= SEM_PRECO_DE and cod not in _COM_PRECO and not sem_preco.ja(f"el{cod}-conta", "spreads"):
                    alertar(cfg, j, "conta", dec, pc, pf, "spreads")   # sem crédito ou sem preço: a nossa odd mínima, uma vez por jogo (usuário, 29/12/2026)
            _VOLTA[cod] = t + max(13 if livre else 20, (MARCAS[0][0] - dec) * 60 - 2)
            continue
        m = _marca(dec)
        if m and (cod, m) not in _FEITAS:
            _FEITAS.add((cod, m))
            if abs(pc - pf) < 20 and not sem_preco.ja(f"el{cod}-{m}", "spreads"):
                alertar(cfg, j, m, dec, pc, pf)
        prox = next((a for a, _ in MARCAS if a > dec + .02), None)
        if prox is None and (cod, MARCAS[-1][0]) in _FEITAS:
            _FEITAS.add((cod, "fim"))
        _VOLTA[cod] = t + max(20, (prox - dec) * 60 - 2) if prox else t + 25
    return out
