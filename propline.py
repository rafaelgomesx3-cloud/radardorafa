"""PropLine (prop-line.com): fonte principal das odds do BASQUETE, pré-jogo e ao vivo (usuário, 29/12/2026: "tem que usar a propline", "limite essa chave ao basquete",
"a Odds API para cobrir algum gap"). Plano grátis: 1.000 consultas por dia (zera às 21h de Brasília); uma consulta traz a liga inteira. Uso próprio liberado; não republicar.

Cuidados medidos em 29/12/2026 com jogos reais:
- o total de UM TIME (77,5) vem com o mesmo nome do total do JOGO (165,5): vale só a linha acima de PISO;
- a mesma linha vem repetida, com preços de horas diferentes: vale a mais nova;
- ao vivo o preço renova em uns 20 s a mais de 2 min: quem chama diz a idade máxima.
Sem chave, com recusa ou com a cota no fim, casas() devolve None e quem chama usa a reserva (The Odds API, OddsPapi)."""
import gzip
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor
import fluxo
import linhas_nba

NOME, URL = "PropLine", "https://api.prop-line.com/v1/sports/"
PISO = {"basketball_nba": 170, "basketball_euroleague": 125}      # total do jogo nunca é menor; total de um time nunca chega nisso
CASAS = {"unibet": "Unibet", "betway": "Betway", "superbet_ro": "Superbet", "stoiximan": "Betano", "novibet": "Novibet", "marathon": "Marathonbet", "onexbet": "1xBet",
         "tonybet": "TonyBet", "sportium": "Sportium"}            # tantas quantas eram na The Odds API: casa demais só aumenta a chance de pegar preço errado
# SÓ ANOTADAS (usuário, 29/12/2026), na mesma consulta, sem mexer em alerta: DraftKings e FanDuel chegam em ~1 s (o mercado já mexeu?);
# BetRivers e betPARX usam a plataforma da Unibet (o preço é igual ao dela? é mais novo?). Vai só para o repositório privado.
SOMBRA = ["draftkings", "fanduel", "betrivers", "betparx"]
# Candidatas a CASA REFERÊNCIA (usuário, 29/12/2026: "colete todos os dados possíveis e escolhemos a casa referência"): também só anotadas, na mesma consulta.
# Se a consulta com elas falhar, refaz na hora com a lista de sempre e elas ficam fora por 10 min: os alertas não podem depender delas.
CANDIDATAS = ["pinnacle", "circa", "betfair_ex", "caesars", "betmgm", "bovada", "betonlineag", "hardrock", "ballybet", "unibet_ro"]
COM_CANDIDATAS = [False]          # config "propline_candidatas" (fontes.ligar)
SEM_ELAS, _VOLTAM = 600, [0.0]    # segundos fora depois de uma falha; relógio da volta


def _sombra():
    return [*SOMBRA, *CANDIDATAS] if COM_CANDIDATAS[0] and time.monotonic() >= _VOLTAM[0] else SOMBRA


ANOTA = [False]                   # config "propline_sombra" (fontes.ligar)
_ANOTADA = {}                     # liga -> relógio da última anotação
FORA = [0]                        # preços descartados porque a casa parou de oferecer
RESERVA = 2                       # consultas do dia que ficam sem usar (eram 20; usuário, 31/12/2026: "gasta toda cota na NBA"): evita a recusa por cota no zero
LIGADA = [False]                  # config "propline" (fontes.ligar)
VALE = 20                         # segundos de cada cópia
_EST = {"ate": 0.0, "resta": None}
_COPIA = {}
# SINCRONIA (usuário, 29/12/2026: "é tipo buscar um mecanismo de sincronização"): odd atrasada contra placar novo cria valor falso. O robô guarda o placar de cada volta;
# a odd de NOVA a ATRASO segundos atrás só vale se havia valor com o placar DAQUELA hora e ainda há com o de agora.
# 90 s (ele: "3 minutos é muito tempo"): em 619 jogos o lucro não piora de forma clara com o atraso, mas a casa ainda pagava a mínima em 41% dos alertas com 60 s,
# 38% com 90 s e 30% com 180 s (backtest/atraso_da_odd.py)
NOVA, ATRASO = 60, 90
# Odd com menos de NOVA segundos também é conferida com o placar da hora dela, a partir de CONFERE segundos (config "sincronia_basquete_seg"; 0 desliga). Em 619 jogos
# (backtest/sincronia_placar_odd.py), com a odd de 20, 30, 40 e 55 s: sem conferir +8,9, +4,3, -1,9 e +5,9 un; conferindo +22,4, +18,1, +13,6 e +18,8, com 35% menos alertas.
# Para não perder tanto (usuário, no mesmo dia), a exigência com o placar antigo é PISO_ANTES (2%), e o valor e a mínima são os do placar de agora: +15,1 un na média das
# 4 idades, contra +4,3 sem conferir, e só 10% menos entradas que a casa ainda pagava 30 s depois (198 -> 178). Com 0%: 186 e +12,1. Acima de NOVA segue a regra dura
CONFERE, PISO_ANTES = [15], .02
_PLACAR = {}                      # jogo -> [(hora, minutos jogados, casa, visitante)]


def _agora():
    return datetime.now(timezone.utc)


def anotar(jogo, dec, pc, pf, ha=0.0):
    """ha = há quantos segundos o placar foi lido: a hora guardada é a da leitura, não a do uso. A mesma leitura não entra duas vezes."""
    ls, hora = _PLACAR.get(jogo, []), _agora() - timedelta(seconds=ha)
    if ls and ls[-1][1:] == (dec, pc, pf) and (hora - ls[-1][0]).total_seconds() < 2:
        return
    _PLACAR[jogo] = [*ls[-19:], (hora, dec, pc, pf)]
    fluxo.placar(jogo, hora, dec, pc, pf)


def parado_ha(jogo):
    """Há quantos segundos, pelas leituras do robô, o relógio e o placar do jogo não mudam."""
    v = _PLACAR.get(jogo, [])
    k = len(v) - 1
    while k > 0 and v[k - 1][1:] == v[-1][1:]:
        k -= 1
    return (v[-1][0] - v[k][0]).total_seconds() if v else 0.0


def placar_em(jogo, hora):
    """(minutos, casa, visitante) que o robô via na hora da odd (a leitura mais perto, a até 40 s), ou None."""
    p = min(_PLACAR.get(jogo, []), key=lambda x: abs((x[0] - hora).total_seconds()), default=None)
    return p[1:] if p and abs((p[0] - hora).total_seconds()) <= 40 else None


def atrasada(g, merc, linha):
    """Hora da odd se ela já tem mais de NOVA segundos; None = é de agora."""
    h = g.get("horas", {}).get((merc, linha))
    return h if h and (_agora() - h).total_seconds() > NOVA else None


def a_conferir(g, merc, linha):
    """Hora da odd se ela já tem mais de CONFERE segundos (mesmo valendo como de agora); None = tão nova que não precisa, ou conferência desligada."""
    h = g.get("horas", {}).get((merc, linha))
    return h if h and CONFERE[0] and (_agora() - h).total_seconds() > CONFERE[0] else None


def havia_valor(chance, odd, teto=.15):
    """A odd também tinha valor com o placar da hora dela? Acima do teto é sinal de odd velha."""
    return PISO_ANTES <= chance * odd - 1 <= teto


def aviso(hora):
    s = (_agora() - hora).total_seconds()
    return f"⏱️ Odd de {s:.0f} s atrás, já conferida com o placar daquela hora. Entre só se a sua ainda pagar a mínima"


def _chave():
    return os.environ.get("PROPLINE_KEY", "").strip()


def ativa():
    return LIGADA[0] and bool(_chave()) and time.monotonic() >= _EST["ate"]


def _abrir(rota, p):
    req = urllib.request.Request(f"{URL}{rota}?{urllib.parse.urlencode(p)}", headers={"X-API-Key": _chave(), "User-Agent": "python", "Accept": "application/json", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=15) as r:   # comprimida: ~15 vezes menor; o limite é de 5 GB por dia
        corpo = r.read()
        return json.loads(gzip.decompress(corpo) if r.headers.get("Content-Encoding") == "gzip" else corpo), r.headers


def _pegar(rota, **p):
    """Resposta, ou None se não der. A chave vai no cabeçalho e nunca aparece no log."""
    if not ativa():
        return None
    c, t = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0}), time.monotonic()
    try:
        d, h = _abrir(rota, p)
    except Exception as e:
        cod = getattr(e, "code", None)
        recusa = cod in (401, 403, 429)
        c["recusas" if recusa else "falhas"] += 1
        espera = 1800 if recusa else 20 if cod is None or cod >= 500 else 60   # servidor lento ou fora: ele volta em segundos (29/12/2026, 15 falhas seguidas na NBA)
        _EST["ate"] = time.monotonic() + espera
        print(f"{NOME}: {type(e).__name__} {cod or ''}, usando a reserva por {espera} s", flush=True)
        return None
    if str(h.get("x-daily-remaining") or "").isdigit():
        _EST["resta"] = int(h["x-daily-remaining"])
        if _EST["resta"] <= RESERVA:
            _EST["ate"] = t + min(3600, float(h.get("ratelimit-reset") or 3600)) + 5
            print(f"{NOME}: consultas do dia no fim, usando a reserva", flush=True)
    c["ok"] += 1
    return d if isinstance(d, list) else None


def decimal(a):
    """Odd americana -> decimal, ou None."""
    try:
        a = float(a)
    except (TypeError, ValueError):
        return None
    return round(1 + (a / 100 if a > 0 else 100 / -a), 4) if abs(a) >= 100 else None


def fora_do_ar(m, hora):
    """A casa parou de oferecer um dos lados: ele ficou de fora da última leitura do mercado (last_seen_at mais velho que o last_update)."""
    for o in m.get("outcomes") or []:
        try:
            if o.get("last_seen_at") and (hora - datetime.fromisoformat(o["last_seen_at"].replace("Z", "+00:00"))).total_seconds() > 2:
                return True
        except (ValueError, TypeError, AttributeError):
            continue
    return False


def anotar_sombra(sk, vivos, agora):
    """Uma linha por jogo, no máximo uma vez por minuto: linha principal e idade do preço de cada casa. Um erro aqui nunca derruba o monitor."""
    pasta, t = os.environ.get("LINHAS_PASTA"), time.monotonic()
    if not pasta or not vivos or t - _ANOTADA.get(sk, -1e9) < 50:
        return
    try:
        _ANOTADA[sk], fora, regs = t, FORA[0], {}
        for k in [*CASAS, *_sombra()]:
            for i, g in converter(vivos, sk, k, agora, 900).items():
                regs.setdefault(i, (g, {}))[1][k] = g
        FORA[0] = fora                # esta conta é só dos preços usados nos alertas
        txt = ""
        for i, (j, cs) in regs.items():
            reg = {"t": _z(agora), "id": i, "liga": sk, "jogo": f"{j['casa']} x {j['fora']}", "inicio": j["inicio"], "casas": {}}
            for merc, a, b in (("totals", "over", "under"), ("spreads", "home", "away")):
                uni = linhas_nba._principal(cs.get("unibet", {}).get(merc), a, b)
                for k, g in cs.items():
                    pr = linhas_nba._principal(g[merc], a, b)
                    ig = linhas_nba._na_linha(g[merc], uni, a, b)
                    idade = lambda x, g=g, merc=merc: [*x, round((agora - g["horas"][merc, x[0]]).total_seconds())] if x else None
                    if pr:            # [linha, odd, odd, idade em segundos]; "na_unibet" = a mesma linha principal da Unibet
                        reg["casas"].setdefault(k, {})[merc] = {"principal": idade(pr), "na_unibet": idade(ig)}
            if reg["casas"]:
                txt += json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n"
        if txt:
            arq = Path(pasta) / "propline" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
            arq.parent.mkdir(parents=True, exist_ok=True)
            with arq.open("a", encoding="utf-8") as f:
                f.write(txt)
    except Exception as ex:
        print(f"PropLine, anotação: {type(ex).__name__}", flush=True)   # sem detalhes: o log é público


def _z(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def converter(eventos, sk, casa, agora, idade_max):
    """{id: jogo} de uma casa, no formato de cobertura.converter."""
    out = {}
    for e in eventos:
        if e.get("is_outright") or not e.get("home_team") or not e.get("away_team"):
            continue
        j = {"casa": e["home_team"], "fora": e["away_team"], "inicio": e["commence_time"], "h2h": {}, "totals": {}, "escanteios": {}, "spreads": {}, "parciais": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
        nova = {}                 # (mercado, linha) -> hora do preço que está valendo
        for m in next((b.get("markets") or [] for b in e.get("bookmakers") or [] if b.get("key") == casa), []):
            merc, os_ = m.get("key"), m.get("outcomes") or []
            if merc not in ("h2h", "totals", "spreads") or m.get("period") or m.get("team") or m.get("suspended_at") or len(os_) != 2:
                continue
            try:
                hora = datetime.fromisoformat(m["last_update"].replace("Z", "+00:00"))
            except (KeyError, ValueError, AttributeError):
                continue
            if (agora - hora).total_seconds() > idade_max:
                continue
            if fora_do_ar(m, hora):
                FORA[0] += 1
                continue
            lado = {("over" if merc == "totals" and o.get("name") == "Over" else "under" if merc == "totals" and o.get("name") == "Under" else o.get("side")): o for o in os_}
            a, b = ("over", "under") if merc == "totals" else ("home", "away")
            if set(lado) != {a, b}:
                continue
            x, y = decimal(lado[a].get("price")), decimal(lado[b].get("price"))
            if not x or not y or not 1 < 1 / x + 1 / y < 1.2:      # margem impossível: preços de horas diferentes
                continue
            if merc == "h2h":
                linha = None
            else:
                la, lb = lado[a].get("point"), lado[b].get("point")
                if la is None or lb is None or (la != lb if merc == "totals" else la != -lb) or merc == "totals" and la < PISO.get(sk, 0):
                    continue
                linha = float(la) + 0.0
            ordem = (hora, m.get("line_type") == "main")
            if (merc, linha) in nova and nova[merc, linha] >= ordem:
                continue
            nova[merc, linha] = ordem
            if linha is None:
                j[merc] = {a: x, b: y}
            else:
                j[merc][linha] = {a: x, b: y}
        j["horas"] = {k: x[0] for k, x in nova.items()}
        if j["h2h"] or j["totals"] or j["spreads"]:
            out[e["id"]] = j
    return out


def _odds(sk, mercados, casas, vale=None):
    if not sk.startswith("basketball_"):
        raise ValueError("a PropLine é só do basquete")
    k, t = (sk, mercados, tuple(casas)), time.monotonic()
    if k in _COPIA and t - _COPIA[k][0] < (vale or VALE):
        return _COPIA[k][1]
    ate = _EST["ate"]
    r = _pegar(f"{sk}/odds", markets=mercados, bookmakers=",".join(casas))
    if r is None and any(c in CANDIDATAS and c not in CASAS for c in casas) and t >= ate and len(casas) > len(CASAS) + 1:
        _VOLTAM[0], _EST["ate"] = time.monotonic() + SEM_ELAS, ate
        print(f"{NOME}: consulta com as candidatas falhou, segue com a lista de sempre por {SEM_ELAS // 60} min", flush=True)
        casas = [c for c in casas if c not in CANDIDATAS]
        k = (sk, mercados, tuple(casas))
        r = _pegar(f"{sk}/odds", markets=mercados, bookmakers=",".join(casas))
    if r is not None:
        _COPIA[k] = (t, r)
    return r


def casas(sk, mercado, idade_max, vale=None):
    """Ao vivo: [(casa, {id: jogo})] com o preço de agora dos jogos já começados. None = fora do ar (usar a reserva)."""
    sombra = ANOTA[0] and bool(os.environ.get("LINHAS_PASTA"))
    r, agora = _odds(sk, mercado, [*CASAS, *_sombra()] if sombra else CASAS, vale), _agora()
    if r is None:
        return None
    vivos = [e for e in r if e.get("commence_time") and datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) <= agora]
    if sombra:
        anotar_sombra(sk, vivos, agora)
        fora = FORA[0]
        fluxo.odds(sk, lambda: {k: converter(vivos, sk, k, agora, 900) for k in [*CASAS, *_sombra()]}, agora)   # a conversão roda lá dentro: um erro dela não chega aqui
        FORA[0] = fora
    return [(nome, converter(vivos, sk, k, agora, idade_max)) for k, nome in CASAS.items()]


def pre(sk, idade_max=900):
    """Antes do jogo: {id: (Pinnacle, {casa: mercados})} dos próximos 2 dias. None = fora do ar."""
    r, agora = _odds(sk, "h2h,totals,spreads", ["pinnacle", *CASAS]), _agora()
    if r is None:
        return None
    prox = [e for e in r if e.get("commence_time") and agora < datetime.fromisoformat(e["commence_time"].replace("Z", "+00:00")) <= agora + timedelta(days=2)]
    out = {i: (p, {}) for i, p in converter(prox, sk, "pinnacle", agora, idade_max).items()}
    for k, nome in CASAS.items():
        for i, m in converter(prox, sk, k, agora, idade_max).items():
            if i in out:
                out[i][1][nome] = {c: m[c] for c in ("totals", "spreads")}
    return out
