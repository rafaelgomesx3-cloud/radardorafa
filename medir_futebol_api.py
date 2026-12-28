"""Teste manual: no futebol, a Pinnacle da The Odds API acompanha o jogo ou fica parada com horário novo? Só mostra no log.

Cada foto custa 2 créditos: a LIGA (total de gols; o mesmo crédito traz os jogos ao vivo e os que não começaram) e UM jogo ao vivo (linhas
alternativas). Ao lado, a Pinnacle direta (cópia grátis, com a idade real) e a Unibet direta.
Uso: python medir_futebol_api.py [chave da liga] [fotos] [segundos entre elas]"""
import sys
import time
from datetime import datetime, timedelta, timezone

import aovivo
import bot
import coletor
from analista import casar
from medir_pinnacle_api import meio, pares


def hora(txt):
    return datetime.fromisoformat(txt.replace("Z", "+00:00"))


def escolher(eventos, agora):
    """Até 2 jogos ao vivo (os que têm mais tempo pela frente) e 1 que ainda não começou."""
    ev = sorted((e["event"] for e in eventos), key=lambda e: e["start"])
    vivos = [e for e in ev if timedelta(0) <= agora - hora(e["start"]) < timedelta(minutes=100)][-2:]
    return vivos, [e for e in ev if hora(e["start"]) > agora][:1]


def unibet(jogos):
    """{id: {linha de gols: (over, under)}} agora, numa consulta só."""
    d = coletor._json(f"{coletor.KAMBI}/betoffer/event/{','.join(str(e['id']) for e in jogos)}.json?lang=en_GB&market=GB&type=6")
    out = {e["id"]: {} for e in jogos}
    for b in d.get("betOffers", []):
        o = {x.get("type"): x for x in b.get("outcomes", []) if x.get("status", "OPEN") == "OPEN" and x.get("odds")}
        if b["criterion"]["label"] == "Total Goals" and not b.get("suspended") and "OT_OVER" in o and "OT_UNDER" in o:
            out[b["eventId"]][o["OT_OVER"]["line"] / 1000] = (o["OT_OVER"]["odds"] / 1000, o["OT_UNDER"]["odds"] / 1000)
    return out


def do_jogo(d, ev, casa=lambda x: x["home_team"], fora=lambda x: x["away_team"]):
    return next((x for x in d if casar(ev["homeName"], [casa(x)], 0.6) and casar(ev["awayName"], [fora(x)], 0.6)), None)


def par(linhas):
    return {l: (o["over"], o["under"]) for l, o in linhas.items() if "over" in o and "under" in o}


def main():
    sk, fotos, cada, cfg = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), bot.carregar_config()
    _, pin_id, kpath, _, _ = next(x for x in coletor.LIGAS if x[3] == sk)
    get = lambda rota, **p: bot._get(rota, {"apiKey": cfg["api_key"], **p})
    lista = lambda: coletor._json(f"{coletor.KAMBI}/listView/{kpath}.json?lang=en_GB&market=GB")["events"]
    vivos, pre = escolher(lista(), datetime.now(timezone.utc))
    if not vivos:
        raise SystemExit("nenhum jogo ao vivo nesta liga: nada foi gasto")
    alvo = vivos[-1]
    ea = do_jogo(get(f"/sports/{sk}/events")[0], alvo)
    print("ao vivo:", [e["name"] for e in vivos], "| pré-jogo:", [e["name"] for e in pre], "| por jogo:", alvo["name"], "" if ea else "(fora da API)", flush=True)
    ini, antes, conta = time.monotonic(), {}, {}
    for n in range(fotos):
        time.sleep(max(0, ini + n * cada - time.monotonic()))
        try:
            uni = unibet(vivos + pre)
            placar = {e["event"]["id"]: e.get("liveData") or {} for e in lista()}
        except Exception as e:
            print(f"Unibet: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            if getattr(e, "code", None) in coletor.RECUSAS:
                raise SystemExit("a Unibet recusou: teste encerrado") from None
            continue
        dv, dp = {}, {}
        try:
            dv = aovivo.pinnacle_ao_vivo()
            dp = coletor.pinnacle(pin_id) if pre and n % 5 == 0 else {}  # pré-jogo direto: só de vez em quando, para não pesar na fonte
        except Exception as e:
            print(f"Pinnacle direta: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        liga, jogo = [], None
        try:
            liga, resta, _ = get(f"/sports/{sk}/odds", bookmakers="pinnacle", markets="totals", oddsFormat="decimal")
            if ea:
                jogo, resta, _ = get(f"/sports/{sk}/events/{ea['id']}/odds", bookmakers="pinnacle", markets="alternate_totals", oddsFormat="decimal")
        except Exception as e:  # nunca a mensagem inteira: o endereço leva a chave
            raise SystemExit(f"The Odds API: {type(e).__name__} {getattr(e, 'code', '')}") from None
        agora = datetime.now(timezone.utc)
        print(f"\n{agora:%H:%M:%S} FOTO {n + 1}, créditos {resta}", flush=True)
        for ev in vivos + pre:
            fase, p = "vivo" if ev in vivos else "pré", placar.get(ev["id"], {})
            c, s = p.get("matchClock") or {}, p.get("score") or {}
            print(f" [{fase}] {ev['name']} min {c.get('minute')} {s.get('home')}x{s.get('away')} {'' if c.get('running') else 'parado'}", flush=True)
            print(f"   Unibet direta    {meio(uni[ev['id']])}", flush=True)
            if fase == "vivo":
                k = next((v for k, v in dv.items() if casar(ev["homeName"], [k[0]], 0.6) and casar(ev["awayName"], [k[1]], 0.6)), None)
                if k:
                    print(f"   Pinnacle direta  {meio(par(k['gols']))} | tem {k['idade']} s", flush=True)
            else:
                k = do_jogo(list(dp.values()), ev, lambda x: x["casa"], lambda x: x["fora"])
                if k:
                    print(f"   Pinnacle direta  {meio(par(k.get('totals') or k.get('gols') or {}))}", flush=True)
            for nome, d in (("API por liga", do_jogo(liga, ev)), ("API por jogo", jogo if ev is alvo else None)):
                mk = next((m for b in (d or {}).get("bookmakers", []) for m in b.get("markets", [])), None)
                if not mk:
                    if nome == "API por liga" or ev is alvo:
                        print(f"   {nome}: sem preço", flush=True)
                    continue
                v, k = pares(mk, "Over", "Under"), (fase, nome, ev["id"])
                t = conta.setdefault((fase, nome), [0, 0])
                igual = antes.get(k) == v
                if k in antes:
                    t[0] += 1
                    t[1] += igual
                print(f"   {nome}     {meio(v)} ({len(v)} linhas) | diz ter {(agora - hora(mk['last_update'])).total_seconds():.0f} s | {'1ª' if k not in antes else 'IGUAL à anterior' if igual else 'mudou'}", flush=True)
                antes[k] = v
    print("\nRESUMO, trocas de foto e quantas vieram iguais:", {" ".join(k): f"{v[1]} de {v[0]} iguais" for k, v in conta.items()},
          "| direto:", {k: (v["ok"], v["recusas"]) for k, v in coletor._SAUDE.items()}, flush=True)


if __name__ == "__main__":
    main()
