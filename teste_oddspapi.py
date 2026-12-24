"""Teste do OddsPapi (plano grátis: 250 consultas/mês). Gasta no máximo 1 consulta: /account não é cobrada.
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


def main():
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
