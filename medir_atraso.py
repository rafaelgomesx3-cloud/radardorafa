"""Quanto a ESPN demora para mostrar um lance: lê a ficha de UM jogo a cada 30 s e anota a hora de cada leitura (27/12/2026).

Uso (só no GitHub, workflow teste_atraso.yml): python medir_atraso.py "Manchester United" 2026-12-27T16:30:00Z
O PC lê a SportsAPI no mesmo ritmo; depois se compara quem mostrou primeiro. Na 1ª recusa da ESPN o teste acaba (pedido do
usuário) e o jogo seguinte nem começa. Não grava nada em dados/ e não mexe no monitor."""
import json
import sys
import time
from datetime import datetime, timezone

import analista
import coletor
import espn

API = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/"
PASSO, DURACAO, ARQ = 30, 150 * 60, "atraso_espn.jsonl"
CAMPOS = ("totalShots", "shotsOnTarget", "wonCorners", "possessionPct")


class Recusa(Exception):
    pass


def ler(url):
    """Uma leitura nova da ESPN; None = falha de rede. Qualquer recusa ou descanso acaba com o teste."""
    espn._COPIA.pop(url, None)
    try:
        corpo = analista._get(url)
    except Exception as e:
        if espn._contas()["recusas"] or isinstance(e, coletor.EmDescanso) or getattr(e, "code", None) in espn.RECUSAS:
            raise Recusa(f"{type(e).__name__} {getattr(e, 'code', '')}") from e
        print(f"falha: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        return None
    if espn._contas()["recusas"]:
        raise Recusa("recusa contada")
    return json.loads(corpo)


def resumo(d, t0, t1):
    comp = d["header"]["competitions"][0]
    lados = {c["team"]["id"]: ("c" if c["homeAway"] == "home" else "f", c.get("score")) for c in comp["competitors"]}
    st = {}
    for t in d.get("boxscore", {}).get("teams", []):
        v = {x["name"]: x.get("displayValue") for x in t.get("statistics", [])}
        st[lados[t["team"]["id"]][0]] = {k: v.get(k) for k in CAMPOS}
    return {"pedido": t0, "chegou": t1, "estado": comp["status"]["type"].get("state"), "relogio": comp["status"].get("displayClock"),
            "acabou": comp["status"]["type"].get("completed") is True, "placar": {a: b for a, b in lados.values()}, "stats": st,
            "narracao": [{"min": (c.get("time") or {}).get("displayValue"), "texto": (c.get("text") or "")[:90], "hora": (c.get("play") or {}).get("wallclock")}
                         for c in (d.get("commentary") or [])[-6:]]}


def main(time_casa, inicio, dormir=time.sleep):
    if espn.PC[0]:
        raise SystemExit("só no GitHub: este PC tem limite próprio")
    ini = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    dia = ler(f"{API}scoreboard?dates={ini.astimezone(timezone.utc):%Y%m%d}") or {"events": []}
    eid = next((e["id"] for e in dia["events"] if any(c["homeAway"] == "home" and c["team"]["displayName"] == time_casa for c in e["competitions"][0]["competitors"])), None)
    if not eid:
        raise SystemExit(f"jogo não achado: {time_casa}")
    print(f"{time_casa}: jogo {eid}, espero até 2 min antes de {inicio}", flush=True)
    dormir(max(0, ini.timestamp() - 120 - time.time()))
    url, ant, n = f"{API}summary?event={eid}", None, 0
    while time.time() < ini.timestamp() + DURACAO:
        t0 = time.time()
        d = ler(url)
        if d:
            r = resumo(d, t0, time.time())
            n += 1
            with open(ARQ, "a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            if (r["placar"], r["stats"]) != ant:
                ant = (r["placar"], r["stats"])
                print(f"{datetime.now(coletor.TZ_BR):%H:%M:%S} {r['relogio']} {r['placar']} {r['stats']}", flush=True)
            if r["acabou"]:
                break
        dormir(max(1, PASSO - (time.time() - t0)))
    print(f"fim: {n} leituras, {espn._contas()}", flush=True)


if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2])
    except Recusa as e:
        print(f"TESTE SUSPENSO: a ESPN recusou ({e})", flush=True)
        try:
            import aviso_dono
            aviso_dono.enviar("Teste do atraso suspenso", "A ESPN recusou uma consulta e o teste parou na hora. O monitor segue com a proteção dele.")
        except Exception as ex:
            print(f"aviso: {type(ex).__name__}", flush=True)
        raise SystemExit(1) from None
