"""Quanto a ESPN demora para mostrar um lance: lê a ficha de UM jogo a cada 30 s e anota a hora de cada leitura (27/12/2026).

Uso (só no GitHub, workflow teste_atraso.yml): python medir_atraso.py "Manchester United" 2026-12-27T16:30:00Z
O PC lê a SportsAPI no mesmo ritmo; depois se compara quem mostrou primeiro. Se a ESPN recusar, vale o método do monitor
(pedido do usuário): espn.py descansa 10, 20, 40 e até 60 min e uma consulta só decide se volta. Não grava nada em dados/ e não mexe no monitor."""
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


def ler(url):
    """Uma leitura nova da ESPN; None = falha, recusa ou descanso (a proteção é a do monitor, em espn.py)."""
    espn._COPIA.pop(url, None)
    try:
        corpo = analista._get(url)
    except Exception as e:
        if not isinstance(e, coletor.EmDescanso):  # em descanso nada é pedido: não repete a linha a cada 30 s
            print(f"{datetime.now(coletor.TZ_BR):%H:%M:%S} falha: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        return None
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


def avisar(titulo, texto):
    import aviso_dono
    aviso_dono.enviar(f"Teste do atraso: {titulo}", texto)


def main(time_casa, inicio, dormir=time.sleep):
    if espn.PC[0]:
        raise SystemExit("só no GitHub: este PC tem limite próprio")
    ini = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    dia = None
    while not dia and time.time() < ini.timestamp() + DURACAO:
        dia = ler(f"{API}scoreboard?dates={ini.astimezone(timezone.utc):%Y%m%d}")
        if not dia:
            dormir(60)
    dia = dia or {"events": []}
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
        try:
            espn.avisar(avisar)  # e-mail ao dono quando bloqueia ou volta, como no monitor
        except Exception as e:
            print(f"aviso: {type(e).__name__}", flush=True)
        dormir(max(1, PASSO - (time.time() - t0)))
    print(f"fim: {n} leituras, {espn._contas()}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
