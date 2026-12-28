"""Teste manual (pedido do usuário, 28/12/2026): com o jogo rolando, a The Odds API traz a linha do canto limite (escanteios até agora + 0,5) e no mesmo
passo da Unibet? Só mostra no log. Lê o relógio na Unibet uma vez por minuto e só gasta crédito dos 82 aos 89'. A 1ª foto custa 2 créditos (todas as
casas de 2 regiões); as outras, 1 (até 10 casas das que tinham escanteios). Sem casa nenhuma em 3 fotos, para. Teto: MAX_CREDITOS.
Uso: python medir_cantos_vivo_api.py [chave da liga]"""
import sys
import time
from datetime import datetime, timezone

import aovivo
import bot
import coletor
from medir_escanteios_api import MERCADO, linhas
from medir_futebol_api import do_jogo, hora

MAX_CREDITOS = 12
JANELA = range(82, 90)
ESPERA_MAX = 35 * 60


def alvo(eventos):
    """O jogo do 2º tempo mais adiantado que ainda não passou da janela."""
    r = [(e["liveData"]["matchClock"].get("minute") or 0, e) for e in eventos if ((e.get("liveData") or {}).get("matchClock") or {}).get("periodId") == "SECOND_HALF"]
    return max((x for x in r if x[0] < JANELA[-1]), key=lambda x: x[0], default=(0, None))


def cantos(e):
    f = ((e["liveData"].get("statistics") or {}).get("football") or {})
    v = [(f.get(k) or {}).get("corners") for k in ("home", "away")]
    return None if None in v else sum(v)


def main():
    sk, cfg = sys.argv[1], bot.carregar_config()
    kpath = next(x for x in coletor.LIGAS if x[3] == sk)[2]
    lista = lambda: coletor._json(f"{coletor.KAMBI}/listView/{kpath}.json?lang=en_GB&market=GB")["events"]
    ini, gasto, vazias, casas, ea, eid = time.monotonic(), 0, 0, None, None, None
    fotos, com_linha, iguais = 0, {}, {}
    while time.monotonic() - ini < ESPERA_MAX and gasto + 2 <= MAX_CREDITOS and vazias < 3:
        volta = time.monotonic()
        try:
            ev = lista()
            m, e = alvo([x for x in ev if eid in (None, x["event"]["id"])])
        except Exception as x:
            raise SystemExit(f"Unibet: {type(x).__name__} {getattr(x, 'code', '')}: teste encerrado") from None
        if not e:
            print("nenhum jogo no 2º tempo antes dos 89': fim", flush=True)
            break
        if eid is None:
            eid = e["event"]["id"]
            print("jogo:", e["event"]["name"], "minuto", m, flush=True)
        if m in JANELA:
            try:
                if ea is None:
                    ea = do_jogo(bot._get(f"/sports/{sk}/events", {"apiKey": cfg["api_key"]})[0], e["event"])
                    if not ea:
                        raise SystemExit("jogo fora da The Odds API: nada foi gasto")
                quais = {"bookmakers": ",".join(casas)} if casas else {"regions": "uk,eu"}
                d, resta, _ = bot._get(f"/sports/{sk}/events/{ea['id']}/odds", {"apiKey": cfg["api_key"], "markets": MERCADO, "oddsFormat": "decimal", **quais})
            except Exception as x:  # nunca a mensagem inteira: o endereço leva a chave
                raise SystemExit(f"The Odds API: {type(x).__name__} {getattr(x, 'code', '')}") from None
            achou = {b["key"]: mk for b in d.get("bookmakers", []) for mk in b.get("markets", []) if mk["key"] == MERCADO}
            gasto += (1 if casas else 2) if achou else 0
            fotos, vazias, agora = fotos + 1, 0 if achou else vazias + 1, datetime.now(timezone.utc)
            try:
                uni = aovivo._kambi_totais_ao_vivo(eid)["escanteios"]
            except Exception as x:
                raise SystemExit(f"Unibet: {type(x).__name__} {getattr(x, 'code', '')}: teste encerrado") from None
            n = cantos(e)
            lim = None if n is None else n + .5
            u = (uni.get(lim) or {}).get("Over")
            print(f"\n{agora:%H:%M:%S} {m}' cantos {n} | canto limite: over {lim} | Unibet direta {u} | {len(achou)} casa(s) | créditos {resta}", flush=True)
            for casa, mk in achou.items():
                o = (linhas(mk).get(lim) or {}).get("Over")
                com_linha[casa] = com_linha.get(casa, 0) + (o is not None)
                iguais[casa] = iguais.get(casa, 0) + (o is not None and o == u)
                print(f"   {casa:18} {o} | linhas {sorted(linhas(mk))} | diz ter {(agora - hora(mk['last_update'])).total_seconds():.0f} s", flush=True)
            casas = casas or (list(dict.fromkeys([c for c in achou if c.startswith("unibet") or c == "pinnacle"] + list(achou)))[:10] or None)
        time.sleep(max(0, 60 - (time.monotonic() - volta)))
    print(f"\nRESUMO: {fotos} foto(s), até {gasto} créditos | fotos com a linha do canto limite: {com_linha} | iguais à Unibet: {iguais} | direto:",
          {k: (v["ok"], v["recusas"]) for k, v in coletor._SAUDE.items()}, flush=True)


if __name__ == "__main__":
    main()
