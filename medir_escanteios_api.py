"""Teste manual (pedido do usuário, 28/12/2026): a The Odds API traz escanteios ANTES do jogo? Em quais ligas e casas? Só mostra no log.

Cada jogo custa até 2 créditos (1 mercado x 2 regiões, casas europeias e inglesas); resposta vazia não cobra. Para em MAX_CREDITOS.
Não consulta a Unibet nem a Pinnacle direto. Uso: python medir_escanteios_api.py"""
import urllib.error
from datetime import datetime, timedelta, timezone

import bot

MERCADO = "alternate_totals_corners"
MAX_CREDITOS = 12
# liga -> quantos jogos olhar (os próximos, até 72 h)
LIGAS = (("soccer_portugal_primeira_liga", 1), ("soccer_epl", 2), ("soccer_efl_champ", 1), ("soccer_belgium_first_div", 1), ("soccer_spl", 1),
         ("soccer_turkey_super_league", 1), ("soccer_spain_la_liga", 1), ("soccer_italy_serie_a", 1))


def linhas(mk):
    """{linha: {"Over": odd, "Under": odd}}"""
    out = {}
    for o in mk.get("outcomes", []):
        if o.get("point") is not None:
            out.setdefault(o["point"], {})[o["name"]] = o["price"]
    return out


def main():
    cfg, agora, gasto, vistos = bot.carregar_config(), datetime.now(timezone.utc), 0, 0
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    for liga, n in LIGAS:
        try:
            jogos = bot._get(f"/sports/{liga}/events", {"apiKey": cfg["api_key"], "commenceTimeFrom": iso(agora), "commenceTimeTo": iso(agora + timedelta(hours=72))})[0]  # não gasta crédito
        except urllib.error.HTTPError as e:
            print(liga, "lista de jogos: HTTP", e.code, flush=True)
            continue
        print(f"{liga}: {len(jogos)} jogo(s) em 72 h", flush=True)
        for j in sorted(jogos, key=lambda x: x["commence_time"])[:n]:
            if gasto + 2 > MAX_CREDITOS:
                return print(f"teto de {MAX_CREDITOS} créditos: parou")
            try:
                d, resta, usada = bot._get(f"/sports/{liga}/events/{j['id']}/odds", {"apiKey": cfg["api_key"], "regions": "uk,eu", "markets": MERCADO, "oddsFormat": "decimal"})
            except urllib.error.HTTPError as e:
                print("  ", j["home_team"], "x", j["away_team"], "HTTP", e.code, flush=True)
                continue
            casas = [(b["key"], mk) for b in d.get("bookmakers", []) for mk in b.get("markets", []) if mk["key"] == MERCADO]
            gasto += 2 if casas else 0
            vistos += 1
            print(f"  {j['commence_time']} {j['home_team']} x {j['away_team']}: {len(casas)} casa(s) com escanteios | créditos restantes {resta}", flush=True)
            for casa, mk in casas:
                par = {p: v for p, v in linhas(mk).items() if len(v) == 2}
                meio = min(par, key=lambda p: abs(par[p]["Over"] - par[p]["Under"])) if par else None
                print(f"     {casa:18} {len(par)} linha(s) com os dois lados, principal {meio} {par.get(meio)} | atualizada {mk.get('last_update')}", flush=True)
    print(f"fim: {vistos} jogo(s), até {gasto} créditos")


if __name__ == "__main__":
    main()
