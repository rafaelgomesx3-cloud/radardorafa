"""Acompanhamento de perto dos jogos principais (só com a chave paga da The Odds API): total de gols/pontos da Pinnacle com
preço atual a cada 90 s. Sem plano pago não faz nada. As apostas passam pelas mesmas regras do monitor; a trava de preço de
até 60 s continua, e entre uma consulta e outra a confirmação avulsa (confirmar.py) cobre o que aparecer."""
import json
import time
from datetime import datetime, timezone

import bot
import confirmar
import lote

LIGAS = ["soccer_uefa_champs_league", "soccer_epl", "soccer_spain_la_liga", "soccer_italy_serie_a", "soccer_germany_bundesliga",
         "soccer_france_ligue_one", "soccer_brazil_campeonato", "soccer_conmebol_copa_libertadores", "soccer_uefa_europa_league",
         "basketball_nba"]
CUSTO = {"Futebol": 60, "Basquete": 95}  # créditos estimados por jogo a cada 90 s
JOGOS = {}  # evento_id -> {"estado", "mudou", "ult", "linhas", "gerado"}
USADO = {}  # evento -> relógio da última vez que o preço de perto foi usado
VAZIO = {}  # esporte -> consultas seguidas sem preço
VAZIO_ATE = {}  # esporte -> pausa (monotonic) após 10 vazias seguidas: volta a tentar depois de 30 min


def _vaga(cfg, uso, eid, esporte):
    """Há crédito para este jogo? Guarda acompanhar_reserva para as confirmações e divide 60% futebol, 40% basquete."""
    teto = confirmar.tetos(cfg, uso)[0]
    if not confirmar._COTA["pago"] or uso["usadas"] >= teto:
        return False
    if cfg.get("lote_ativo", True):  # a consulta por liga vem primeiro; por jogo (linhas alternativas) só com o que sobrar dela
        r = lote.ritmo(cfg, uso)
        return bool(r and r["sobra"] >= 1)
    verba = max(0, teto - int(cfg.get("acompanhar_reserva", 100))) * (0.6 if esporte == "Futebol" else 0.4)
    ac = uso.setdefault("acomp", {})
    meus = {k: v["n"] for k, v in ac.items() if v["esporte"] == esporte}
    if sum(meus.values()) >= verba:
        return False
    if confirmar._COTA["pago"].get("fim"):
        return True  # últimos dias antes de renovar: acompanha todos os jogos principais que der, até a cota acabar
    return eid in meus or len(meus) < int(verba // CUSTO[esporte])


def _consultar(cfg, uso, j, eid, esporte, p):
    try:
        ev = confirmar.evento_api(cfg, p, time.monotonic())
        if not ev:
            return
        d, _, _ = bot._get(f"/sports/{p['sport_key']}/events/{ev['id']}/odds",
                           {"apiKey": cfg["api_key"], "bookmakers": "pinnacle", "markets": "alternate_totals", "oddsFormat": "decimal"})
    except Exception as e:  # nunca imprime a URL: ela leva a chave
        cod = getattr(e, "code", "")
        print(f"acompanhamento: {type(e).__name__} {cod}", flush=True)
        if cod in (401, 429):
            confirmar._PAUSA["ate"] = time.monotonic() + 3600
        return
    uso["usadas"] += 1
    uso.setdefault("acomp", {})
    if eid not in uso["acomp"]:
        uso["acomp"][eid] = {"esporte": esporte, "jogo": p["jogo"], "n": 0}
        print(f"acompanhando de perto: {p['jogo']}", flush=True)
    uso["acomp"][eid]["n"] += 1
    confirmar.ARQ.write_text(json.dumps(uso, ensure_ascii=False, indent=1), encoding="utf-8")
    mk = next((k for b in d.get("bookmakers", []) if b.get("key") == "pinnacle" for k in b.get("markets", []) if k.get("key") == "alternate_totals"), None)
    linhas = {}
    for o in (mk or {}).get("outcomes", []):
        linhas.setdefault(float(o["point"]), {})[o["name"].lower()] = o["price"]
    j["linhas"] = {l: x for l, x in linhas.items() if set(x) == {"over", "under"}}
    j["gerado"] = datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00")) if mk else None
    j["buscado"] = datetime.now(timezone.utc)
    VAZIO[esporte] = 0 if j["linhas"] else VAZIO.get(esporte, 0) + 1
    if VAZIO[esporte] >= 10:
        VAZIO[esporte], VAZIO_ATE[esporte] = 0, time.monotonic() + 1800
        print(f"acompanhamento ({esporte}): 10 consultas sem preço seguidas, pausa de 30 min", flush=True)


def precos(cfg, esporte, sport_key, eid, casa, fora, inicio, estado=None, calmo=False):
    """(linhas {pontos: {over, under}}, idade em s) do jogo acompanhado, ou None. estado = placar no futebol: quando muda,
    o preço anterior deixa de valer e há consulta nova. calmo = intervalo: consulta menos."""
    fim = (confirmar._COTA.get("pago") or {}).get("fim")  # últimos dias antes de renovar: todas as ligas do monitor
    if not cfg.get("acompanhar_ativo", True) or not cfg.get("api_key") or not (fim or sport_key in cfg.get("acompanhar_ligas", LIGAS)):
        return None
    t, eid = time.monotonic(), str(eid)
    j = JOGOS.setdefault(eid, {"estado": estado, "mudou": None, "mudou_t": None, "ult": None, "linhas": {}, "gerado": None})
    if j["estado"] != estado:
        j.update(estado=estado, mudou=datetime.now(timezone.utc), mudou_t=t)
    espera = cfg.get("acompanhar_calmo_seg", 300) if calmo else cfg.get("acompanhar_seg", 90)
    if (confirmar._COTA.get("pago") or {}).get("fim") and not calmo:
        espera = min(espera, cfg.get("acompanhar_seg_fim", 60))  # últimos dias antes de renovar: gasta o que sobrou
    vence = j["ult"] is None or t - j["ult"] >= espera - 10  # folga: o monitor passa a cada ~30 s
    if j["mudou_t"] is not None and j["ult"] is not None and j["ult"] < j["mudou_t"] + 15:  # gol: dá 15 s para a Pinnacle reabrir
        vence = t >= j["mudou_t"] + 15
    if vence and t >= confirmar._PAUSA["ate"] and t >= VAZIO_ATE.get(esporte, 0):
        uso = confirmar._uso()
        try:
            vaga = _vaga(cfg, uso, eid, esporte)
        except Exception as e:
            print(f"acompanhamento, cota: {type(e).__name__}", flush=True)
            vaga = False
        if vaga:
            j["ult"] = t
            _consultar(cfg, uso, j, eid, esporte, {"sport_key": sport_key, "casa_time": casa, "fora_time": fora, "inicio": inicio, "jogo": f"{casa} x {fora}"})
    if not j["linhas"] or not j["gerado"] or (j["mudou"] and j["gerado"] < j["mudou"]):
        return None
    agora = datetime.now(timezone.utc)
    # idade = desde a consulta (+10 s de atraso da The Odds API), nunca acima da última mudança da Pinnacle
    idade = max(0.0, min((agora - j["gerado"]).total_seconds(), (agora - j.get("buscado", j["gerado"])).total_seconds() + 10))
    return (j["linhas"], idade) if idade <= cfg.get("aovivo_idade_max_seg", 60) else None  # fora da trava: vale o caminho normal


def _juntar(r, l, eid):
    """Linhas das duas consultas (por jogo e por liga; a mais nova vence na linha repetida) e a maior idade entre as usadas."""
    fontes = sorted([x for x in (r, l and (l["totals"], l["idade"])) if x], key=lambda x: -x[1])
    linhas = {}
    for f in fontes:
        linhas.update(f[0])
    if fontes:
        USADO[str(eid)] = time.monotonic()
    return linhas, max((f[1] for f in fontes), default=None)


def sem_repetir(copia, perto):
    """Linhas da cópia grátis que o preço de agora não trouxe: seguem na passada normal (e podem ganhar a confirmação avulsa)."""
    return {l: x for l, x in copia.items() if l not in perto}


def marcar(alertas):
    """Anota na aposta que o preço veio destas consultas, para a análise."""
    for p, _ in alertas:
        t = USADO.get(str(p.get("evento_id", "")).lstrip("k"))
        if t is not None and time.monotonic() - t < 90 and p["mercado"] in ("totals", "spreads"):
            p["preco_perto"] = True


def _futebol_gratis(cfg, sport_key, ev, estado, quer):
    """Plano grátis: 1 crédito traz todas as linhas de gols do jogo. quer() diz se vale: "intervalo" (só a linha 1.5), "quente", "limite" (só mais um gol) ou None."""
    motivo = quer() if quer and cfg.get("lote_gratis", False) else None
    if not motivo:
        return None
    import coletor
    t, eid = time.monotonic(), str(ev["id"])
    j = JOGOS.setdefault(eid, {"estado": estado, "mudou": None, "mudou_t": None, "ult": None, "linhas": {}, "gerado": None})
    if j["estado"] != estado:
        j.update(estado=estado, mudou=datetime.now(timezone.utc), mudou_t=t)
    uso = confirmar._uso()
    ac, teto = uso.get("acomp") or {}, confirmar.tetos(cfg, uso)[0]
    livre = min(teto - uso["usadas"] - lote.reserva(cfg, uso, datetime.now(timezone.utc)),
                int(teto * cfg.get("futebol_pago_parte", 0.4)) - sum(v["n"] for v in ac.values()))
    n = (ac.get(eid) or {}).get("n", 0)
    if motivo == "intervalo" and n >= int(cfg.get("futebol_pago_intervalo", 2)):
        livre = 0  # guarda créditos do jogo para o 2º tempo (pedido do usuário, 26/12/2026)
    if (livre >= 1 and sport_key not in coletor.SEM_ODDS_API and t >= confirmar._PAUSA["ate"] and t >= VAZIO_ATE.get("Futebol", 0)
            and n < int(cfg.get("futebol_pago_jogo", 4)) and (j["ult"] is None or t - j["ult"] >= cfg.get("futebol_pago_seg", 240))
            and (j["mudou_t"] is None or t >= j["mudou_t"] + 15)):  # gol: dá 15 s para a Pinnacle reabrir
        j["ult"] = t
        _consultar(cfg, uso, j, eid, "Futebol", {"sport_key": sport_key, "casa_time": ev["homeName"], "fora_time": ev["awayName"], "inicio": ev["start"],
                                                 "jogo": f"{ev['homeName']} x {ev['awayName']}"})
        print(f"consulta paga ({motivo}): {ev['homeName']} {estado} {ev['awayName']}, {len(j['linhas'])} linha(s)", flush=True)
    if not j["linhas"] or not j["gerado"] or (j["mudou"] and j["gerado"] < j["mudou"]):
        return None
    agora = datetime.now(timezone.utc)
    idade = max(0.0, min((agora - j["gerado"]).total_seconds(), (agora - j["buscado"]).total_seconds() + 10))  # mesma conta de precos()
    so = {"intervalo": 1.5, "limite": sum(map(int, estado.split("-"))) + 0.5}.get(motivo)
    linhas = {l: x for l, x in j["linhas"].items() if so is None or l == so}
    return (linhas, idade) if linhas and idade <= cfg.get("aovivo_idade_max_seg", 60) else None


def futebol(cfg, sport_key, ev, gc, gf, calmo, quer=None):
    """Preço no formato de aovivo.pinnacle_ao_vivo, só com gols do jogo inteiro. quer: ver _futebol_gratis."""
    if not cfg.get("api_key"):
        return None
    try:
        confirmar.tetos(cfg, confirmar._uso())  # de 30 em 30 min lê a cota (grátis) e descobre o plano
        if not confirmar._COTA["pago"]:
            r = _futebol_gratis(cfg, sport_key, ev, f"{gc}-{gf}", quer)
            if not r:
                return None
            USADO[str(ev["id"])] = time.monotonic()
            return {"h2h": {}, "gols": r[0], "escanteios": {}, "cantos": None, "gols_1t": {}, "idade": r[1], "placar": (gc, gf)}
    except Exception as e:  # nunca imprime a URL: ela leva a chave
        print(f"futebol, cota: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        return None
    r = precos(cfg, "Futebol", sport_key, ev["id"], ev["homeName"], ev["awayName"], ev["start"], f"{gc}-{gf}", calmo)
    l = lote.jogo(cfg, "Futebol", sport_key, ev["homeName"], ev["awayName"], ev["start"])
    mudou = JOGOS.get(str(ev["id"]), {}).get("mudou")
    if l and mudou and l["gerado"] < mudou:
        l = None  # preço de antes do gol
    gols, idade = _juntar(r, l, ev["id"])
    return {"h2h": {}, "gols": gols, "escanteios": {}, "cantos": None, "gols_1t": {}, "idade": idade, "placar": (gc, gf)} if gols else None


def basquete(cfg, sport_key, e, calmo=False, parado=False, idade_copia=None):
    """Preço no formato de aovivo_nba.pinnacle_nba, só com o total de pontos."""
    r = precos(cfg, "Basquete", sport_key, e["id"], e["homeName"], e["awayName"], e["start"])
    l = lote.jogo(cfg, "Basquete", sport_key, e["homeName"], e["awayName"], e["start"], calmo, parado, idade_copia)
    totais, idade = _juntar(r, l, e["id"])
    hand = l["spreads"] if l else {}
    return {"h2h": {}, "spreads": hand, "totals": totais, "times": {"home": {}, "away": {}}, "idade": idade} if totais or hand else None
