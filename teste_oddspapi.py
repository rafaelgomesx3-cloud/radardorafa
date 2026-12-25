"""Teste do OddsPapi (plano grátis: 250 consultas/mês). Uma casa = 1 consulta; várias separadas por vírgula = 1 por casa + 1 da Pinnacle + 1 dos nomes de mercado. /account não é cobrada.
Só imprime um resumo; as odds não são gravadas nem publicadas. Uso: python teste_oddspapi.py [casa] [ids de campeonato]"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from datetime import datetime, timezone

API = "https://api.oddspapi.io/v4"
QUERO = ["stake", "cloudbet", "betano", "kto", "kto.bet.br", "unibet", "pinnacle", "pinnacle+30"]


def ler(caminho, **p):
    p["apiKey"] = os.environ["ODDSPAPI_KEY"].strip()
    req = urllib.request.Request(f"{API}/{caminho}?{urllib.parse.urlencode(p, safe=',')}", headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:   # nunca imprimir o endereço: ele leva a chave
        print(f"ERRO {caminho}: HTTP {e.code} {e.read(400).decode('utf-8', 'replace')}")
    except Exception as e:
        print(f"ERRO {caminho}: {type(e).__name__}")
    return None


def conta():
    c = ler("account")
    for s in (c or {}).get("subscriptions") or []:
        if s.get("is_active"):
            return s
    print("sem assinatura ativa; campos:", list(c or {}))
    return None


def quando(t):
    try:
        return datetime.fromisoformat(t.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def shin(odds):
    """Probabilidades sem margem (Shin), sem biblioteca externa."""
    inv = {k: 1 / x for k, x in odds.items()}
    b = sum(inv.values())
    f = lambda z: {k: ((z * z + 4 * (1 - z) * i * i / b) ** .5 - z) / (2 * (1 - z)) for k, i in inv.items()}
    lo, hi = 0.0, 0.4
    for _ in range(50):
        z = (lo + hi) / 2
        lo, hi = (z, hi) if sum(f(z).values()) > 1 else (lo, z)
    return f(z)


def precos(jogos, horas=None):
    """(jogo, mercado) -> {resultado: odd}, só do que está aberto para aposta. horas: guarda a última mudança de cada preço."""
    r = {}
    for j in jogos or []:
        for b in (j.get("bookmakerOdds") or {}).values():
            if b.get("suspended") or b.get("bookmakerIsActive") is False:
                continue
            for mid, m in (b.get("markets") or {}).items():
                if m.get("marketActive") is False:
                    continue
                d = {}
                for oid, o in (m.get("outcomes") or {}).items():
                    p = (o.get("players") or {}).get("0") or {}
                    if p.get("active") and (p.get("price") or 0) > 1:
                        d[oid] = p["price"]
                        if horas is not None:
                            horas[(j.get("fixtureId"), mid, oid)] = quando(p.get("changedAt"))
                r[(j.get("fixtureId"), mid)] = d
    return r


def comparar(casas, ids):
    """1 consulta por casa + 1 da Pinnacle: margem e apostas com valor (odds 1,50 a 3,50) de cada casa. Só resumo."""
    nomes = {str(m.get("marketId")): f"{m.get('marketName')} {m.get('handicap') or ''}".strip() for m in ler("markets", language="en") or []}
    h_pin = {}
    ref = precos(ler("odds-by-tournaments", tournamentIds=ids, bookmaker="pinnacle"), h_pin)
    justas = {}
    for k, d in ref.items():
        soma = sum(1 / x for x in d.values())
        if len(d) in (2, 3) and 1 < soma < 1.12:   # mercado completo; dupla chance e afins (soma ~2) ficam de fora
            justas[k] = shin(d)
    print(f"PINNACLE: {len({k[0] for k in ref})} jogos, {len(justas)} mercados completos")
    achados = {}
    for casa in casas:
        time.sleep(1)
        h = {}
        d = precos(ler("odds-by-tournaments", tournamentIds=ids, bookmaker=casa), h)
        soma = [(sum(1 / x for x in v.values()) - 1) * 100 for (f, m), v in d.items() if m == "101" and len(v) == 3]
        comuns = [(k, o, x, x * justas[k][o] - 1) for k, v in d.items() if k in justas and set(v) == set(justas[k])
                  for o, x in v.items() if 1.5 <= x <= 3.5]
        bons = [c for c in comuns if 0.02 <= c[3] <= 0.15]
        # parado = a Pinnacle mudou o preço depois da última mudança da casa: o valor pode ser só atraso
        parado = sum(bool(h.get((*c[0], c[1])) and h_pin.get((*c[0], c[1])) and h[(*c[0], c[1])] < h_pin[(*c[0], c[1])]) for c in bons)
        achados[casa] = {(c[0], c[1]): c[2] for c in bons}
        evs = sorted(c[3] for c in comuns)
        print(f"{casa}: {len({k[0] for k in d})} jogos | margem 1x2 {round(sorted(soma)[len(soma) // 2], 1) if soma else None}% | "
              f"{len(comuns)} odds comparáveis | EV mediano {round(evs[len(evs) // 2] * 100, 1) if evs else None}% | EV 2-15%: {len(bons)} em {len({c[0][0] for c in bons})} jogos | "
              f"preço parado: {parado} | "
              f"EV > 15% (suspeito): {sum(e > .15 for e in evs)} | mercados: {Counter(nomes.get(c[0][1], c[0][1]) for c in bons).most_common(6)}")
    uni = achados.get("unibet") or {}
    for casa, a in achados.items():
        if casa != "unibet":
            print(f"SÓ NA {casa} (Unibet sem valor na mesma linha): {len([k for k in a if k not in uni])} de {len(a)}")
    s = conta() or {}
    print(f"CONTA DEPOIS: usadas {s.get('request_count')} de {s.get('request_limit')}")
    return 0


TIPOS = {10: {("1x2", "fulltime"), ("1x2", "p1"), ("totals", "fulltime"), ("totals", "p1"), ("spreads", "fulltime"), ("spreads", "p1"),
              ("teamtotals-team1", "fulltime"), ("teamtotals-team2", "fulltime"), ("totals-corners", "fulltime"), ("totals-corners", "p1"),
              ("bothteamsscore", "fulltime")},
         11: {(t, "result") for t in ("moneyline", "totals", "spreads", "teamtotals-team1", "teamtotals-team2")}
             | {(t, p) for t in ("totals", "teamtotals-team1", "teamtotals-team2") for p in ("p1+p2", "p1", "p2", "p3", "p4")}}


def catalogo():
    """5 consultas: ids de mercado e de campeonato e o formato da resposta. Nenhuma odd é impressa."""
    ms = [m for m in ler("markets", language="en") or [] if not m.get("playerProp")
          and ((m.get("marketType"), m.get("period")) in TIPOS.get(m.get("sportId"), ()) or m.get("marketId") == 104)]
    linhas = [json.dumps([m["marketId"], m["sportId"], m["marketType"], m["period"], m.get("handicap"),
                          [[o["outcomeId"], o["outcomeName"]] for o in m.get("outcomes") or []]], separators=(",", ":"), ensure_ascii=False) for m in ms]
    print("MERCADOS_N", len(linhas))
    for i in range(0, len(linhas), 60):
        print("MK [" + ",".join(linhas[i:i + 60]) + "]")
    for sp in (10, 11):
        time.sleep(1)
        ts = [t for t in ler("tournaments", sportId=sp, language="en") or [] if sp == 11 or (t.get("futureFixtures") or t.get("upcomingFixtures"))]
        for i in range(0, len(ts), 80):
            print("TN " + json.dumps([[t["tournamentId"], sp, t.get("categoryName"), t.get("tournamentName"), t.get("futureFixtures")] for t in ts[i:i + 80]], ensure_ascii=False))
    for ids in ("17", "132"):
        time.sleep(1)
        js = ler("odds-by-tournaments", tournamentIds=ids, bookmaker="pinnacle") or []
        for j in js[:1]:
            b = next(iter((j.get("bookmakerOdds") or {}).values()), {})
            print(f"JOGO {ids}: {len(js)} jogos, campos {[k for k in j if k != 'bookmakerOdds']}")
            print("RÓTULOS " + json.dumps({k: [p.get("bookmakerOutcomeId") for o in m["outcomes"].values() for p in o["players"].values()][:3]
                                           for k, m in b.get("markets", {}).items()}, separators=(",", ":")))
    s = conta() or {}
    print(f"CONTA DEPOIS: usadas {s.get('request_count')} de {s.get('request_limit')}")
    return 0


def justas(jogos, troca=False):
    """(jogo, mercado) -> {resultado: prob. justa}. troca = exchange: meio entre a melhor compra e a melhor venda, só com folga curta."""
    r, vistos = {}, Counter()
    for j in jogos or []:
        for b in (j.get("bookmakerOdds") or {}).values():
            for mid, m in (b.get("markets") or {}).items():
                d = {}
                for oid, o in (m.get("outcomes") or {}).items():
                    p = (o.get("players") or {}).get("0") or {}
                    if not troca:
                        if p.get("active") and (p.get("price") or 0) > 1:
                            d[oid] = 1 / p["price"]
                        continue
                    x = p.get("exchangeMeta") or {}
                    c, v = (x.get("availableToBack") or [{}])[0].get("price"), (x.get("availableToLay") or [{}])[0].get("price")
                    if c and v and c > 1 and 1 / c - 1 / v <= 0.03:
                        d[oid] = (1 / c + 1 / v) / 2
                vistos[mid] += 1
                if len(d) >= 2 and len(d) == len(m.get("outcomes") or {}) and 0.95 < sum(d.values()) < 1.15:
                    r[(j["fixtureId"], mid)] = shin({k: 1 / x for k, x in d.items()}) if not troca else {k: x / sum(d.values()) for k, x in d.items()}
    return r, vistos


def opiniao(ids="17,8,132"):
    """3 consultas: quanto a Betfair Exchange e a Marathonbet cobrem e o quanto discordam da Pinnacle (pontos de probabilidade)."""
    mapa = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_mercados.json"), encoding="utf-8"))
    rot = lambda mid: f"{mapa[mid][0]}{mapa[mid][1] or ''}"
    bruto = {}
    for casa in ("pinnacle", "betfair-ex", "marathonbet"):
        bruto[casa] = ler("odds-by-tournaments", tournamentIds=ids, bookmaker=casa) or []
        time.sleep(1)
    tid = {j["fixtureId"]: j["tournamentId"] for js in bruto.values() for j in js}
    pin, _ = justas(bruto["pinnacle"])
    pin = {k: v for k, v in pin.items() if k[1] in mapa}
    print(f"PINNACLE: {dict(Counter(tid[f] for f in {k[0] for k in pin}))} jogos, {len(pin)} linhas")
    for casa in ("betfair-ex", "marathonbet"):
        js, _ = justas(bruto[casa], casa == "betfair-ex")
        print(f"{casa}: {dict(Counter(j['tournamentId'] for j in bruto[casa]))} jogos na resposta")
        g = {}
        for k in pin:
            esp = "NBA" if tid[k[0]] == 132 else "FUT"
            x = g.setdefault((esp, rot(k[1])), [0, 0, []])
            x[0] += 1
            if k in js and set(js[k]) == set(pin[k]):
                x[1] += 1
                x[2] += [abs(js[k][o] - pin[k][o]) * 100 for o in pin[k]]
        for (esp, r), (n, c, d) in sorted(g.items()):
            if c:
                print(f"COBRE {casa} {esp} {r}: {c} de {n} linhas ({100 * c / n:.0f}%), diferença mediana {sorted(d)[len(d) // 2]:.2f} e pior de cada 10 {sorted(d)[int(len(d) * .9)]:.2f} pontos")
    s = conta() or {}
    print(f"CONTA DEPOIS: usadas {s.get('request_count')} de {s.get('request_limit')}")
    return 0


def velocidade():
    """1 consulta: a Pinnacle do OddsPapi é mais nova que a cópia grátis do coletor? Compara linha a linha, sem imprimir odds."""
    import coletor
    mapa = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "oddspapi_mercados.json"), encoding="utf-8"))
    ligas = {17: 1980, 8: 2196, 23: 2436, 34: 2036, 132: 487}
    js = ler("odds-by-tournaments", tournamentIds=",".join(map(str, ligas)), bookmaker="pinnacle") or []
    t_api = datetime.now(timezone.utc)
    nosso, copia = {}, {}
    for tid, pid in ligas.items():
        try:
            jogos = coletor.pinnacle(pid)
        except Exception as e:
            print(f"coletor {tid}: {type(e).__name__} {getattr(e, 'code', '')}")
            continue
        idade = next((v for u, v in coletor.IDADE.items() if f"/leagues/{pid}/markets" in u), None)
        copia[tid] = datetime.now(timezone.utc).timestamp() - (idade or 0)
        print(f"NOSSA CÓPIA liga {tid}: {len(jogos)} jogos, idade {idade} s")
        nosso.update({str(k): (tid, v) for k, v in jogos.items()})
    r, demora, novos, casados = Counter(), [], [], 0
    for j in js:
        b = next(iter((j.get("bookmakerOdds") or {}).values()), {})
        if str(b.get("bookmakerFixtureId")) not in nosso:
            r["jogo sem par"] += 1
            continue
        casados += 1
        tid, g = nosso[str(b["bookmakerFixtureId"])]
        for mid, m in (b.get("markets") or {}).items():
            if mid not in mapa:
                continue
            campo, ch, linha, lados = mapa[mid]
            nossa = g.get(campo) or {}
            if campo == "parciais":
                nossa = (nossa.get(tuple(ch)) or {}).get(linha) or {}
            elif campo not in ("h2h", "h2h_1t", "btts"):
                nossa = nossa.get(linha) or {}
            for oid, o in (m.get("outcomes") or {}).items():
                p = (o.get("players") or {}).get("0") or {}
                n = nossa.get(lados.get(oid))
                if not n or not p.get("price"):
                    continue
                mudou, na_casa = quando(p.get("changedAt")), quando(p.get("bookmakerChangedAt"))
                if mudou and na_casa:
                    demora.append((mudou - na_casa).total_seconds())
                depois = bool(mudou and mudou.timestamp() > copia[tid])
                igual = abs(p["price"] - n) < 0.006
                r["igual" if igual else "diferente, OddsPapi mais novo" if depois else "diferente, OddsPapi mais velho"] += 1
                if not igual and depois:
                    novos.append(abs(1 / p["price"] - 1 / n) * 100)
    ult = [quando(p.get("changedAt")) for j in js for b in (j.get("bookmakerOdds") or {}).values() for m in (b.get("markets") or {}).values()
           for o in m["outcomes"].values() for p in o["players"].values()]
    ult = sorted((t_api - u).total_seconds() for u in ult if u)
    q = lambda v, x: round(sorted(v)[int((len(v) - 1) * x)], 1) if v else None
    print(f"JOGOS casados pelo id da Pinnacle: {casados} de {len(js)}")
    print(f"LINHAS: {dict(r)}")
    print(f"DEMORA do OddsPapi para ver a mudança (s): mediana {q(demora, .5)}, 90% até {q(demora, .9)}, em {len(demora)} preços")
    print(f"MUDANÇA mais nova que ele viu: há {q(ult, 0)} s; preços mudados nos últimos 15 min: {sum(x < 900 for x in ult)}")
    print(f"DIFERENÇA quando ele é mais novo: mediana {q(novos, .5)} ponto(s) de probabilidade, 90% até {q(novos, .9)}")
    s = conta() or {}
    print(f"CONTA DEPOIS: usadas {s.get('request_count')} de {s.get('request_limit')}")
    return 0


def preco_agora():
    """Busca real do pré-jogo com o preço de agora no lugar da cópia (1 a 2 consultas). Não registra aposta, não alerta, não imprime odds."""
    import coletor
    import oddspapi
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"), encoding="utf-8"))
    f = oddspapi.Fresco(cfg, completa=True)
    ap, n, erros = coletor.buscar_gratis(cfg, so_hoje=False, so_ligas={"NBA", "Premier League", "La Liga"}, fresco=f)
    print(f"AGORA: {n} jogos, {len(ap)} apostas, origem {dict(Counter(a.get('preco_pin') for a in ap))}, erros {erros[:3]}")
    print(f"AGORA: {f.fechar()}")
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "agora":
        return preco_agora()
    if len(sys.argv) > 1 and sys.argv[1] == "velocidade":
        return velocidade()
    if len(sys.argv) > 1 and sys.argv[1] == "opiniao":
        return opiniao()
    if len(sys.argv) > 1 and sys.argv[1] == "catalogo":
        return catalogo()
    if len(sys.argv) > 1 and "," in sys.argv[1]:   # várias casas = comparação com a Pinnacle
        return comparar(sys.argv[1].split(","), (sys.argv[2] if len(sys.argv) > 2 else "") or "17,8,23,35,34")
    s = conta()
    if not s:
        return 1
    casas = s.get("bookmakers") or {}
    print(f"CONTA: usadas {s.get('request_count')} de {s.get('request_limit')} | casas liberadas {len(casas)} | esportes {len(s.get('sport_ids') or [])}")
    print("CASAS:", {k: k in casas for k in QUERO})
    casa = (sys.argv[1] if len(sys.argv) > 1 else "") or next((k for k in QUERO if k in casas), None)
    if not casa or (casas and casa not in casas):
        print("casa não liberada:", casa, "| exemplos:", sorted(casas)[:60])
        return 1
    ids = (sys.argv[2] if len(sys.argv) > 2 else "") or "17,8,23,35,34"
    time.sleep(1)
    jogos = ler("odds-by-tournaments", tournamentIds=ids, bookmaker=casa)
    if jogos is None:
        return 1
    jogos = jogos if isinstance(jogos, list) else [jogos]
    agora = datetime.now(timezone.utc)
    print(f"CONSULTA: {casa}, campeonatos {ids}: {len(jogos)} jogos")
    print("POR CAMPEONATO:", dict(Counter(f"{j.get('tournamentId')} {j.get('tournamentName')} ({j.get('categoryName')})" for j in jogos)))
    inicios = sorted(j["startTime"] for j in jogos if j.get("startTime"))
    print("INÍCIOS:", inicios[:1], inicios[-1:])
    mercados, idades, atrasos, margens = Counter(), [], [], []
    for j in jogos:
        for b in (j.get("bookmakerOdds") or {}).values():
            for mid, m in (b.get("markets") or {}).items():
                mercados[mid] += 1
                precos = []
                for o in (m.get("outcomes") or {}).values():
                    p = (o.get("players") or {}).get("0") or {}
                    if p.get("active") and p.get("price"):
                        precos.append(p["price"])
                    a, d = quando(p.get("changedAt")), quando(p.get("bookmakerChangedAt"))
                    if a:
                        idades.append((agora - a).total_seconds() / 60)
                    if a and d:
                        atrasos.append((a - d).total_seconds())
                if mid == "101" and len(precos) == 3:
                    margens.append((sum(1 / x for x in precos) - 1) * 100)
    meio = lambda v: round(sorted(v)[len(v) // 2], 1) if v else None
    print(f"MERCADOS: {len(mercados)} tipos, os mais comuns {mercados.most_common(12)}")
    print(f"MARGEM 1x2 (mediana): {meio(margens)}% em {len(margens)} jogos")
    print(f"ÚLTIMA MUDANÇA DE PREÇO (mediana): {meio(idades)} min | atraso da coleta (mediana): {meio(atrasos)} s em {len(atrasos)} preços")
    time.sleep(1)
    s = conta() or {}
    print(f"CONTA DEPOIS: usadas {s.get('request_count')} de {s.get('request_limit')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
