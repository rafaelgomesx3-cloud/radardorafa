"""Teste manual (pedido do usuário, 28/12/2026): o API-Football traz gols e escanteios AO VIVO, com odd e tempo parecidos com os da Unibet? Só mostra no log.
1 pedido por foto (as odds ao vivo da liga vêm juntas) + 2 de abertura; no plano grátis são 100 por dia. Para se a Unibet ou a API recusar.
Uso: python medir_api_football.py <id da liga no API-Football> <chave da liga no radar> <fotos> <segundos>"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import aovivo
import coletor

API = "https://v3.football.api-sports.io"
TETO = 60


def ler(rota, **p):
    req = urllib.request.Request(f"{API}/{rota}?{urllib.parse.urlencode(p)}", headers={"x-apisports-key": os.environ["API_FOOTBALL_KEY"].strip()})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d, resta = json.load(r), r.headers.get("x-ratelimit-requests-remaining")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"API-Football {rota}: HTTP {e.code}") from None
    if d.get("errors"):
        raise SystemExit(f"API-Football {rota}: {d['errors']}")
    return d.get("response") or [], resta


def tabela(mercado):
    """{linha: {"Over": odd, "Under": odd}} só do que está aberto"""
    out = {}
    for v in mercado.get("values") or []:
        try:
            if not v.get("suspended") and v.get("value") in ("Over", "Under"):
                out.setdefault(float(v["handicap"]), {})[v["value"]] = float(v["odd"])
        except (TypeError, ValueError, KeyError):
            pass
    return out


def main():
    liga, sk, fotos, cada = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    kpath = next(x for x in coletor.LIGAS if x[3] == sk)[2]
    todos, resta = ler("fixtures", live="all")      # só aceita "all" ou duas ligas ou mais
    vivos = [j for j in todos if str(j["league"]["id"]) == liga]
    print(len(todos), "jogos ao vivo no mundo", flush=True)
    print("ao vivo:", [(j["fixture"]["id"], j["teams"]["home"]["name"], j["teams"]["away"]["name"], j["fixture"]["status"].get("elapsed")) for j in vivos], "| restam", resta, flush=True)
    if not vivos:
        return
    alvo, usados, antes, c = vivos[0], 1, None, {"fotos": 0, "sem odds": 0, "gols iguais à Unibet": 0, "escanteios iguais": 0, "Unibet mudou": 0, "API mudou": 0, "juntas": 0}
    for n in range(fotos):
        if usados >= TETO:
            break
        t = time.monotonic()
        d, resta = ler("odds/live", fixture=alvo["fixture"]["id"])
        usados += 1
        try:
            ev = [e for e in coletor._json(f"{coletor.KAMBI}/listView/{kpath}.json?lang=en_GB&market=GB")["events"] if (e.get("liveData") or {}).get("matchClock")]
            from medir_futebol_api import do_jogo
            e = next((e for e in ev if do_jogo([{"home_team": alvo["teams"]["home"]["name"], "away_team": alvo["teams"]["away"]["name"]}], e["event"])), None)
            uni = aovivo._kambi_totais_ao_vivo(e["event"]["id"]) if e else {}
        except Exception as x:
            raise SystemExit(f"Unibet: {type(x).__name__} {getattr(x, 'code', '')}: teste encerrado") from None
        if not e:
            print("o jogo saiu da lista ao vivo: fim", flush=True)
            break
        c["fotos"] += 1
        x = d[0] if d else {}
        mk = {m["name"]: tabela(m) for m in x.get("odds") or []}
        if n == 0:
            print("mercados:", sorted(mk), flush=True)
        if not mk:
            c["sem odds"] += 1
        gols = next((v for k, v in mk.items() if k in ("Over/Under Line", "Match Goals", "Over/Under") and v), {})
        cantos = {k: v for k, v in mk.items() if "corner" in k.lower() and v}
        agora = {l: o for m in cantos.values() for l, o in m.items() if len(o) == 2}
        c["gols iguais à Unibet"] += any(abs(o.get("Over", 0) - (uni["gols"].get(l) or {}).get("Over", 9)) < .06 for l, o in gols.items())
        c["escanteios iguais"] += any(abs(o["Over"] - (uni["escanteios"].get(l) or {}).get("Over", 9)) < .06 for l, o in agora.items())
        par = (json.dumps([gols, cantos], sort_keys=True), json.dumps([uni["gols"], uni["escanteios"]], sort_keys=True))
        if antes:
            a, b = par[0] != antes[0], par[1] != antes[1]
            c["API mudou"], c["Unibet mudou"], c["juntas"] = c["API mudou"] + a, c["Unibet mudou"] + b, c["juntas"] + (a and b)
        antes = par
        r = e["liveData"]["matchClock"]
        print(f"\n{datetime.now(timezone.utc):%H:%M:%S} Unibet {r.get('minute')}' | API {(x.get('fixture') or {}).get('status')} {x.get('status')} atualizada {x.get('update')} | restam {resta}", flush=True)
        print("   gols       API", gols, "| Unibet", uni["gols"], flush=True)
        print("   escanteios API", cantos, "| Unibet", uni["escanteios"], "| 1T", uni["escanteios_1t"], flush=True)
        time.sleep(max(0, cada - (time.monotonic() - t)))
    print("\nRESUMO:", c, "| pedidos usados", usados, "| direto", {k: (v["ok"], v["recusas"]) for k, v in coletor._SAUDE.items()})


if __name__ == "__main__":
    main()
