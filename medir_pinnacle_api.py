"""Teste manual: o preço da Pinnacle que vem na The Odds API AO VIVO é o de agora, ou fica parado com horário novo? Só mostra no log.

A cada foto (3 créditos): a consulta por LIGA (total e handicap, 2) e a consulta por JOGO (linhas alternativas de total, 1). Ao lado, a
Pinnacle direta (cópia grátis, com a idade informada pela Cloudflare) e a Unibet direta. Uso: python medir_pinnacle_api.py [fotos] [segundos entre elas]"""
import sys
import time
from datetime import datetime, timezone

import aovivo_nba
import bot
import coletor
from analista import casar
from medir_odds_api import direta

LISTA = f"{coletor.KAMBI}/listView/basketball/nba/all/all/in-play.json?lang=en_GB&market=GB"


def meio(linhas):
    """[linha, odd, odd] mais equilibrada."""
    x = min(((l, *o) for l, o in linhas.items()), key=lambda y: abs(y[1] - y[2]), default=None)
    return x and [x[0], round(x[1], 2), round(x[2], 2)]


def pares(mercado, a, b):
    d = {}
    for o in mercado.get("outcomes", []):
        d.setdefault(float(o["point"]) * (-1 if o["name"] == b and mercado["key"] == "spreads" else 1), {})[o["name"]] = o["price"]
    return {l: (x[a], x[b]) for l, x in d.items() if a in x and b in x}


def ao_vivo():
    r = {}
    for e in coletor._json(LISTA)["events"]:
        c, p = (e.get("liveData") or {}).get("matchClock") or {}, (e.get("liveData") or {}).get("score") or {}
        if c.get("minute") is not None:
            r[e["event"]["id"]] = (e, c["minute"] + c.get("second", 0) / 60, f"{p.get('home')}x{p.get('away')}", "rolando" if c.get("running") else "parado")
    return r


def main():
    fotos, cada, cfg = int(sys.argv[1]), int(sys.argv[2]), bot.carregar_config()
    get = lambda rota, **p: bot._get(rota, {"apiKey": cfg["api_key"], **p})
    jogos = sorted((x for x in ao_vivo().values() if x[1] < 34), key=lambda x: x[1])[:3]
    if not jogos:
        raise SystemExit("nenhum jogo da NBA ao vivo com tempo pela frente")
    alvo = jogos[0][0]["event"]
    lista = get("/sports/basketball_nba/events")[0]
    acha = lambda d, ev: next((x for x in d if casar(ev["homeName"], [x["home_team"]], 0.6) and casar(ev["awayName"], [x["away_team"]], 0.6)), None)
    ea = acha(lista, alvo)
    print("jogos:", [(x[0]["event"]["name"], round(x[1])) for x in jogos], "| consulta por jogo em:", alvo["homeName"], "" if ea else "(fora da API)", flush=True)
    ini, antes, parou = time.monotonic(), {}, {}
    igual = lambda k, v: f"{'IGUAL à anterior' if antes.get(k) == v else 'mudou'}" if k in antes else "1ª"
    for n in range(fotos * 2):  # as leituras grátis são feitas também no meio do caminho
        falta = ini + n * cada / 2 - time.monotonic()
        time.sleep(max(0, falta))
        hora = f"{datetime.now(timezone.utc):%H:%M:%S}"
        try:
            agora, uni = ao_vivo(), direta([x[0] for x in jogos])
        except Exception as e:
            print(f"{hora} Unibet: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            if getattr(e, "code", None) in coletor.RECUSAS:
                raise SystemExit("a Unibet recusou: teste encerrado") from None
            continue
        try:
            pin = aovivo_nba.pinnacle_nba()
        except Exception as e:
            pin = {}
            print(f"{hora} Pinnacle direta: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        liga, jogo, resta = [], None, ""
        if n % 2 == 0:
            try:
                liga, resta, _ = get("/sports/basketball_nba/odds", bookmakers="pinnacle", markets="totals,spreads", oddsFormat="decimal", commenceTimeTo=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
                if ea:
                    jogo, resta, _ = get(f"/sports/basketball_nba/events/{ea['id']}/odds", bookmakers="pinnacle", markets="alternate_totals", oddsFormat="decimal")
            except Exception as e:  # nunca a mensagem inteira: o endereço leva a chave
                print(f"{hora} The Odds API: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
                if getattr(e, "code", None) in (401, 429):
                    raise SystemExit("cota ou chave recusada: teste encerrado") from None
        print(f"\n{hora} {'FOTO ' + str(n // 2 + 1) + ', créditos ' + str(resta) if n % 2 == 0 else '(só grátis)'}", flush=True)
        for x in jogos:
            ev = x[0]["event"]
            a = agora.get(ev["id"])
            u = {m: meio({l: o for (t, l), o in uni[ev["id"]].items() if t == m}) for m in ("totals", "spreads")}
            p = next((v for k, v in pin.items() if casar(ev["homeName"], [k[0]], 0.6) and casar(ev["awayName"], [k[1]], 0.6)), None)
            pp = p and {"totals": meio({l: (o["over"], o["under"]) for l, o in p["totals"].items() if len(o) == 2}), "spreads": meio({l: (o["home"], o["away"]) for l, o in p["spreads"].items() if len(o) == 2})}
            print(f" {ev['homeName'][:22]} {f'min {a[1]:.1f} {a[2]} {a[3]}' if a else 'encerrado'}", flush=True)
            print(f"   Unibet direta    total {u['totals']} hcp {u['spreads']}", flush=True)
            if pp:
                print(f"   Pinnacle direta  total {pp['totals']} hcp {pp['spreads']} | tem {aovivo_nba.IDADE_PIN.get('s')} s", flush=True)
            for nome, d in (("API por liga", acha(liga, ev)), ("API por jogo", jogo if ev is alvo else None)):
                for b in (d or {}).get("bookmakers", []):
                    for mk in b.get("markets", []):
                        par = ("Over", "Under") if "totals" in mk["key"] else (d["home_team"], d["away_team"])
                        v, k = pares(mk, *par), (nome, ev["id"], mk["key"])
                        idade = (datetime.now(timezone.utc) - datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00"))).total_seconds()
                        print(f"   {nome}     {mk['key']:16} {meio(v)} ({len(v)} linhas) | diz ter {idade:.0f} s | {igual(k, v)}", flush=True)
                        parou.setdefault((nome, mk["key"]), [0, 0])
                        if k in antes:
                            parou[(nome, mk["key"])][0] += 1
                            parou[(nome, mk["key"])][1] += antes[k] == v
                        antes[k] = v
                if n % 2 == 0 and not d and (nome == "API por liga" or ev is alvo):
                    print(f"   {nome}: jogo sem preço", flush=True)
    print("\nRESUMO, trocas de foto e quantas vieram iguais:", {" ".join(k): f"{v[1]} de {v[0]} iguais" for k, v in parou.items()}, "| direto:", {k: (v["ok"], v["recusas"]) for k, v in coletor._SAUDE.items()}, flush=True)


if __name__ == "__main__":
    main()
