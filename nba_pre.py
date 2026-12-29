"""Pré-jogo do basquete no modelo de 30/12/2026 (decisão do usuário, 28/12/2026: os créditos grátis da The Odds API e do OddsPapi vão para o pré-jogo).

Uma leitura = 2 créditos (total e handicap) e traz TODOS os jogos da liga, com a Pinnacle (referência) e até 9 casas. A do OddsPapi (1 consulta)
completa as linhas alternativas da Pinnacle, porque a linha principal da casa muitas vezes é outra. A agenda da The Odds API não é cobrada.

NBA: até 4 leituras por dia, 1 a partir do meio-dia e até 3 perto do jogo, só depois da lista oficial de escalação (bot.pos_escalacao); com mais
de 3 horários, ficam os que têm mais jogos. EuroLeague: até 2, meio-dia e perto do primeiro jogo. Fora da vez não há preço: leitura velha criaria
valor falso, então nada é reaproveitado depois de VALE segundos. Só o robô do pré-jogo lê; o monitor nunca gasta crédito."""
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bot
import cobertura
import coletor
import propline

ARQ = Path(__file__).resolve().parent / "dados" / "nba_pre.json"            # leituras do dia
FECHAMENTO = ARQ.with_name("fechamento_pre.json")                         # odd justa perto do jogo (o monitor grava o dele em fechamento.json)
LIGAS = {"basketball_nba": 487, "basketball_euroleague": 382}
CASAS = {"unibet_nl": "Unibet", "unibet_se": "Unibet (Suécia)", "betsson": "Betsson", "williamhill": "William Hill", "marathonbet": "Marathonbet", "betway": "Betway",
         "betvictor": "BetVictor", "betfair_sb_uk": "Betfair", "coolbet": "Coolbet"}   # com a Pinnacle, 10: até 10 casas custam 1 crédito por mercado
MERCADOS = "totals,spreads"
CUSTO = 2
PERTO_MAX = {"basketball_nba": 3, "basketball_euroleague": 1}
JANELA = (7, 35)                  # minutos antes do jogo em que a escalação oficial já saiu
VALE = 600
MODO = [None]                     # "busca" (buscas e revisões do robô) ou "escalacao"; None = ninguém pode gastar
_AGENDA = {}                      # liga -> (relógio, jogos, créditos que restam)
_LEIT = {}                        # liga -> (relógio, {id: (Pinnacle, {casa: mercados})})
_ini = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))
_z = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# SÓ FONTES PAGAS + ODDSPAPI (pedido do usuário, 29/12/2026: "NBA pré-jogo usa o balldontlie e o OddsPapi"): a Pinnacle vem do OddsPapi (1 consulta traz a liga, com as linhas
# alternativas) e as casas vêm da balldontlie. As mesmas 4 leituras por dia. São as odds dos EUA destas casas: a pessoa confere na dela.
CASAS_BDL = {"bet365": "bet365 (EUA)", "betmgm": "BetMGM (EUA)", "betway": "Betway (EUA)", "betrivers": "BetRivers (EUA)"}
# SEM O PLANO DE ODDS (config "nba_creditos"; usuário, 29/12/2026: "a NBA pré-jogo usa a OddsPapi"): Pinnacle e casas do OddsPapi, 1 consulta por casa. Cabem 250 por mês:
# 2 leituras por dia (meio-dia e perto do horário com mais jogos) x (Pinnacle + 2 casas + nomes) = até 8
CASAS_PAPI = ["unibet", "coolbet"]
IDADE_MAX = [3600]                # segundos desde que a casa mexeu na odd
_dormir = time.sleep


def _agora():
    return datetime.now(timezone.utc)


def _dia(t):
    """A noite inteira conta no mesmo dia (vira às 6h de Brasília)."""
    return f"{t - timedelta(hours=9):%Y-%m-%d}"


def _ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar(d):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _chave():
    import os
    return os.environ.get("ODDS_API_KEY", "").strip()


def feitas(d, sk, agora):
    x = d.get(sk) or {}
    return x.get("feitas", []) if x.get("dia") == _dia(agora) else []


def ligas_do_dia(dia, plan=()):
    """Ligas de basquete com jogo no dia (Brasília), pelo que já se sabe: leituras do dia, agenda desta rodada e apostas da planilha. Não consulta nada."""
    d = _ler()
    return ({sk for sk in LIGAS if (d.get(sk) or {}).get("dia") == dia and any(f.get("jogos") for f in d[sk].get("feitas", []))}
            | {sk for sk, c in _AGENDA.items() if any(_dia(_ini(e["commence_time"])) == dia for e in c[1])}
            | {p["sport_key"] for p in plan if p.get("sport_key") in LIGAS and _dia(_ini(p["inicio"])) == dia})


def agenda(sk):
    """Jogos que ainda não começaram (grátis)."""
    import fontes
    if fontes.SO_PAGAS[0]:
        return _agenda_bdl(sk)
    c = _AGENDA.get(sk)
    if not c or time.monotonic() - c[0] > 1800:
        if not _chave():
            raise coletor.SemLeitura("sem a chave da The Odds API")
        try:
            r, resta, _ = bot._get(f"/sports/{sk}/events", {"apiKey": _chave()})
        except Exception as e:   # sem a mensagem: ela pode trazer o endereço com a chave
            raise coletor.EmDescanso(f"agenda da The Odds API: {type(e).__name__} {getattr(e, 'code', '')}") from None
        c = _AGENDA[sk] = (time.monotonic(), r, int(float(resta or 0)))
    return [e for e in c[1] if _ini(e["commence_time"]) > _agora()]


def _bdl(caminho):
    """Lista completa da balldontlie. O monitor usa a mesma chave: se o minuto estiver cheio, espera e tenta de novo (só o robô chega aqui)."""
    import balldontlie
    for k in range(3):
        d = balldontlie.tudo(caminho)
        if d is not None:
            return d
        if k < 2:
            _dormir(25)
    raise coletor.EmDescanso("balldontlie sem resposta agora")


def _agenda_bdl(sk):
    import fontes
    if sk == "basketball_euroleague" and fontes.PRE_NBA[0] and propline.ativa():   # só ela cobre o pré-jogo da EuroLeague
        c = _AGENDA.get(sk)
        if not c or time.monotonic() - c[0] > 1800:
            r = propline._pegar(f"{sk}/events")
            if r is None:
                raise coletor.EmDescanso("PropLine sem a agenda agora")
            c = _AGENDA[sk] = (time.monotonic(), [{**{k: e[k] for k in ("commence_time", "home_team", "away_team")}, "id": int(e["id"])} for e in r if e.get("away_team") and not e.get("is_outright")], 0)
        return [e for e in c[1] if _ini(e["commence_time"]) > _agora()]
    if sk != "basketball_nba" or not fontes.PRE_NBA[0]:
        raise coletor.SemLeitura("pré-jogo desta liga sem fonte")
    c = _AGENDA.get(sk)
    if not c or time.monotonic() - c[0] > 1800:
        js = _bdl(f"/v1/games?dates[]={_agora() - timedelta(hours=9):%Y-%m-%d}")
        c = _AGENDA[sk] = (time.monotonic(), [{"id": j["id"], "commence_time": j["datetime"], "home_team": j["home_team"]["full_name"], "away_team": j["visitor_team"]["full_name"]}
                                              for j in js if j.get("datetime")], 0)
    return [e for e in c[1] if _ini(e["commence_time"]) > _agora()]


def casas_bdl(itens, agora):
    """{id do jogo: {casa: {"totals", "spreads"}}} dos itens de /v2/odds. Odd parada há mais de IDADE_MAX, ou sem hora, fica fora: preço velho cria valor falso."""
    import ponte
    out, velhas = {}, 0
    for x in itens:
        if x.get("vendor") not in CASAS_BDL:
            continue
        idade = ponte.idade_odds({"atualizada": x.get("updated_at")}, agora)
        if idade is None or idade > IDADE_MAX[0]:
            velhas += 1
            continue
        m = {"totals": {}, "spreads": {}}
        for t in [x] + list(x.get("alternate_totals") or []):
            l, o, u = ponte._num(t.get("total_value")), ponte._dec(t.get("total_over_odds")), ponte._dec(t.get("total_under_odds"))
            if l and o and u:
                m["totals"].setdefault(l, {"over": o, "under": u})
        for t in [x] + list(x.get("alternate_spreads") or []):
            l, h, a = ponte._num(t.get("spread_home_value")), ponte._dec(t.get("spread_home_odds")), ponte._dec(t.get("spread_away_odds"))
            if l is not None and h and a:
                m["spreads"].setdefault(l + 0.0, {"home": h, "away": a})
        if m["totals"] or m["spreads"]:
            out.setdefault(x["game_id"], {})[CASAS_BDL[x["vendor"]]] = m
    if velhas:
        print(f"pré-jogo da NBA: {velhas} preço(s) de casa parados há mais de {IDADE_MAX[0] // 60:.0f} min, não usados", flush=True)
    return out


def _leitura_bdl(sk, v, agora):
    """Primeiro as casas (não gastam cota do mês); só com elas na mão vai 1 consulta ao OddsPapi."""
    import os

    import oddspapi
    from analista import casar
    alvo = {e["id"]: e for e in agenda(sk) if e["id"] in v[1]}
    casas = casas_bdl(_bdl("/v2/odds?" + "&".join(f"game_ids[]={i}" for i in alvo) + "&include_alternates=true"), agora)
    if not casas:
        raise coletor.SemLeitura("balldontlie sem odds das casas agora")
    if not os.environ.get("ODDSPAPI_KEY", "").strip():
        raise coletor.SemLeitura("sem a chave do OddsPapi")
    d = _ler()
    fs = feitas(d, sk, agora) + [{"tipo": v[0], "em": agora.isoformat(timespec="seconds"), "jogos": v[1]}]
    d[sk] = {"dia": _dia(agora), "feitas": fs}
    _gravar(d)                    # antes da resposta: consulta com erro também pode ser cobrada, e não se repete
    oddspapi.LIBERADO[0] = True
    try:
        pins = _alternativas(sk, d)
    finally:
        oddspapi.LIBERADO[0] = False
    jogos = {}
    for i, e in alvo.items():
        for (casa, fora, ini), m in pins.items():
            if abs((_ini(ini) - _ini(e["commence_time"])).total_seconds()) <= 3 * 3600 and casar(e["home_team"], [casa], .6) and casar(e["away_team"], [fora], .6):
                jogos[i] = ({**m, "casa": e["home_team"], "fora": e["away_team"], "inicio": e["commence_time"]}, casas.get(i, {}))
                break
    fs[-1]["lidos"] = len(jogos)
    _gravar(d)
    _LEIT[sk] = (time.monotonic(), jogos)
    print(f"pré-jogo da NBA: leitura '{v[0]}', {len(jogos)} de {len(alvo)} jogo(s) com a Pinnacle (OddsPapi); casas: {', '.join(sorted({c for x in casas.values() for c in x}))}", flush=True)
    return jogos


def _leitura_propline(sk, v, agora):
    """Pinnacle e casas pela PropLine, numa consulta só. None = fora do ar ou sem estes jogos: quem chama usa o OddsPapi."""
    from analista import casar
    alvo, lidos = {e["id"]: e for e in agenda(sk) if e["id"] in v[1]}, propline.pre(sk)
    jogos = {}
    for i, e in alvo.items():
        g = next((g for g in (lidos or {}).values() if abs((_ini(g[0]["inicio"]) - _ini(e["commence_time"])).total_seconds()) <= 3 * 3600
                  and casar(e["home_team"], [g[0]["casa"]], .6) and casar(e["away_team"], [g[0]["fora"]], .6)), None)
        if g:
            jogos[i] = ({**g[0], "casa": e["home_team"], "fora": e["away_team"], "inicio": e["commence_time"]}, g[1])
    if not jogos:
        return None
    casas, d = sorted({c for _, x in jogos.values() for c in x}), _ler()
    d[sk] = {"dia": _dia(agora), "feitas": feitas(d, sk, agora) + [{"tipo": v[0], "em": agora.isoformat(timespec="seconds"), "jogos": v[1], "lidos": len(jogos), "casas": casas, "fonte": propline.NOME}]}
    _gravar(d)
    _LEIT[sk] = (time.monotonic(), jogos)
    print(f"pré-jogo {sk}: leitura '{v[0]}', {len(jogos)} de {len(alvo)} jogo(s) com a Pinnacle; casas: {', '.join(casas) or 'nenhuma'} (PropLine, restam {propline._EST['resta']} consultas hoje; {propline.FORA[0]} preço(s) fora do ar descartado(s))", flush=True)
    return jogos


def _leitura_papi(sk, v, agora):
    """Pinnacle e casas pelo OddsPapi. Sem a Pinnacle, as consultas das casas nem saem."""
    import os

    import oddspapi
    from analista import casar
    if not os.environ.get("ODDSPAPI_KEY", "").strip():
        raise coletor.SemLeitura("sem a chave do OddsPapi")
    alvo, d = {e["id"]: e for e in agenda(sk) if e["id"] in v[1]}, _ler()
    fs = feitas(d, sk, agora) + [{"tipo": v[0], "em": agora.isoformat(timespec="seconds"), "jogos": v[1]}]
    d[sk] = {"dia": _dia(agora), "feitas": fs}
    _gravar(d)                    # antes da resposta: consulta com erro também pode ser cobrada, e não se repete
    oddspapi.LIBERADO[0] = True
    try:
        pins = _alternativas(sk, d)
        casas = {c: _alternativas(sk, d, c) for c in CASAS_PAPI} if pins else {}
    finally:
        oddspapi.LIBERADO[0] = False
    jogos = {}
    for i, e in alvo.items():
        k = next((k for k in pins if abs((_ini(k[2]) - _ini(e["commence_time"])).total_seconds()) <= 3 * 3600 and casar(e["home_team"], [k[0]], .6) and casar(e["away_team"], [k[1]], .6)), None)
        if k:
            jogos[i] = ({**pins[k], "casa": e["home_team"], "fora": e["away_team"], "inicio": e["commence_time"]},
                        {c.capitalize(): {m: x[k][m] for m in ("totals", "spreads")} for c, x in casas.items() if k in x})
    fs[-1].update(lidos=len(jogos), casas=sorted({c for _, x in jogos.values() for c in x}))
    _gravar(d)
    if not jogos:
        raise coletor.EmDescanso("OddsPapi sem os jogos da NBA agora")
    _LEIT[sk] = (time.monotonic(), jogos)
    print(f"pré-jogo da NBA: leitura '{v[0]}', {len(jogos)} de {len(alvo)} jogo(s) com a Pinnacle; casas: {', '.join(fs[-1]['casas']) or 'nenhuma'} (OddsPapi)", flush=True)
    return jogos


def faixas(jogos, n):
    """Até n horários de leitura [(início, ids)]: primeiro o que cobre mais jogos. Uma leitura 20 min antes serve até 15 min depois do horário."""
    resto, out = list(jogos), []
    while resto and len(out) < n:
        cobre = lambda t: [e for e in resto if timedelta(0) <= _ini(e["commence_time"]) - t <= timedelta(minutes=15)]
        t = max(sorted({_ini(e["commence_time"]) for e in resto}), key=lambda t: len(cobre(t)))
        pega = cobre(t)
        out.append((t, [e["id"] for e in pega]))
        resto = [e for e in resto if e not in pega]
    return sorted(out)


def vez(sk, modo, agora=None):
    """("meio-dia" ou "perto", ids) se é a hora de gastar uma leitura; senão None."""
    agora = agora or _agora()
    js, fs = [e for e in agenda(sk) if _dia(_ini(e["commence_time"])) == _dia(agora)], feitas(_ler(), sk, agora)
    perto = [f for f in fs if f["tipo"] == "perto"]
    falta = lambda e: (_ini(e["commence_time"]) - agora).total_seconds() / 60
    import fontes
    livres = (1 if fontes.NBA_CREDITOS[0] and not propline.ativa() else PERTO_MAX[sk]) - len(perto)
    if not js:
        return None
    if modo == "escalacao" and sk == "basketball_nba":
        lidos = {i for f in perto for i in f["jogos"]}
        for t, ids in faixas([e for e in js if e["id"] not in lidos], livres):
            if any(e["id"] in ids and JANELA[0] <= falta(e) <= JANELA[1] for e in js):
                return "perto", ids
    if modo == "busca":
        if agora.astimezone(bot.TZ_BR).hour >= 12 and not any(f["tipo"] == "meio-dia" for f in fs):
            return "meio-dia", [e["id"] for e in js]
        if sk != "basketball_nba" and livres > 0 and min(map(falta, js)) <= 135 and all(agora - _ini(f["em"]) >= timedelta(minutes=45) for f in fs):
            return "perto", [e["id"] for e in js]
    return None


def _alternativas(sk, d, casa="pinnacle"):
    """{(casa, fora, início): mercados} da Pinnacle (ou de outra casa) no OddsPapi, com as linhas alternativas. {} se não der: a leitura principal basta."""
    import os

    import oddspapi
    import varredura
    if not os.environ.get("ODDSPAPI_KEY", "").strip():
        return {}
    n = d.setdefault("nomes", {"nomes": {}, "nomes_ate": {}})
    varredura._nomes(n, 11, _agora())
    r = oddspapi._get("odds-by-tournaments", tournamentIds=str(oddspapi.IDS[sk]), bookmaker=casa)
    if not isinstance(r, list):
        return {}
    return {tuple(n["nomes"][f][:3]): m for f, m in oddspapi.converter(r, por_fixture=True).items() if f in n["nomes"]}


def _completar(jogos, alt):
    from analista import casar
    n = 0
    for pin, _ in jogos.values():
        for (casa, fora, ini), m in alt.items():
            if abs((_ini(ini) - _ini(pin["inicio"])).total_seconds()) <= 3 * 3600 and casar(pin["casa"], [casa], .6) and casar(pin["fora"], [fora], .6):
                for c in ("totals", "spreads"):
                    pin[c] = {**pin[c], **m[c]}
                n += 1
                break
    return n


def leitura(sk):
    """{id: (Pinnacle, {casa: mercados})}: a cópia desta rodada ou, se for a vez, uma leitura nova. Fora da vez, SemLeitura."""
    c = _LEIT.get(sk)
    if c and time.monotonic() - c[0] < VALE:
        return c[1]
    agora = _agora()
    v = vez(sk, MODO[0], agora) if MODO[0] else None
    if not v:
        raise coletor.SemLeitura("fora da vez")
    import fontes
    if fontes.SO_PAGAS[0]:
        jogos = _leitura_propline(sk, v, agora) if propline.ativa() else None
        if jogos:
            return jogos
        if sk != "basketball_nba":
            raise coletor.SemLeitura("EuroLeague sem odds agora")
        return (_leitura_papi if fontes.NBA_CREDITOS[0] else _leitura_bdl)(sk, v, agora)
    if _AGENDA[sk][2] < CUSTO:
        print(f"pré-jogo {sk}: créditos da The Odds API acabaram", flush=True)
        raise coletor.SemLeitura("sem créditos")
    d = _ler()
    fs = feitas(d, sk, agora) + [{"tipo": v[0], "em": agora.isoformat(timespec="seconds"), "jogos": v[1]}]
    d[sk] = {"dia": _dia(agora), "feitas": fs}
    _gravar(d)                    # antes da resposta: consulta com erro também pode ser cobrada, e não se repete
    ini = [_ini(e["commence_time"]) for e in agenda(sk) if _dia(_ini(e["commence_time"])) == _dia(agora)]
    try:
        r, resta, _ = bot._get(f"/sports/{sk}/odds", {"apiKey": _chave(), "bookmakers": ",".join(["pinnacle", *CASAS]), "markets": MERCADOS, "oddsFormat": "decimal",
                                                       "commenceTimeFrom": _z(agora), "commenceTimeTo": _z(max(ini) + timedelta(minutes=5))})
    except Exception as e:
        raise coletor.EmDescanso(f"The Odds API: {type(e).__name__} {getattr(e, 'code', '')}") from None
    pins = cobertura.converter(r, agora)
    jogos = {i: (p, {}) for i, p in pins.items()}
    for k, nome in CASAS.items():
        for i, m in cobertura.converter(r, agora, casa=k).items():
            if i in jogos:
                jogos[i][1][nome] = {c: m[c] for c in ("totals", "spreads")}
    alt = 0
    if any(casas for _, casas in jogos.values()):
        try:
            alt = _completar(jogos, _alternativas(sk, d))
        except Exception as e:
            print(f"OddsPapi no pré-jogo: {type(e).__name__}", flush=True)
    fs[-1].update(lidos=len(jogos), restam=int(float(resta or 0)))
    _gravar(d)
    _LEIT[sk] = (time.monotonic(), jogos)
    print(f"pré-jogo {sk}: leitura '{v[0]}', {len(jogos)} jogo(s) com a Pinnacle, {alt} com linhas alternativas; restam {resta} créditos", flush=True)
    return jogos


def proximos(sk):
    """Lista de jogos no formato da Kambi. Só sai se houver leitura: jogo sem preço não serve para nada."""
    import fontes
    import ponte
    if fontes.SO_PAGAS[0] and not MODO[0] and sk not in _LEIT:
        raise coletor.SemLeitura("só o robô do pré-jogo lê")   # o monitor não gasta nem a agenda
    if not agenda(sk):
        return []
    lidos = leitura(sk)
    return [ponte._evento(e["id"], e["home_team"], e["away_team"], e["commence_time"], sk, "NOT_STARTED") for e in agenda(sk) if e["id"] in lidos]


def pinnacle(sk):
    return {i: p for i, (p, _) in leitura(sk).items()}


def ofertas(evento, melhores):
    """Formato de coletor.kambi_ofertas: a maior odd de cada seleção, com o nome da casa."""
    sk = "basketball_" + evento["path"][-1]["termKey"]
    m = melhores((leitura(sk).get(evento["id"]) or (None, {}))[1])
    out = {"h2h": {}, "totals": {}, "chutes_gol": {}, "finalizacoes": {}, "escanteios": {}, "spreads": m.get("spreads", {}), "parciais": {},
           "chutes_gol_time": {}, "finalizacoes_time": {}, "escanteios_time": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
    out["totals"] = {l: {k.capitalize(): o for k, o in d.items()} for l, d in m.get("totals", {}).items()}
    return out


def guardar_fechamento(plan):
    """CLV: com a leitura de perto do jogo na mão, a odd justa das apostas pendentes que vão começar. Não gasta nada."""
    agora = _agora()
    alvo = [p for p in plan if p.get("resultado") == "pendente" and p.get("sport_key") in _LEIT and timedelta(0) < _ini(p["inicio"]) - agora <= timedelta(minutes=JANELA[1])]
    novos = coletor.fechamento(alvo) if alvo else {}
    if novos:
        try:
            f = json.loads(FECHAMENTO.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            f = {}
        FECHAMENTO.write_text(json.dumps({**f, **novos}, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(novos)
