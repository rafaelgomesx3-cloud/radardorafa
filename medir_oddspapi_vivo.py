"""Teste manual (pedido do usuário, 28/12/2026): o OddsPapi traz escanteios (jogo e 1º tempo) COM O JOGO ROLANDO? E o histórico, que não gasta cota, guarda
as odds de durante o jogo? Só mostra resumo no log. Gasta até 4 consultas do plano grátis; para no primeiro erro.
28/12: ao vivo deu 403 (o plano grátis não libera); "historico" pula essa parte.
Uso: python medir_oddspapi_vivo.py [ids de campeonato: o 1º serve ao vivo, todos servem ao histórico] [historico]"""
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import oddspapi

HIST = "unibet,bet365,pinnacle"


def ids():
    """{id do mercado: (campo, linha, {id do resultado: over/under})} só dos escanteios"""
    m = json.loads(oddspapi.MERCADOS.read_text(encoding="utf-8"))
    return {k: (v[0], v[2], v[3]) for k, v in m.items() if v[0] in ("escanteios", "escanteios_1t")}


def ler(rota, **p):
    time.sleep(3.2)
    r = oddspapi._get(rota, **p)
    if r is None:
        raise SystemExit(f"{rota}: sem resposta, teste encerrado")
    return r


def ao_vivo(jogo, mapa, agora):
    """[(casa, campo, linhas abertas, menor linha com over, odd, segundos desde a última mudança de qualquer escanteio)]"""
    out = []
    for casa, b in (jogo.get("bookmakerOdds") or {}).items():
        if b.get("suspended") or b.get("bookmakerIsActive") is False:
            continue
        g = {}
        for mid, m in (b.get("markets") or {}).items():
            if mid not in mapa or m.get("marketActive") is False:
                continue
            campo, linha, lados = mapa[mid]
            for oid, o in (m.get("outcomes") or {}).items():
                p = (o.get("players") or {}).get("0") or {}
                if p.get("active") and lados.get(oid) == "over" and (p.get("price") or 0) > 1:
                    g.setdefault(campo, []).append((linha, p["price"], p.get("changedAt")))
        for campo, v in g.items():
            idade = min(((agora - oddspapi._ini(x[2])).total_seconds() for x in v if x[2]), default=None)
            out.append((casa, campo, len(v), *min(v)[:2], idade and round(idade)))
    return out


def historico(r, mapa, inicio):
    """{casa: {campo: (registros, depois do começo, último minuto desde o começo, linhas)}}"""
    out = {}
    for casa, b in (r.get("bookmakers") or {}).items():
        for mid, m in (b.get("markets") or {}).items():
            if mid not in mapa:
                continue
            campo, linha, _ = mapa[mid]
            t = [(oddspapi._ini(x["createdAt"]) - inicio).total_seconds() / 60 for o in (m.get("outcomes") or {}).values()
                 for x in (o.get("players") or {}).get("0") or [] if x.get("createdAt")]
            c = out.setdefault(casa, {}).setdefault(campo, [0, 0, None, set()])
            c[0] += len(t)
            c[1] += sum(x > 0 for x in t)
            c[2] = max([x for x in (c[2], *t) if x is not None], default=None)
            c[3].add(linha)
    return {k: {q: (c[0], c[1], c[2] and round(c[2]), len(c[3])) for q, c in v.items()} for k, v in out.items()}


def main():
    ts, mapa, agora = sys.argv[1].split(","), ids(), datetime.now(timezone.utc)
    vivos = [] if "historico" in sys.argv else [j for j in ler("fixtures", tournamentId=ts[0], statusId=1) if isinstance(j, dict)]
    print("AO VIVO:", [(j.get("participant1Name"), j.get("participant2Name"), j.get("statusName")) for j in vivos], flush=True)
    if vivos:
        j = ler("odds", fixtureId=vivos[0]["fixtureId"], verbosity=3)
        agora = datetime.now(timezone.utc)
        casas = j.get("bookmakerOdds") or {}
        print(f"{agora:%H:%M:%S} {len(casas)} casas na resposta, {sum(not b.get('suspended') and b.get('bookmakerIsActive') is not False for b in casas.values())} abertas; "
              f"começou {vivos[0].get('trueStartTime') or vivos[0].get('startTime')}", flush=True)
        for x in sorted(ao_vivo(j, mapa, agora), key=lambda x: (x[1], x[5] if x[5] is not None else 9e9)):
            print("   {:22} {:14} {} linha(s) | menor: over {} a {} | última mudança há {} s".format(*x), flush=True)
    for t in ts:
        fmt = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
        todos = ler("fixtures", tournamentId=t, **{"from": fmt(agora - timedelta(days=4)), "to": fmt(agora)})
        fim = [j for j in todos if j.get("statusId") == 2]
        print(f"\nCAMPEONATO {t}, 4 dias: {len(todos)} jogos, {len(fim)} terminados; marcados com odds: {sum(bool(j.get('hasOdds')) for j in fim)}", flush=True)
        for j in sorted(fim, key=lambda j: j["startTime"])[-2:]:
            r = ler("historical-odds", fixtureId=j["fixtureId"], bookmakers=HIST)
            h = historico(r, mapa, oddspapi._ini(j.get("trueStartTime") or j["startTime"]))
            print(f"  {j.get('participant1Name')} x {j.get('participant2Name')} {j['startTime']}: casas {list(r.get('bookmakers') or {})}", flush=True)
            for casa, v in h.items():
                for campo, c in v.items():
                    print("     {:10} {:14} {} registros, {} depois do começo, último aos {} min, {} linhas".format(casa, campo, *c), flush=True)
    c = next((x for x in ler("account").get("subscriptions") or [] if x.get("is_active")), {})
    print(f"\nCONTA: {c.get('request_count')} de {c.get('request_limit')}")


if __name__ == "__main__":
    main()
