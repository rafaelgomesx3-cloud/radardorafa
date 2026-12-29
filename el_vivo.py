"""EuroLeague ao vivo no modelo de 30/12/2026 (aprovado pelo usuário em 28/12): nenhuma fonte traz a odd dela. Placar e relógio vêm do site oficial da
liga e o alerta diz a odd MÍNIMA do handicap e dos pontos de cada time; a pessoa confere na casa. O total fica fora: deu prejuízo em 302 jogos.

Duas mensagens por jogo, no máximo: na pausa do fim do 3º quarto (30') e dos 33 aos 37'. Mínima = 10% de valor na nossa conta. Acima de 30% a mensagem
manda desconfiar: nas odds reais o ganho dali vinha de linha velha. Entre 10 e 30% (backtest/el_sem_preco.py): handicap Unibet 96V 72D +17,2 e
Pinnacle 130V 75D +38,2; Over de um time +6,5 e +16,4.

Consultas: a tabela da liga a cada 3 h e, por jogo, uma leitura quando ele pode ter chegado aos 30' (o relógio do jogo não anda mais rápido que o de verdade)."""
import json
import math
import time
from datetime import datetime, timedelta, timezone

import analista
import bot
import coletor
import linha_pre
import nba_perfil
import odd_propria
import projecao
import sem_preco
import turno

URL = "https://live.euroleague.net/api/Header?gamecode={}&seasoncode=E{}"
SK, NOME, TOT, QM = "basketball_euroleague", "EuroLeague", 40, 10
MARCAS = ((30, 33), (33, 37))    # 30' = pausa do fim do 3º quarto
FOLGA, TETO = 1.10, 1.30
_AGENDA = {"t": -1e9, "jogos": []}
_VOLTA = {}                      # jogo -> relógio da próxima leitura
_FEITAS = set()                  # (jogo, marca) resolvidas neste turno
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
    para a frente e RemainingPartialTime o que falta do quarto."""
    try:
        seg = lambda x: int(x.split(":")[0]) * 60 + int(x.split(":")[1])
        jogado, falta = seg(h["GameTime"].strip()), seg(h["RemainingPartialTime"].strip())
        pc, pf = int(h["ScoreA"]), int(h["ScoreB"])
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None
    if jogado > TOT * 60 or min((jogado + falta) % 600, 600 - (jogado + falta) % 600) > 2:
        return None
    return jogado / 60, pc, pf


def linhas(chance, sinal):
    """[(linha, odd mínima, chance)] das linhas ,5 em volta da que a casa costuma dar (mínima perto de 1,87), da mais fácil para a mais difícil."""
    ok = [(l + .5, FOLGA / p, p) for l in range(-60, 160) for p in [chance(l + .5)] if .05 < p < .95]
    if not ok:
        return []
    meio = min(range(len(ok)), key=lambda i: abs(ok[i][1] - 1.87))
    perto = [x for x in ok[max(0, meio - 4):meio + 5:2] if 1.5 <= x[1] <= 2.6]
    return sorted(perto, key=lambda x: sinal * x[0])


def contas(cfg, casa, fora, dec, pc, pf):
    """{"spreads": [(time, linhas)], "pontos_time": [(time, linhas, projeção)]} pela nossa conta, ou None sem o perfil dos times ou a força deles."""
    resta = TOT - dec
    quartos = [(i, max(0.0, min(float(QM), (i + 1) * QM - dec)) / QM) for i in range(4)]
    perfil = lambda n, adv, lado: sum(f * nba_perfil.esperado_time(n, adv, lado, f"q{i + 1}", liga="euroleague") for i, f in quartos if f > 0)
    try:
        pontos = projecao.nova(cfg, pc, pf, resta, TOT, perfil(casa, fora, "casa"), perfil(fora, casa, "fora"))
    except TypeError:                # time sem jogos na temporada
        return None
    res = projecao.resultado(cfg, pc, pf, resta, TOT, linha_pre.forca(casa, fora), pontos) if pontos else None
    if not res:
        return None
    d, q = res[0] - res[1], 4 * dec / TOT
    hcp = lambda centro: lambda l: odd_propria.chance_basquete("hcp", centro, l, q, True)
    time_ = lambda centro: lambda l: odd_propria.chance_basquete("time", centro, l, q, True)
    return {"spreads": [(casa, linhas(hcp(d), -1)), (fora, linhas(hcp(-d), -1))],
            "pontos_time": [(casa, linhas(time_(pontos[0]), 1), pontos[0]), (fora, linhas(time_(pontos[1]), 1), pontos[1])]}


def alertar(cfg, jogo, marca, dec, pc, pf):
    cod, _, ini, casa, fora = jogo
    c = contas(cfg, casa, fora, dec, pc, pf)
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
    return sem_preco.enviar(cfg, regs, msg)


def _marca(dec):
    return next((a for a, b in MARCAS if a - .02 <= dec < b or a == MARCAS[-1][0] <= dec <= b), None)


def checar(cfg):
    """Uma volta do monitor. Nunca devolve alerta para as travas de odd: estes saem direto, em planilha própria."""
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
        turno.basquete(f"el{cod}", dec, None, TOT)
        if dec > MARCAS[-1][1]:
            _FEITAS.add((cod, "fim"))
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
