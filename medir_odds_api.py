"""Teste manual: a Unibet que vem na The Odds API está atualizada ao vivo? Compara com a Unibet direta. Só mostra no log; o radar não usa.

Cada foto custa 2 créditos (total e handicap da NBA, até 10 casas pelo mesmo preço). A Unibet direta é lida a cada 10 s, até 3 jogos por
consulta, para achar há quanto tempo a odd da API era a de verdade. Uso: python medir_odds_api.py [fotos]"""
import sys
import time
from datetime import datetime, timezone

import bot
import coletor
from analista import casar

CASAS = ["pinnacle", "unibet_uk", "unibet_nl", "unibet_se", "betfair_ex_uk", "marathonbet", "williamhill", "betsson", "leovegas", "coolbet"]
ESPACO = 60  # segundos entre fotos


def direta(jogos):
    """{id do jogo: {("totals", linha): (over, under), ("spreads", linha do mandante): (casa, fora)}} agora."""
    ids = ",".join(str(e["event"]["id"]) for e in jogos)
    d = coletor._json(f"{coletor.KAMBI}/betoffer/event/{ids}.json?lang=en_GB&market=GB&type=1,6")
    out = {e["event"]["id"]: {} for e in jogos}
    for b in d.get("betOffers", []):
        rot = b["criterion"]["label"]
        m = {"Total Points - Including Overtime": ("totals", "OT_OVER", "OT_UNDER"), "Point Spread - Including Overtime": ("spreads", "OT_ONE", "OT_TWO")}.get(rot)
        o = {x.get("type"): x for x in b.get("outcomes", []) if x.get("status", "OPEN") == "OPEN" and x.get("odds")}
        if m and not b.get("suspended") and m[1] in o and m[2] in o:
            out[b["eventId"]][(m[0], o[m[1]]["line"] / 1000)] = (o[m[1]]["odds"] / 1000, o[m[2]]["odds"] / 1000)
    return out


def da_api(e, casa_api):
    """{casa de aposta: ({mercado e linha: odds}, idade em segundos)} de um jogo da API, no formato de direta()."""
    r, agora = {}, datetime.now(timezone.utc)
    for b in e.get("bookmakers", []):
        x, idade = {}, None
        for mk in b.get("markets", []):
            o = {y["name"]: y for y in mk["outcomes"]}
            a, z = ("Over", "Under") if mk["key"] == "totals" else (e["home_team"], e["away_team"])
            if a in o and z in o:
                x[(mk["key"], float(o[a]["point"]))] = (o[a]["price"], o[z]["price"])
                idade = (agora - datetime.fromisoformat(mk["last_update"].replace("Z", "+00:00"))).total_seconds()
        r[b["key"]] = (x, idade)
    return r


def principal(linhas, mercado):
    """Linha mais equilibrada do mercado, ou None"""
    return min(((l, *o) for (m, l), o in linhas.items() if m == mercado), key=lambda x: abs(x[1] - x[2]), default=None)


def acompanha(casas, antes, jogo, da_casa, agora):
    """Pedido de 28/12/2026: cada casa acompanha o jogo? casas[casa] = [trocas de foto, a casa mudou, a Unibet mudou, as duas, linhas comparadas, soma da
    distância em pontos até a linha da Unibet direta no mesmo instante, pior distância]"""
    for m in ("totals", "spreads"):
        u = principal(agora, m)
        for k, (x, _) in da_casa.items():
            v = principal(x, m)
            if not u or not v:
                continue
            c, q = casas.setdefault(k, [0, 0, 0, 0, 0, 0.0, 0.0]), (jogo, m, k)
            if q in antes:
                a, b = antes[q][0] != v, antes[q][1] != u
                c[0], c[1], c[2], c[3] = c[0] + 1, c[1] + a, c[2] + b, c[3] + (a and b)
            antes[q] = (v, u)
            d = abs(v[0] - u[0])
            c[4], c[5], c[6] = c[4] + 1, c[5] + d, max(c[6], d)


def main():
    fotos, cfg = int(sys.argv[1]) if len(sys.argv) > 1 else 5, bot.carregar_config()
    if not cfg.get("api_key"):
        raise SystemExit("sem a chave da The Odds API")
    ev = coletor._json(f"{coletor.KAMBI}/listView/basketball/nba/all/all/in-play.json?lang=en_GB&market=GB")["events"]
    minuto = lambda e: ((e.get("liveData") or {}).get("matchClock") or {}).get("minute", 0)
    ev = sorted((e for e in ev if minuto(e) < 42), key=minuto)[:3]
    if not ev:
        raise SystemExit("nenhum jogo da NBA ao vivo com tempo pela frente")
    print("jogos:", [(e["event"]["name"], minuto(e)) for e in ev], flush=True)
    casas, antes = {}, {}
    hist, ini, prox, feitas, iguais = [], time.monotonic(), 20.0, 0, {}  # 20 s de histórico antes da 1ª foto
    while feitas < fotos:
        t = time.monotonic() - ini
        try:
            hist.append((t, direta(ev)))
        except Exception as e:
            print(f"direta: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
            if getattr(e, "code", None) in coletor.RECUSAS:
                raise SystemExit("a Unibet recusou: teste encerrado") from None
        if t >= prox and hist:
            prox, feitas = prox + ESPACO, feitas + 1
            try:
                d, resta, _ = bot._get("/sports/basketball_nba/odds", {"apiKey": cfg["api_key"], "bookmakers": ",".join(CASAS), "markets": "totals,spreads", "oddsFormat": "decimal",
                                                                      "commenceTimeTo": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
            except Exception as e:  # nunca a mensagem inteira: o endereço leva a chave
                raise SystemExit(f"The Odds API: {type(e).__name__} {getattr(e, 'code', '')}") from None
            print(f"\nFOTO {feitas} aos {t:.0f} s, créditos restantes {resta}, {len(d)} jogo(s)", flush=True)
            for e in ev:
                i, c, f = e["event"]["id"], e["event"]["homeName"], e["event"]["awayName"]
                j = next((x for x in d if casar(c, [x["home_team"]], 0.6) and casar(f, [x["away_team"]], 0.6)), None)
                if not j:
                    print(f"  {c}: fora da resposta", flush=True)
                    continue
                agora = hist[-1][1][i]
                acompanha(casas, antes, i, da_api(j, c), agora)
                print(f"  {c} x {f} | direta: {len(agora)} linhas", flush=True)
                for k, (x, idade) in da_api(j, c).items():
                    marca = []
                    for m, odds in x.items():
                        quando = next((t - th for th, h in reversed(hist) if h[i].get(m) == odds), None)
                        marca.append(f"{m[0]} {m[1]:+g} {odds} " + (f"direta agora {agora.get(m)}, igual há {quando:.0f} s" if quando is not None else f"direta agora {agora.get(m)}, nunca igual"))
                        if k.startswith("unibet"):
                            n = iguais.setdefault(k, [0, 0, 0, 0])
                            n[0] += 1
                            n[1] += agora.get(m) == odds
                            n[2] += quando is not None
                            n[3] += m in agora
                    if k in ("pinnacle",) or k.startswith("unibet"):
                        print(f"    {k}: idade {idade if idade is None else round(idade)} s | " + " | ".join(marca or ["sem linha"]), flush=True)
                print("    outras casas:", {k: (len(x), idade and round(idade)) for k, (x, idade) in da_api(j, c).items() if k != "pinnacle" and not k.startswith("unibet")}, flush=True)
        time.sleep(10)
    for k, c in sorted(casas.items(), key=lambda x: -x[1][3]):
        print(f"CASA {k:14} trocas {c[0]}, ela mudou {c[1]}, Unibet mudou {c[2]}, juntas {c[3]} | distância da linha: média {c[5] / c[4]:.1f}, pior {c[6]:.1f} pontos em {c[4]}", flush=True)
    print("\nRESUMO", {k: dict(zip(("linhas", "igual agora", "igual em algum momento", "linha existe na direta"), v)) for k, v in iguais.items()}, "| direta:", coletor._SAUDE.get("Unibet (Kambi)"), flush=True)


if __name__ == "__main__":
    main()
