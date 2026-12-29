"""Cobertura do pré-jogo com créditos da The Odds API (pedido do usuário em 23/12/2026).

Quando a Pinnacle recusa a consulta de uma liga (401, 403, 429...), o preço dela vem da The Odds API, se houver jogo antes da
próxima busca. A verba do mês (odds_api_pre_mes) é dividida pelos dias que faltam; o que sobra de um dia volta para a divisão
dos seguintes. Acabou a parte do dia: segue só o método grátis. O resto da cota é do ao vivo (bot.creditos_vivo)."""
import json
from datetime import datetime, timedelta, timezone

RESERVA = 3  # créditos do dia que as consultas dirigidas não usam: uma liga com três mercados
MERCADOS = {"Basquete": ("spreads", "totals", "h2h"), "Futebol": ("totals", "h2h", "spreads")}


def dias_restantes(hoje):
    import calendar
    return calendar.monthrange(hoje.year, hoje.month)[1] - hoje.day + 1


def dia_da_cota(agora):
    """Dia de Brasília para a conta da cota grátis. Ela zera às 00:00 UTC do dia 1º (21h de Brasília da véspera): daí em diante já é o
    mês novo, e não o último dia do velho (que poderia gastar tudo o que resta)."""
    import bot
    utc, br = agora.astimezone(timezone.utc).date(), agora.astimezone(bot.TZ_BR).date()
    return utc if utc.day == 1 else br


def ler_uso(arq, hoje):
    """Uso do dia; na virada zera o dia, mas guarda a medição e o gasto do mês."""
    try:
        velho = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        velho = {}
    if velho.get("dia") == hoje.isoformat():
        uso = velho
    else:
        uso = {"dia": hoje.isoformat(), "usadas": 0, "jogos": []}
        if velho.get("dia", "")[:7] == uso["dia"][:7]:
            uso.update({k: velho[k] for k in ("medicao", "pre_gasto") if k in velho})
    uso.setdefault("pre_gasto", 0)
    return uso


def verba(cfg, hoje):
    """Créditos do pré-jogo no mês, ou None se o mês não tem verba própria (vale a regra antiga)."""
    return (cfg.get("odds_api_pre_mes") or {}).get(f"{hoje:%Y-%m}")


def resta_verba(cfg, uso, hoje):
    v = verba(cfg, hoje)
    return None if v is None else max(0, int(v) - uso["pre_gasto"])


def parte_do_dia(cfg, uso, hoje):
    """Total que o pré-jogo pode usar hoje, contando o que já usou."""
    resta = resta_verba(cfg, uso, hoje)
    return None if resta is None else (resta + uso["usadas"]) // dias_restantes(hoje)


def gastar(uso, n):
    uso["usadas"] += n
    uso["pre_gasto"] += n


def converter(eventos, agora, idade_max=900, casa="pinnacle"):
    """Resposta da The Odds API no formato de coletor.pinnacle (só linhas principais)."""
    jogos, chave = {}, casa
    for e in eventos:
        casa, fora = e["home_team"], e["away_team"]
        j = {"casa": casa, "fora": fora, "inicio": e["commence_time"], "h2h": {}, "totals": {}, "escanteios": {}, "spreads": {},
             "parciais": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
        lado = {casa: "home", fora: "away", "Draw": "draw"}
        for mk in next((b.get("markets", []) for b in e.get("bookmakers", []) if b.get("key") == chave), []):
            idade = (agora - datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00"))).total_seconds()
            if idade > idade_max:
                continue  # preço velho cria valor falso
            o = mk["outcomes"]
            if mk["key"] == "h2h":
                j["h2h"] = {lado[x["name"]]: x["price"] for x in o if x["name"] in lado}
            elif mk["key"] == "totals":
                for x in o:
                    j["totals"].setdefault(float(x["point"]), {})[x["name"].lower()] = x["price"]
            elif mk["key"] == "spreads":  # chave = pontos do mandante
                for x in o:
                    if x["name"] in (casa, fora):
                        j["spreads"].setdefault(float(x["point"]) * (1 if x["name"] == casa else -1) + 0.0, {})[lado[x["name"]]] = x["price"]
        for campo in ("totals", "spreads"):
            j[campo] = {l: v for l, v in j[campo].items() if len(v) == 2}
        if j["h2h"] or j["totals"] or j["spreads"]:
            jogos[e["id"]] = j
    return jogos


def criar(cfg, r, agora=None):
    """Função que o coletor chama quando a Pinnacle recusa uma liga: devolve os jogos ou None."""
    import bot
    import coletor
    agora = agora or datetime.now(timezone.utc)
    hoje = dia_da_cota(agora)
    est = {"cota_lida": False}

    def cobrir(nome, sport_key, esporte, inicios):
        ini = [datetime.fromisoformat(i.replace("Z", "+00:00")) for i in inicios]
        perto = [i for i in ini if agora < i <= agora + timedelta(minutes=cfg.get("odds_api_cobre_min", 150))]
        if not cfg.get("api_key") or not perto or sport_key in coletor.SEM_ODDS_API:
            return None  # sem jogo antes da próxima busca: ela tenta de novo de graça
        if not est["cota_lida"]:
            bot.atualizar_cota(cfg, r)
            est["cota_lida"] = True
        uso = ler_uso(bot.BTTS_USO, hoje)
        parte = parte_do_dia(cfg, uso, hoje)
        if parte is None:
            return None
        try:
            cota = int(float(r.get("cota_restante")))
        except (TypeError, ValueError):
            return None
        mercs = MERCADOS[esporte][:max(0, min(parte - uso["usadas"], cota))]
        if not mercs:
            print(f"cobertura {nome}: créditos do dia já usados ({uso['usadas']}/{parte}), segue o método grátis", flush=True)
            return None
        z = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            d, resta, _ = bot._get(f"/sports/{sport_key}/odds", {
                "apiKey": cfg["api_key"], "bookmakers": "pinnacle", "markets": ",".join(mercs), "oddsFormat": "decimal",
                "commenceTimeFrom": z(agora), "commenceTimeTo": z(max(perto) + timedelta(minutes=30))})
        except Exception as e:  # sem a mensagem: ela pode trazer o endereço com a chave
            print(f"cobertura {nome}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            return None
        if resta is not None:
            r["cota_restante"] = resta
        if d:  # resposta vazia não é cobrada
            gastar(uso, len(mercs))
            bot.BTTS_USO.write_text(json.dumps(uso, ensure_ascii=False), encoding="utf-8")
        jogos = converter(d, agora)
        print(f"cobertura {nome}: Pinnacle recusou, {len(jogos)} jogo(s) pela The Odds API; créditos do pré-jogo hoje "
              f"{uso['usadas']}/{parte}, no mês restam {resta_verba(cfg, uso, hoje)}", flush=True)
        return jogos or None

    return cobrir
