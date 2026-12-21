"""Teste manual (workflow_dispatch): a The Odds API entrega a Pinnacle com jogo em andamento? Com que atraso? Gasta no máximo 5 créditos."""
import sys
import time
from datetime import datetime, timezone

import aovivo
import bot
import coletor
from analista import casar

MAX = 5
cfg, gasto, feitos = bot.carregar_config(), 0, 0
agora = lambda: datetime.now(timezone.utc)
lido = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
vivos = coletor._json(aovivo.KAMBI_LIVE).get("events", [])
ligas = []
for e in vivos:
    cam = "/".join(p.get("termKey", "") for p in e["event"].get("path", []))
    liga = next((n for c, n in aovivo.CAMINHOS.items() if cam == c or cam.endswith("/" + c.split("/", 1)[1])), None)
    if liga:
        ligas.append((liga, e))
print("jogos ao vivo das nossas ligas:", [(n, x["event"]["name"], (x.get("liveData") or {}).get("matchClock", {}).get("minute")) for n, x in ligas])
pin = aovivo.pinnacle_ao_vivo()
for liga, e in ligas:
    if gasto + 2 > MAX:
        break
    sk, ev = aovivo.SPORT.get(liga), e["event"]
    try:
        evs, _, _ = bot._get(f"/sports/{sk}/events", {"apiKey": cfg["api_key"]})
        x = next((v for v in evs if casar(ev["homeName"], [v["home_team"]], 0.6) and casar(ev["awayName"], [v["away_team"]], 0.6)), None)
        if not x:
            print(liga, ev["name"], "não está na lista da API")
            continue
        for volta in range(2 if gasto + 4 <= MAX else 1):
            t = agora()
            d, rest, usadas = bot._get(f"/sports/{sk}/events/{x['id']}/odds", {"apiKey": cfg["api_key"], "bookmakers": "pinnacle,unibet_uk,betfair_ex_eu",
                                                                           "markets": "totals,h2h", "oddsFormat": "decimal"})
            gasto += 2
            print(f"\n{ev['name']} {t:%H:%M:%S} | placar {e['liveData'].get('score', {}).get('home')}x{e['liveData'].get('score', {}).get('away')} | restantes {rest}")
            for b in d.get("bookmakers", []):
                for m in b["markets"]:
                    print("  ", b["key"], m["key"], f"atraso {(t - lido(m['last_update'])).total_seconds():.0f} s", [(o["name"], o.get("point"), o["price"]) for o in m["outcomes"]])
            if not d.get("bookmakers"):
                print("   nenhuma casa com odds")
            print("   Kambi agora:", aovivo.kambi_totais_ao_vivo(ev["id"])["gols"])
            k = next((k for k in pin if casar(ev["homeName"], [k[0]], 0.6) and casar(ev["awayName"], [k[1]], 0.6)), None)
            print("   Pinnacle de hoje (site):", k and (pin[k]["idade"], pin[k]["gols"]))
            if volta == 0 and gasto + 2 <= MAX:
                time.sleep(75)
    except Exception as ex:  # nunca mostra a URL (tem a chave)
        print(liga, ev["name"], "falhou:", type(ex).__name__, getattr(ex, "code", ""))
print("créditos pedidos:", gasto)
