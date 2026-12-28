"""Coleta manual (pedido do usuário, 28/12/2026: calibrar os escanteios com odd real): histórico de odds do OddsPapi, com o jogo rolando, dos jogos de
historico_jogos.txt (ou historico_jogos_nba.txt). O histórico não gasta cota; a lista de jogos gasta 1 consulta por campeonato. Nada de odds no log: o resultado sai criptografado.
Uso: python coletar_historico.py <parte.json.gz> <minutos> [nba|el]   (cada chamada segue de onde a anterior parou)"""
import gzip
import json
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import oddspapi
from analista import casar

CASAS = "unibet,bet365,pinnacle"
LISTA = Path("historico_fila.json")
EL = "el" in sys.argv
NBA = "nba" in sys.argv or EL      # basquete
LIGA = {"eng.1": 17, "eng.2": 18, "esp.1": 8, "ita.1": 23, "ger.1": 35, "fra.1": 34, "ned.1": 37, "por.1": 238, "mex.1": 27464, "uefa.champions": 7, "uefa.europa": 679, "nba": 132, "el": 138}
QUERO = {"totals": "p", "spreads": "s"} if NBA else {"escanteios": "c", "escanteios_1t": "c1", "totals": "g", "h2h": "x"}
PARCIAIS = {(0, "home"): "pc", (0, "away"): "pf"} if NBA else {(1, None): "g1"}


def fila():
    """[(id da ESPN, id do OddsPapi, início)] na ordem do arquivo. 1 consulta por campeonato."""
    J = [x.split("|") for x in Path("historico_jogos_el.txt" if EL else "historico_jogos_nba.txt" if NBA else "historico_jogos.txt").read_text(encoding="utf-8").splitlines() if x]
    F = {}
    for lg in sorted({x[1] for x in J}):
        r = oddspapi._get("fixtures", tournamentId=LIGA[lg], **({"from": "2026-01-01T00:00:00Z", "to": "2026-12-28T00:00:00Z" if EL else "2026-07-01T00:00:00Z"} if NBA else {"from": "2026-08-31T00:00:00Z", "to": "2026-12-23T00:00:00Z"}))
        F[lg] = r if isinstance(r, list) else []
        print(lg, len(F[lg]), "jogos na lista", flush=True)
        time.sleep(1)
    out, falta = [], Counter()
    for eid, lg, data, casa, fora in J:
        d = datetime.fromisoformat(data.replace("Z", "+00:00"))
        p = [f for f in F[lg] if abs(oddspapi._ini(f["startTime"]) - d) < timedelta(hours=3)]
        f = next((f for f in p if casar(casa, [f.get("participant1Name") or ""], .6) and casar(fora, [f.get("participant2Name") or ""], .6)), None)
        if not f and p:   # nome diferente de um dos lados: basta o outro, se só um jogo servir
            q = [f for f in p if casar(casa, [f.get("participant1Name") or ""], .6) or casar(fora, [f.get("participant2Name") or ""], .6)]
            f = q[0] if len(q) == 1 else None
        if f:
            out.append([eid, f["fixtureId"], f.get("trueStartTime") or f["startTime"], bool(f.get("trueStartTime")), f.get("trueEndTime")])
        else:
            falta[lg] += 1
    print(f"{len(out)} jogos casados; sem par: {dict(falta)}", flush=True)
    return out


def enxugar(r, ini, mapa):
    """{casa: {"campo|linha|lado": [[segundos desde o começo, odd ou 0 (fechada)], ...]}}: só de 15 min antes em diante, sem repetição seguida"""
    out = {}
    for casa, b in (r.get("bookmakers") or {}).items():
        g = out.setdefault(casa, {})
        for mid, m in (b.get("markets") or {}).items():
            campo, chave, linha, lados = mapa.get(mid) or (None,) * 4
            k = PARCIAIS.get(tuple(chave)) if campo == "parciais" else QUERO.get(campo)
            if not k:
                continue
            for oid, o in (m.get("outcomes") or {}).items():
                v = sorted((round((oddspapi._ini(x["createdAt"]) - ini).total_seconds()), x.get("price") if x.get("active") else 0)
                           for x in (o.get("players") or {}).get("0") or [] if x.get("createdAt"))
                antes = [x for x in v if x[0] < -900][-1:]
                s = []
                for x in antes + [x for x in v if x[0] >= -900]:
                    if not s or s[-1][1] != x[1]:
                        s.append(x)
                if s and oid in lados:
                    g[f"{k}|{linha}|{lados[oid]}"] = s
    return out


def main():
    saida, limite, ini0 = sys.argv[1], float(sys.argv[2]) * 60, time.monotonic()
    mapa = json.loads(oddspapi.MERCADOS.read_text(encoding="utf-8"))
    f = json.loads(LISTA.read_text()) if LISTA.exists() else fila()
    out, erros, seguidos = {}, 0, 0
    while f and time.monotonic() - ini0 < limite and seguidos < 5:
        eid, fid, ini, exato, fim = f.pop(0)
        t = time.monotonic()
        r = oddspapi._get("historical-odds", fixtureId=fid, bookmakers=CASAS)
        if isinstance(r, dict):
            seguidos = 0
            out[eid] = {"ini": ini, "exato": exato, "fim": fim, "odds": enxugar(r, oddspapi._ini(ini), mapa)}
        else:
            erros, seguidos = erros + 1, seguidos + 1
        if len(out) % 50 == 0:
            print(f"{datetime.now(timezone.utc):%H:%M:%S} {len(out)} jogos, {erros} erros, faltam {len(f)}", flush=True)
        time.sleep(max(0, 3.3 - (time.monotonic() - t)))
    LISTA.write_text(json.dumps(f))
    with gzip.open(saida, "wt", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    print(f"FIM: {len(out)} jogos, {erros} erros, faltam {len(f)}; {Path(saida).stat().st_size / 1e6:.1f} MB; com hora exata do começo: {sum(x['exato'] for x in out.values())}")


if __name__ == "__main__":
    main()
