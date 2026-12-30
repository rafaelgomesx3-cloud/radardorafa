"""bet365 pela MoviOdds (moviodds.com), só para CONFIRMAR o alerta da NBA e da EuroLeague ao vivo (usuário, 30/12/2026: "perto do alerta fazer umas 2 consultas da moviodds, pra confirmar o
valor"; o tempo entre elas ficou por minha conta). Plano grátis: 5.000 consultas por mês; uma traz a liga toda. Uso próprio.
EuroLeague ("ainda tem a euroleague"): nome da liga e dos times conferidos em 30/12/2026 nos 5 jogos do dia (APELIDO = o que não batia sozinho).
Os intervalos e o mínimo foram medidos só na NBA.

1ª consulta com o alerta pronto; ele sai na hora, confirmado ou não (usuário, 30/12/2026: "reduzir esse tempo pra pegar valor melhor"). Sem confirmar, a 2ª é
DEPOIS do envio, a partir de 8 s, na volta seguinte do monitor: o resultado fica só na planilha; nenhuma 2ª mensagem vai ao Telegram (usuário, 30/12/2026: "não precisa", "fica muito extensa a msg"). NÃO SEGURA alerta nenhum: diz na mensagem e marca na planilha (campo "movi"), para
medir quem ganha mais. Medido em 270 oportunidades não confirmadas de 29/12: aos 8 s ela confirma 30; com a de 20 s, 46.
A 3ª saiu em 30/12/2026: refeito no ritmo real das voltas (18 e 36 s depois), de 31 não confirmados 5 viraram na 2ª e nenhum na 3ª.
APOIO ("o the odds api fica no suporte tb"): se a MoviOdds não responde ou não tem o preço, 1 crédito da The Odds API e a mediana das outras casas, na NBA até a
parte do dia (pode_apoio), 40% deles da EuroLeague (PARTE_ODDS_EL). Também logo depois do envio quando a bet365 não confirma. Sem nada disso, o alerta sai como sempre.
Mínimo de 3% (usuário: "não ficar trocando dinheiro com o mercado"): em 29/12, onde o mercado via 1 a 3%, o mesmo bilhete valia -2 a -4% de 1 a 3 min depois; onde bet365
e outras casas viam 3% ou mais, +4% (só 4 jogos).
A bet365 NÃO se mexe antes das outras casas: aqui ela é um preço fresco (~4 s), não um sinal.
A planilha é pública: guarda só o valor calculado; a linha e as odds da bet365 vão para o repositório privado (fluxo.py)."""
import calendar
import gzip
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import NormalDist, median

import analista
import coletor
import fluxo
import movi_ws
import odd_propria

NOME, URL, EL = "MoviOdds", "https://moviodds.com/odds?in_play=1&", "basketball_euroleague"
LIGAS = {"basketball_nba": ("league=NBA", "NBA"), EL: ("league=Euroleague", "EuroLeague")}
APELIDO = {"Armani Olimpia Milan": ("Milano", "Olimpia Milan", "Armani Milan"), "Crvena Zvezda Meridianbet Belgrade": ("Crvena Zvezda", "Red Star")}      # outros nomes do mesmo time
ESPERAS, PRAZO, VELHA = (8,), 3, 60      # segundos depois do envio: a partir de quando sai a 2ª consulta, na volta seguinte do monitor; limite de cada resposta; sem ver o jogo há mais que isso, não vale
# COTA: plano Lite desde 31/12/2026, 1.000 consultas por dia ("pode gastar os 1000"). O preço vem pela ligação direta (movi_ws.py), que não gasta: isto é a reserva para
# quando ela cai. O site não diz a que horas o dia vira: contamos das 9h às 9h de Brasília e paramos antes dos 1.000. A confirmação dos alertas vem primeiro.
ARQ = Path(__file__).resolve().parent / "dados" / "movi_cota.json"
INICIO, JA, DIAS, LIMITE = datetime(2026, 12, 31, 12, tzinfo=timezone.utc), 0, 1, 950
POR_DIA = 100                        # guardadas por dia para confirmar os alertas
TETO_FUT = 500                       # do mesmo dia, no máximo isto para os cantos do futebol (cantos_movi.py; usuário, 31/12/2026): sobram sempre 450 para o basquete
# "Jogue 40% da cota do The Odds API para a EuroLeague, pra dar uma folga pra bet" (usuário, 30/12/2026): lá a 2ª opinião vem dos créditos e a bet365 fica com 1/3 da sobra, não metade.
PARTE_EL, PARTE_ODDS_EL, TETO_EL = 1 / 3, .4, 17      # da sobra da bet365; dos créditos que restam no mês; créditos por dia de EuroLeague (o que não couber volta para a NBA)
_EST = {"ate": 0.0}
_FILA = []                           # [aposta, hora do envio, próxima consulta]
_COPIA = {}                          # The Odds API: a mesma resposta serve por 20 s
_N = NormalDist()


def _chave():
    return os.environ.get("MOVIODDS_KEY", "").strip()


def _agora():
    return datetime.now(timezone.utc)


def cota():
    """{"ciclo", "gastas" (basquete), "fut" (futebol), "dia", "caca" (hoje), "pode" (caça de hoje)}. O dia vira às 9h de Brasília, para não cortar a noite ao meio."""
    agora = _agora()
    n = max(0, (agora - INICIO).days // DIAS)
    ini, dia = INICIO + timedelta(days=DIAS * n), f"{agora - timedelta(hours=12):%Y-%m-%d}"
    try:
        c = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    if c.get("ciclo") != f"{ini:%Y-%m-%d}":
        c = {"ciclo": f"{ini:%Y-%m-%d}", "gastas": 0 if n else JA, **{k: c[k] for k in ("pinn",) if k in c}}      # a conta da PinnOdds mora no mesmo arquivo
    if c.get("dia") != dia:
        faltam = max(1, (ini + timedelta(days=DIAS) - agora).days + 1)
        c.update(dia=dia, caca=0, caca_el=0, apoio=0, pode=max(0, (LIMITE - c["gastas"] - POR_DIA * faltam) // faltam))
    c.setdefault("fut", 0)
    return c


def livres(c):
    """Quantas ainda cabem hoje além das guardadas para confirmar, já descontado o que o futebol gastou."""
    return LIMITE - POR_DIA - c["gastas"] - c["fut"]


def gastar_futebol():
    """Conta uma consulta dos cantos, se couber no teto dele e no do dia. Não mexe na conta do basquete."""
    c = cota()
    if c["fut"] >= TETO_FUT or livres(c) <= 0:
        return False
    c["fut"] += 1
    ARQ.write_text(json.dumps(c), encoding="utf-8")
    return True


def sobra(sk="basketball_nba", guarda=0):
    """Dá para gastar mais uma, além da confirmação, hoje? A EuroLeague, que joga antes, fica no máximo com PARTE_EL. guarda = o que esta conta deixa para os alertas."""
    c = cota()
    return c["caca"] < c["pode"] - guarda and livres(c) > 0 and (sk != EL or c.get("caca_el", 0) < c["pode"] * PARTE_EL)


def _contar(caca, sk="basketball_nba"):
    c = cota()
    c["gastas"] += 1
    c["caca"] += caca
    c["caca_el"] = c.get("caca_el", 0) + (caca and sk == EL)
    ARQ.write_text(json.dumps(c), encoding="utf-8")


def _abrir(sk):
    req = urllib.request.Request(URL + LIGAS[sk][0], headers={"X-API-Key": _chave(), "User-Agent": "python", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)


def _ler(sk, caca=False, direto=True):
    """A resposta, ou None. A chave vai no cabeçalho e nunca aparece no log. Com a ligação direta de pé (movi_ws.py), vem da memória e não gasta a cota."""
    d = movi_ws.resposta(sk) if direto else None
    if d:
        return d
    if not _chave() or time.monotonic() < _EST["ate"] or livres(cota()) <= -POR_DIA:
        return None
    c = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    _contar(caca, sk)                    # antes de pedir: se o robô cair no meio, sobra conta a mais, nunca a menos
    try:
        d = _abrir(sk)
        c["ok"] += 1
        if not isinstance(d, dict):
            return None
        fluxo.leitura365(sk, d)
        return d
    except Exception as e:
        cod = getattr(e, "code", None)
        recusa = cod in (401, 403, 429)
        c["recusas" if recusa else "falhas"] += 1
        _EST["ate"] = time.monotonic() + (1800 if recusa else 20)
        print(f"{NOME}: {type(e).__name__} {cod or ''}, alerta segue sem a confirmação", flush=True)
        return None


def _hora(x):
    return datetime.fromisoformat(x[:19] + "+00:00")


def _apelido(nome):
    return nome.split(" ", 1)[-1].strip().lower()        # "POR Trail Blazers" -> "trail blazers"


def mesmo_time(nosso, deles):
    """Pelo nosso nome ou por um dos outros nomes do time (APELIDO). Quem chama confere sempre os DOIS times do jogo."""
    return any(analista.casar(n, [deles], .6) for n in (nosso, *APELIDO.get(nosso, ())))


def _mesmo(sk, nosso, deles):
    return mesmo_time(nosso, deles) if sk == EL else nosso.lower().endswith(_apelido(deles))


def preco(d, casa, fora, merc, sk="basketball_nba"):
    """(linha, odd, odd, idade em segundos) da bet365: Over/Under, ou mandante/visitante com a linha do mandante. None sem jogo, sem os dois lados ou suspensa."""
    j = next((m for m in d.get("matches") or [] if m.get("in_play") and _mesmo(sk, casa, m["home"]) and _mesmo(sk, fora, m["away"])), None)
    if not j or not j.get("last_live_seen") or not d.get("server_time") or (_hora(d["server_time"]) - _hora(j["last_live_seen"])).total_seconds() > VELHA:
        return None
    tot, lados = merc == "totals", {}
    for q in j.get("quotes") or []:
        if q.get("group_id") != "112" or q.get("line") != ("Total" if tot else "Line") or q.get("suspended") or q.get("handicap") is None or not q.get("odds_dec"):
            continue
        lados["a" if q["side"] == ("Over" if tot else j["home"]) else "b"] = float(q["handicap"]), float(q["odds_dec"])
    if set(lados) != {"a", "b"}:
        return None
    (la, a), (lb, b) = lados["a"], lados["b"]
    idade = max(0.0, (_hora(d["server_time"]) - _hora(j["last_live_seen"])).total_seconds())
    return (la, a, b, idade) if la == (lb if tot else -lb) and 1 < 1 / a + 1 / b < 1.2 else None


def centro(p, linha):
    """O que esta casa espera no fim: soma dos pontos, ou vantagem do mandante."""
    l, a, b = p[:3]
    tot, el = linha["mercado"] == "totals", linha["sport_key"] == EL
    tipo = "total" if tot else "hcp"
    # chance_basquete soma MAIS_EL, que corrige a NOSSA projeção: num preço de mercado, tira antes
    return (l if tot else -l) - (odd_propria.MAIS_EL[tipo] if el else 0) + odd_propria.margem(tipo, linha["quartos"], el) * _N.inv_cdf((1 / a) / (1 / a + 1 / b))


def valor(centro, linha):
    """Valor da odd do alerta se este for o centro justo."""
    tot, quartos, alvo = linha["mercado"] == "totals", linha["quartos"], float(linha["selecao"].split()[-1])
    tipo, primeiro = "total" if tot else "hcp", linha["selecao"].startswith("Over" if tot else linha["casa_time"])
    n = odd_propria.chance_basquete(tipo, centro, alvo if tot or primeiro else -alvo, quartos, linha["sport_key"] == EL)
    return (n if primeiro else 1 - n) * linha["odd"] - 1


def _olhar(linha, vez):
    """(respondeu?, valor ou None)"""
    d = _ler(linha["sport_key"])
    if d is None:
        return False, None
    p = preco(d, linha["casa_time"], linha["fora_time"], linha["mercado"], linha["sport_key"])
    v = valor(centro(p, linha), linha) if p else None
    fluxo.bet365(linha, vez, p, v)
    return True, None if v is None else round(v, 4)


def _apoio(linha):
    """Valor pela mediana das outras casas na The Odds API (1 crédito), ou None: sem crédito para hoje ou com menos de 3 casas."""
    import el_vivo
    import linhas_nba
    import nba_pre
    merc, cs, conta = linha["mercado"], {}, "apoio_el" if linha["sport_key"] == EL else "apoio"
    if not nba_pre._chave() or not pode_apoio(linha["sport_key"]):
        return None
    c = cota()
    c[conta] = c.get(conta, 0) + 1
    ARQ.write_text(json.dumps(c), encoding="utf-8")
    for casa, g in el_vivo.achar(el_vivo._casas(_COPIA.setdefault((linha["sport_key"], merc), {"t": -1e9, "jogos": []}), linha["sport_key"], merc, LIGAS[linha["sport_key"]][1], el_vivo.RESERVA), linha["casa_time"], linha["fora_time"], merc):
        p = linhas_nba._principal(g[merc], *(("over", "under") if merc == "totals" else ("home", "away")))
        marca = casa.split(" (")[0]                  # Unibet e Unibet (Suécia) dão o mesmo preço: um voto só
        if p and marca != linha["casa"]:
            cs[marca] = centro(p, linha)
    return round(valor(median(cs.values()), linha), 4) if len(cs) >= 3 else None


def _gratis(linha):
    """Valor pela mediana das outras casas na leitura da PropLine que o monitor já fez (até 60 s), sem gastar crédito; None com menos de 3 casas independentes."""
    import consenso
    import linhas_nba
    import propline
    sk, merc, cs, agora = linha["sport_key"], linha["mercado"], {}, propline._agora()
    t, r = max(((v[0], v[1]) for k, v in propline._COPIA.items() if k[0] == sk), key=lambda x: x[0], default=(None, None))
    if not r or time.monotonic() - t > 60:
        return None
    propria = consenso._grupo(next((k for k, n in propline.CASAS.items() if n == linha["casa"]), linha["casa"]))
    antes = propline.FORA[0]
    for k in [*propline.CASAS, *propline._sombra()]:
        for g in propline.converter(r, sk, k, agora, 60).values():
            p = linhas_nba._principal(g.get(merc), *(("over", "under") if merc == "totals" else ("home", "away")))
            if p and consenso._grupo(k) != propria and analista.casar(linha["casa_time"], [g["casa"]], .6) and analista.casar(linha["fora_time"], [g["fora"]], .6):
                cs[consenso._grupo(k)] = centro(p, linha)
    propline.FORA[0] = antes         # esta conta é só dos preços usados nos alertas
    return round(valor(median(cs.values()), linha), 4) if len(cs) >= 3 else None


def _outras(cfg, linha):
    """O que as outras casas acham. CRÉDITO SÓ NA DÚVIDA (usuário, 30/12/2026: "consulta inteligente com esses 15 créditos, não gastar à toa"): primeiro a PropLine, de graça;
    a The Odds API entra se ela não tem 3 casas ou se o valor ficou entre zero e o mínimo."""
    v = _gratis(linha)
    if not cfg.get("movi_apoio", False) or v is not None and not 0 <= v < cfg.get("movi_minimo", .03):
        return v
    pago = _apoio(linha)
    return v if pago is None else pago


def _vale(cfg, linha):
    return cfg.get("movi_confirma", False) and linha.get("sport_key") in LIGAS and linha.get("mercado") in ("totals", "spreads")


def confirmar(cfg, linha, linhas):
    """A mensagem com o que a bet365 (ou as outras casas) e a Pinnacle acham do valor."""
    if not _vale(cfg, linha):
        return linhas
    import pinnodds
    out = _confirmar(cfg, linha, linhas)
    p = pinnodds.opinar(cfg, linha)
    return [*out, p] if p else out


def _confirmar(cfg, linha, linhas):
    """A mensagem com o aviso da bet365 (ou das outras casas). Marca linha["movi"]. Um erro aqui nunca segura o alerta."""
    if not _vale(cfg, linha):
        return linhas
    vs, minimo, fonte = [], cfg.get("movi_minimo", .03), "bet365"
    try:
        import pinnodds
        pinnodds.junto(cfg, True)         # a Pinnacle no mesmo instante, em paralelo: ninguém espera por ela
        if linha.get("odd_minima"):       # a própria bet365 gerou: quem confere são as outras casas; aqui só o que é de graça, para não atrasar
            import fonte365
            vs, fonte = [_gratis(fonte365.real(linha))], "outras casas"
            linha["movi"] = {"confirma": None, "fonte": fonte, "valores": []}
        elif _chave():
            respondeu, v = _olhar(linha, 1)
            vs = [v] if respondeu else []
        if not any(v is not None for v in vs) and not linha.get("odd_minima"):
            v = _gratis(linha)
            if v is None and cfg.get("movi_apoio", False):
                v = _apoio(linha)
            if v is not None:
                vs, fonte = [v], "outras casas"
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}, alerta segue", flush=True)
    if not vs or vs[0] is None:
        return linhas
    ok, quem = vs[0] >= minimo, "A bet365" if fonte == "bet365" else "O preço das outras casas"
    linha["movi"] = {"confirma": ok, "fonte": fonte, "valores": vs}
    return [*linhas, (f"✅ {quem} confirma o valor" if ok else f"⚠️ {quem} não confirma o valor", False)]


def pode_apoio(sk="basketball_nba"):
    """Cabe mais um crédito da The Odds API nesta liga hoje? 40% do que resta é da EuroLeague, dividido pelos dias em que ela joga até a renovação; o resto, da NBA. O saldo dividido pelos dias até a renovação, no dia 1º (usuário, 30/12/2026: "em torno de 17 créditos por dia", "pode usar na NBA")."""
    import el_vivo
    d, c, resta = _agora(), cota(), el_vivo._ODDS["resta"]
    n, m = c.get("apoio", 0), c.get("apoio_el", 0)
    dias = calendar.monthrange(d.year, d.month)[1] - d.day + 1
    tem = 16 * dias if resta is None else max(0, resta - el_vivo.RESERVA + n + m)
    dia = lambda x: (x - timedelta(hours=3)).date()
    joga = len({dia(j[2]) for j in el_vivo._AGENDA["jogos"] if dia(d) <= dia(j[2]) and (j[2].year, j[2].month) == (d.year, d.month)})
    el = min(tem * PARTE_ODDS_EL, TETO_EL * joga)
    if sk == EL:
        return m < (el // joga if joga else 0)
    # "As sobras do dia da EuroLeague, tudo para a NBA" (usuário, 30/12/2026): acabados os jogos dela hoje, o que ela não usou é da NBA (a sobra da bet365 já é uma conta só)
    hoje = [j[2] for j in el_vivo._AGENDA["jogos"] if dia(j[2]) == dia(d)]
    acabou = hoje and all(d - x > timedelta(hours=2, minutes=30) for x in hoje)
    return n < (tem - el) // dias + (max(0, el // joga - m) if acabou and joga else 0)


def depois(cfg, enviadas):
    """Logo depois do envio, para o que a bet365 não confirmou: o que as outras casas acham (_outras); e entra na fila da bet365 (rodada)."""
    for p in enviadas:
        if not _vale(cfg, p) or not p.get("movi") or p["movi"]["confirma"] or not p.get("odd_minima") and p["movi"]["fonte"] != "bet365":
            continue
        if not p.get("odd_minima") and (p["sport_key"] != EL or not cfg.get("movi_apoio", False)):  # na EuroLeague, a 2ª opinião é a das outras casas; gerado pela bet365: perguntar a ela de novo não confirma nada
            _FILA.append([p, time.monotonic(), 2])
        try:
            import fonte365
            v = _outras(cfg, fonte365.real(p))
            if v is not None:
                p["movi"]["outras"] = v
        except Exception as ex:
            print(f"{NOME}, outras casas: {type(ex).__name__}", flush=True)


def rodada(cfg):
    """Uma por volta do monitor, sem esperar parado (os outros jogos continuam sendo lidos): a 2ª consulta do que está na fila. Devolve as apostas que mudaram, para salvar."""
    mudou = []
    for item in list(_FILA):
        p, t, vez = item
        if time.monotonic() - t < ESPERAS[vez - 2]:
            continue
        item[2] += 1
        try:
            _, v = _olhar(p, vez)
            if v is not None:
                p["movi"]["valores"].append(v)
                p["movi"]["depois"] = v >= cfg.get("movi_minimo", .03)     # à parte: "confirma" é o que se sabia na hora do alerta
                mudou.append(p)
                if p["movi"]["depois"]:
                    item[2] = 9
        except Exception as ex:
            print(f"{NOME}, depois do envio: {type(ex).__name__}", flush=True)
        if item[2] > len(ESPERAS) + 1:
            _FILA.remove(item)
    return mudou
