"""CS2 (Counter-Strike) em MODO OCULTO, desde 22/12/2026 (pedido do usuário; ver em 04/01/2027): anota as odds da Unibet e da Pinnacle e
o que o nosso modelo acha. Não alerta, não aparece no site e não entra no lucro. Tudo em dados/cs2/.

Ideias adaptadas de projetos do GitHub, com código próprio (os projetos não têm licença de código):
  predictor-cs2 (alfredobrocalserrano): força Elo por mapa com a diferença de rodadas; mistura 70% mercado + 30% modelo, valor a partir de 5%;
  esport-value: só usar o que se sabia antes de cada jogo; haidamykyta/cs2: perder força parado, testado e descartado (não ajudou).
Dados: séries do predictor-cs2 (docs/data.json, CC BY-SA 4.0, de ektarr/Kaggle e HLTV) e amostra de 30 dias da Cito API (CC BY 4.0).
"""
import csv
import io
import json
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

PASTA = Path(__file__).resolve().parent / "dados" / "cs2"
JOGOS, FORCA = PASTA / "jogos.json", PASTA / "forca.json"
KAMBI_CS = coletor.KAMBI + "/listView/esports/cs2.json?lang=en_GB&market=GB&client_id=2&channel_id=1&useCombined=true"
PIN_CS = coletor.PIN + "/sports/12"
SERIES_URL = "https://raw.githubusercontent.com/alfredobrocalserrano/predictor-cs2/main/docs/data.json"
CITO_URL = "https://citoapi.com/datasets/cs2/cs2-matches-sample-30d.csv"
# Calibrado em jun/25-abr/26 e conferido em mai-dez/26 (1.524 séries não vistas): acerto 61,3%, erro 0,6606 (moeda 0,6931).
# K = passo do Elo por mapa; ENCOLHE puxa a chance por mapa para 50%; TETO porque acima de 80% o modelo exagerava (previa 86%, real 69%).
K, ENCOLHE, TETO, MIN_SERIES = 16.0, 0.8, 0.80, 8
EV_PIN, EV_MISTURA, EV_MODELO, PESO_MODELO = 0.03, 0.05, 0.10, 0.30
APELIDOS = {"navi": "natusvincere", "navijunior": "natusvincerejunior", "nip": "ninjasinpyjamas", "vp": "virtuspro", "ef": "eternalfire"}
DESCANSO = {}   # fonte -> relógio até quando o CS2 não a consulta (separado do robô principal: falha daqui não pausa os alertas)
_ULT = {"rodada": -1e9, "espera": 0, "forca": -1e9, "linha": None}


def nome(n):
    n = unicodedata.normalize("NFKD", n.lower()).encode("ascii", "ignore").decode()
    c = re.sub(r"[^a-z0-9]", "", re.sub(r"\b(team|esports?|gaming|clan|club)\b", "", n)) or re.sub(r"[^a-z0-9]", "", n)
    return APELIDOS.get(c, c)


def _dia(s):
    return datetime.fromisoformat(s[:10]).toordinal()


def p_serie(p, melhor_de):
    q = 1 - p
    return {1: p, 5: p ** 3 * (1 + 3 * q + 6 * q * q)}.get(melhor_de, p * p * (1 + 2 * q))


def prever(F, a, b, melhor_de=3):
    """Chance de `a` ganhar a série e o menor número de séries conhecidas dos dois; None se falta histórico."""
    fa, fb = F.get(a), F.get(b)
    if not fa or not fb:
        return None, 0
    p = 1 / (1 + 10 ** (-ENCOLHE * (fa[0] - fb[0]) / 400))
    return min(TETO, max(1 - TETO, p_serie(p, melhor_de))), min(fa[1], fb[1])


def treinar(series, ao_ver=None):
    """series: (data, a, b, mapas_a, mapas_b, melhor_de, [(rodadas_a, rodadas_b)]) em ordem. Só usa o passado de cada jogo."""
    F = {}
    for s in series:
        dia, a, b, ma, mb, md, rod = _dia(s[0]), *s[1:]
        if ao_ver:
            ao_ver(s, *prever(F, a, b, md))
        ea, eb = (F[x][0] if x in F else 1500.0 for x in (a, b))
        mapas = rod if len(rod) == ma + mb else [(13, 9)] * ma + [(9, 13)] * mb
        for ra, rb in mapas:
            if ra == rb:
                continue
            p = 1 / (1 + 10 ** (-(ea - eb) / 400))
            passo = K * (0.6 + 0.1 * min(abs(ra - rb), 8)) * ((1 if ra > rb else 0) - p)
            ea, eb = ea + passo, eb - passo
        for x, e in ((a, ea), (b, eb)):
            F[x] = [round(e, 1), (F[x][1] if x in F else 0) + 1, dia]
    return F


def juntar_series(d, cito):
    """Une as duas fontes sem repetir jogo (mesmos times, até 1 dia de diferença)."""
    S = []
    for s in d.get("series", []):
        if s[3] != s[4]:
            S.append((s[0], nome(s[1]), nome(s[2]), s[3], s[4], s[6], [(m[1], m[2]) for m in s[8]]))
    vistos = {(frozenset(s[1:3]), _dia(s[0]) + k) for s in S for k in (-1, 0, 1)}
    for r in cito:
        try:
            a, b, ma, mb = nome(r["team1_name"]), nome(r["team2_name"]), int(r["team1_score"]), int(r["team2_score"])
            if r["status"] != "completed" or ma == mb or (frozenset((a, b)), _dia(r["starts_at"])) in vistos:
                continue
            md = int(r["best_of"])
            if md == 1:
                ma, mb = int(ma > mb), int(mb > ma)
            if max(ma, mb) <= 3:
                S.append((r["starts_at"][:10], a, b, ma, mb, md, []))
        except (KeyError, ValueError):
            continue
    return sorted(S, key=lambda s: s[0])


def _baixar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=coletor.UA), timeout=25) as r:
        return r.read().decode("utf-8-sig")


def atualizar_forca():
    d, cito = {}, []
    try:
        d = json.loads(_baixar(SERIES_URL))
    except Exception as e:
        print(f"cs2: séries indisponíveis ({type(e).__name__})", flush=True)
    try:
        cito = list(csv.DictReader(io.StringIO(_baixar(CITO_URL))))
    except Exception as e:
        print(f"cs2: Cito indisponível ({type(e).__name__})", flush=True)
    S = juntar_series(d, cito)
    if len(S) < 3000:  # fonte principal fora do ar: mantém a força antiga
        return S
    _gravar(FORCA, {"ate": S[-1][0], "series": len(S), "times": treinar(S)})
    return S


def _gravar(p, d, **k):
    """Troca o arquivo de uma vez: o monitor pode salvar no GitHub no meio da gravação."""
    PASTA.mkdir(parents=True, exist_ok=True)
    t = p.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, **k), encoding="utf-8")
    t.replace(p)


def _ler(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return padrao


def _pegar(url):
    """Consulta isolada: respeita a pausa do robô, mas recusa aqui só descansa o CS2 (3 h), nunca os alertas."""
    f = coletor._fonte(url)
    if max(DESCANSO.get(f, 0), coletor._FONTE.get(f, {}).get("ate", 0)) > time.monotonic():
        raise coletor.EmDescanso(f)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=coletor.UA), timeout=15) as r:
            d = json.load(r), coletor._idade(r.headers)
            if f == "Unibet (Kambi)":
                coletor.somar("tipos", "cs2 (oculto, fora do total)")
            return d
    except urllib.error.HTTPError as e:
        if e.code in coletor.RECUSAS:
            DESCANSO[f] = time.monotonic() + 3 * 3600
            print(f"cs2: {f} recusou (HTTP {e.code}); CS2 sem consultá-la por 3 h", flush=True)
        raise


def justa(o1, o2):
    """Chance justa do lado 1 pelo método aditivo (em 2 resultados é igual ao Shin)."""
    return 1 / o1 - (1 / o1 + 1 / o2 - 1) / 2


def pinnacle():
    ms, _ = _pegar(PIN_CS + "/matchups")
    mk, idade = _pegar(PIN_CS + "/markets/straight")
    M = {m["id"]: m for m in ms if m.get("type") == "matchup" and not m.get("parentId") and not m.get("isLive")
         and re.match(r"(cs2?\b|counter)", m["league"]["name"], re.I)}
    out = []
    for k in mk:
        m = M.get(k.get("matchupId"))
        if not m or k.get("type") != "moneyline" or k.get("period") != 0 or k.get("status", "open") != "open":
            continue
        n = {p["alignment"]: nome(p["name"]) for p in m["participants"]}
        o = {n.get(p.get("designation")): coletor._dec(p["price"]) for p in k["prices"]}
        if len(o) == 2 and None not in o:
            out.append({"inicio": m["startTime"], "odds": o, "liga": m["league"]["name"], "idade": idade, "melhor_de": m.get("bestOfX")})
    return out


def _h(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def casar(P, a, b, inicio):
    """Mesmo jogo na Pinnacle: os dois nomes (até 6 h de diferença) ou um nome só com horário colado (até 90 min).
    Devolve (jogo, odd de a, odd de b)."""
    for x in P:
        dif = abs((_h(x["inicio"]) - _h(inicio)).total_seconds()) / 60
        o = x["odds"]
        if a in o and b in o and dif <= 360:
            return x, o[a], o[b]
    for x in P:
        dif = abs((_h(x["inicio"]) - _h(inicio)).total_seconds()) / 60
        o = x["odds"]
        if (a in o) != (b in o) and dif <= 90:
            c = a if a in o else b
            outro = next(v for k, v in o.items() if k != c)
            return (x, o[c], outro) if c == a else (x, outro, o[c])
    return None, None, None


def _odds(e):
    for b in e.get("betOffers", []):
        if b["criterion"].get("englishLabel") == "Match Odds" and len(b["outcomes"]) == 2:
            o = {x.get("type"): x["odds"] / 1000 for x in b["outcomes"] if x.get("odds") and x.get("status", "OPEN") == "OPEN"}
            if len(o) == 2 and "OT_ONE" in o and "OT_TWO" in o:
                return o["OT_ONE"], o["OT_TWO"]
    return None


def anotar(J, e, P, F, agora):
    """Atualiza o registro de um jogo com a leitura de agora."""
    ev = e["event"]
    if not ev.get("homeName") or not ev.get("awayName") or ev.get("sport") != "COUNTER_STRIKE":
        return
    a, b, o = nome(ev["homeName"]), nome(ev["awayName"]), _odds(e)
    comecou = ev.get("state") != "NOT_STARTED" or _h(ev["start"]) <= agora
    j = J.get(str(ev["id"]))
    if j is None:
        if comecou:
            return
        j = J[str(ev["id"])] = {"liga": ev.get("group"), "inicio": ev["start"], "casa": ev["homeName"], "fora": ev["awayName"],
                                "fotos": [], "valor": [], "resultado": None}
    hora = f"{agora:%Y-%m-%dT%H:%MZ}"
    if comecou:
        vivo = {"hora": hora, "odds": o or (j.get("vivo") or {}).get("odds"), "dados": e.get("liveData")}
        j["vivo"] = vivo
        return
    j["inicio"] = ev["start"]
    if not o:
        return
    x, pa, pb = casar(P, a, b, ev["start"])
    md = (x or {}).get("melhor_de") or 3
    pm, n = prever(F, a, b, md)
    pin = justa(pa, pb) if x else None
    foto = {"hora": hora, "uni": list(o), "pin": [pa, pb] if x else None, "idade_pin": x and x["idade"], "p_pin": pin and round(pin, 4),
            "p_modelo": pm and round(pm, 4), "series": n, "melhor_de": md}
    ult = j["fotos"][-1] if j["fotos"] else {}
    if (ult.get("uni"), ult.get("pin")) != (foto["uni"], foto["pin"]):
        j["fotos"].append(foto)
        j["fotos"] = j["fotos"][:1] + j["fotos"][1:][-40:]
    else:
        ult["ate"] = hora
    confia = pm is not None and n >= MIN_SERIES
    regras = [("pinnacle", pin, EV_PIN)]
    if confia:
        regras += [("mistura", (1 - PESO_MODELO) * pin + PESO_MODELO * pm, EV_MISTURA)] if x else [("modelo", pm, EV_MODELO)]
    for metodo, p, minimo in regras:
        if p is None:
            continue
        for lado, (q, odd) in enumerate(((p, o[0]), (1 - p, o[1]))):
            if q * odd - 1 >= minimo and not any(v["metodo"] == metodo for v in j["valor"]):
                j["valor"].append({"metodo": metodo, "lado": lado, "odd": odd, "p": round(q, 4), "ev": round(q * odd - 1, 4), "hora": hora})


def resultados(J, S, agora):
    """Vencedor pelas fontes de resultado; sem elas, o favorito absoluto (odd até 1,10) na última vez em que o jogo foi visto ao vivo."""
    por = {}
    for s in S:
        por.setdefault(frozenset(s[1:3]), []).append(s)
    for j in J.values():
        if agora - _h(j["inicio"]) < timedelta(hours=8) or (j["resultado"] or {}).get("fonte") == "oficial":
            continue
        a, b = nome(j["casa"]), nome(j["fora"])
        s = next((s for s in por.get(frozenset((a, b)), []) if abs(_dia(s[0]) - _dia(j["inicio"])) <= 1), None)
        o = (j.get("vivo") or {}).get("odds")
        if s:
            j["resultado"] = {"lado": 0 if (s[3] > s[4]) == (s[1] == a) else 1, "fonte": "oficial"}
        elif o and min(o) <= 1.10:
            j["resultado"] = {"lado": 0 if o[0] < o[1] else 1, "fonte": "provavel"}


def rodar(cfg):
    """Chamada pelo monitor ao vivo a cada volta; só trabalha de 10 em 10 min com jogo perto, ou de hora em hora."""
    if not cfg.get("cs2_oculto", True) or time.monotonic() - _ULT["rodada"] < _ULT["espera"]:
        return
    _ULT.update(rodada=time.monotonic(), espera=3600)
    agora, J, S = datetime.now(timezone.utc), _ler(JOGOS, {}), None
    if time.monotonic() - _ULT["forca"] > 12 * 3600:
        _ULT["forca"] = time.monotonic()
        S = atualizar_forca()
    F = _ler(FORCA, {}).get("times", {})
    try:
        d, _ = _pegar(KAMBI_CS)
    except urllib.error.HTTPError as e:
        if e.code != 404:  # 404 = sem jogo de CS2 no momento
            raise
        d = {"events": []}
    evs = d.get("events", [])
    falta = [(_h(e["event"]["start"]) - agora).total_seconds() / 3600 for e in evs]
    if any(-6 < h < 2 for h in falta):
        _ULT["espera"] = 600
    P = []
    if any(0 < h < 72 for h in falta):
        try:
            P = pinnacle()
        except Exception as e:
            print(f"cs2: Pinnacle indisponível ({type(e).__name__})", flush=True)
    for e in evs:
        try:
            anotar(J, e, P, F, agora)
        except (KeyError, TypeError, ValueError) as ex:
            print(f"cs2: jogo ignorado ({type(ex).__name__})", flush=True)
    resultados(J, S or [], agora)
    _gravar(JOGOS, J, indent=1)
    print(f"cs2 (oculto): {len(evs)} jogo(s) na Unibet, {len(P)} na Pinnacle, {len(J)} anotado(s)", flush=True)


def em_paralelo(cfg):
    """Para o monitor ao vivo: roda à parte, sem atrasar nem derrubar os alertas."""
    def _t():
        try:
            rodar(cfg)
        except Exception as e:
            print(f"cs2: {type(e).__name__}", flush=True)
    if _ULT["linha"] is None or not _ULT["linha"].is_alive():
        _ULT["linha"] = threading.Thread(target=_t, daemon=True)
        _ULT["linha"].start()


def resumo():
    J = _ler(JOGOS, {})
    com = [j for j in J.values() if any(f["pin"] for f in j["fotos"])]
    print(f"CS2 oculto: {len(J)} jogos, {len(com)} também na Pinnacle, {sum(bool(j['resultado']) for j in J.values())} com resultado")
    for m in ("pinnacle", "mistura", "modelo"):
        L = [(v, j) for j in J.values() for v in j["valor"] if v["metodo"] == m]
        fim = [v["odd"] / (1 / (f["p_pin"] if v["lado"] == 0 else 1 - f["p_pin"])) - 1 for v, j in L
               for f in [next((f for f in reversed(j["fotos"]) if f["p_pin"]), None)] if f]
        r = [(v["odd"] - 1 if v["lado"] == j["resultado"]["lado"] else -1) for v, j in L if j["resultado"]]
        print(f"  {m}: {len(L)} com valor | CLV {sum(fim) / len(fim):+.1%} (n={len(fim)})" if fim else f"  {m}: {len(L)} com valor | CLV -",
              f"| lucro {sum(r):+.2f} un em {len(r)}" if r else "| sem resultado")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    rodar({}) if "--rodar" in sys.argv else resumo()
