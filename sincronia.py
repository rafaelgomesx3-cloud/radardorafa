"""Leitura casada das duas casas no monitor ao vivo (pedido do usuário, 24/12/2026: "as duas têm que estar sincronizadas").

A Pinnacle entrega a MESMA cópia por ~15 min (Cache-Control max-age=905, idade no cabeçalho Age); a Unibet responde na hora.
Então: (1) a cópia da Pinnacle fica guardada até vencer, sem perguntar de novo; (2) o monitor acorda logo depois da renovação e
lê a Unibet no mesmo momento, os jogos em paralelo; (3) a idade usada na trava é a DIFERENÇA real entre os dois preços comparados;
(4) antes de o alerta sair a odd da Unibet é relida. Sem Age ou max-age na resposta nada é guardado: volta o ritmo antigo."""
import re
import time
from concurrent.futures import ThreadPoolExecutor

import coletor

VIVO = {"Futebol": f"{coletor.PIN}/sports/29/markets/live/straight", "Basquete": f"{coletor.PIN}/sports/4/markets/live/straight"}
FOLGA = 2          # segundos depois do vencimento para a cópia nova já estar no ar (medido em 24/12: 0 a 2 s)
_PIN = {}          # url -> {"d", "gerado", "vence"} em relógio monotônico
_ESPN = {}         # url -> (relógio, texto)
_VAZIA = {}        # lista da Unibet -> {"visto": última vez com jogo, "lida": última consulta que voltou vazia}
USADAS = set()     # urls de preço ao vivo da Pinnacle usadas na volta atual (decide para qual renovação acordar)


# ---------------------------------------------------------------- Pinnacle
def pin(url):
    """Consulta ao vivo da Pinnacle, reaproveitando a cópia enquanto ela vale. coletor.IDADE[url] fica com a idade de AGORA."""
    USADAS.add(url)
    c, agora = _PIN.get(url), time.monotonic()
    if c and agora < c["vence"]:
        coletor.IDADE[url] = agora - c["gerado"]
        return c["d"]
    _PIN.pop(url, None)
    d = coletor._json(url)
    if coletor.IDADE.get(url) is None:  # a 1ª resposta pode vir sem Age (idade desconhecida); a seguinte traz a idade certa
        time.sleep(1)
        d = coletor._json(url)
    idade, vale = coletor.IDADE.get(url), coletor.VALIDADE.get(url)
    if idade is not None and vale and idade < vale:
        gerado = time.monotonic() - idade
        _PIN[url] = {"d": d, "gerado": gerado, "vence": gerado + vale + FOLGA}
    return d


def gerado(url):
    c = _PIN.get(url)
    return c and c["gerado"]


def idade(url):
    """Idade da cópia guardada, ou None se não houver cópia válida."""
    g = gerado(url)
    return None if g is None else time.monotonic() - g


def recente(cfg, esporte):
    i = idade(VIVO[esporte])
    return i is not None and i <= cfg.get("aovivo_idade_max_seg", 60)


# ---------------------------------------------------------------- Unibet
def url_jogo(evento_id):
    return coletor.url_vivo([evento_id])


def lida(url):
    """Relógio monotônico em que a Unibet respondeu essa consulta (None = ainda não lida)."""
    return coletor.QUANDO.get(url)


def diferenca(esporte, *urls):
    """Segundos entre o preço da Pinnacle e o da Unibet (a consulta mais distante entre as dadas). None = não dá para saber."""
    g, ts = gerado(VIVO[esporte]), [t for t in map(lida, urls) if t is not None]
    return None if g is None or not ts else max(abs(t - g) for t in ts)


_JOGO = re.compile(r"/betoffer/event/(\d+)\.json\?")


def _grupos(urls):
    """Odds de jogos do mesmo esporte saem em consultas de até PACOTE jogos (pedido do usuário, 27/12/2026); só com o filtro de mercados ligado,
    porque a Unibet corta a resposta em 2.000 ofertas sem avisar. As outras consultas seguem uma a uma."""
    por, out = {}, []
    for u in urls:
        m = _JOGO.search(u)
        if m and "&type=" in u:
            por.setdefault(coletor._ESPORTE.get(m[1]), []).append(u)
        else:
            out.append([u])
    return out + [us[i:i + PACOTE] for us in por.values() for i in range(0, len(us), PACOTE)]


PACOTE = 3


def _em_pacote(us):
    """Uma consulta, guardada como se cada jogo tivesse sido lido sozinho. Jogo que não veio, ou resposta cortada: a leitura normal cuida."""
    ids = {_JOGO.search(u)[1]: u for u in us}
    grande = coletor.url_vivo(list(ids))
    ofertas, por = coletor._json(grande).get("betOffers", []), {}
    if len(ofertas) >= coletor.LOTE_CORTE:
        return 0
    for b in ofertas:
        por.setdefault(str(b.get("eventId")), []).append(b)
    for i, u in ids.items():
        if por.get(i):
            coletor.LIDAS[u] = {"betOffers": por[i]}
            coletor.QUANDO[u] = coletor.QUANDO.get(grande, time.monotonic())
    return sum(i in por for i in ids)


def ler_junto(url, outros):
    """Odds de um jogo agora, aproveitando a mesma consulta para até mais 2 que esta volta também deve ler (outros). É o mesmo dado, na mesma hora."""
    if url not in coletor.LIDAS and "&type=" in url:
        us = [url] + [u for u in dict.fromkeys(outros) if u != url and "&type=" in u and u not in coletor.LIDAS][:PACOTE - 1]
        if len(us) > 1:
            try:
                _em_pacote(us)
            except Exception as e:
                if getattr(e, "code", None) in coletor.RECUSAS:
                    raise  # recusou: não insiste com outra consulta em seguida
    return coletor._json(url)


UNICA = f"{coletor.KAMBI}/listView/all/all/all/all/in-play.json?lang=en_GB&market=GB&useCombined=true"


def lista_unica(futebol, basquete):
    """Futebol e basquete rolando juntos: uma consulta no lugar das listas separadas. futebol: endereço da lista; basquete: {liga: endereço}.
    Esporte que não vier nela fica sem cópia e é lido do jeito de sempre. True se serviu."""
    d = coletor._json(UNICA)
    por = {futebol: [e for e in d.get("events", []) if (e.get("event") or {}).get("sport") == "FOOTBALL"]}
    for liga, url in basquete.items():
        por[url] = [e for e in d.get("events", []) if [p.get("termKey") for p in (e.get("event") or {}).get("path", [])][:2] == ["basketball", liga]]
    for url, evs in por.items():
        if evs:
            coletor.LIDAS[url] = {"events": evs}
            coletor.QUANDO[url] = coletor.QUANDO.get(UNICA, time.monotonic())
    return all(por.values())


def adiantar(urls, maximo=6):
    """Lê várias consultas da Unibet ao mesmo tempo e guarda para esta volta (coletor.LIDAS). Falha fica para a leitura normal."""
    urls = [u for u in dict.fromkeys(urls) if u not in coletor.LIDAS]
    if not urls:
        return 0

    def ler(us):
        try:
            if len(us) == 1:
                coletor.LIDAS[us[0]] = coletor._json(us[0])
                return 1
            return _em_pacote(us)
        except Exception:
            return 0
    grupos = _grupos(urls)
    with ThreadPoolExecutor(min(maximo, len(grupos))) as ex:
        return sum(ex.map(ler, grupos))


def lista_vazia(url):
    """Lista da NBA/EuroLeague sem jogo: repete a consulta só a cada 5 min. Não perde entrada: as regras exigem 6 min jogados.
    Se teve jogo há menos de 20 min, consulta sempre (a lista pode ter vindo vazia por engano no meio do jogo)."""
    v, agora = _VAZIA.get(url), time.monotonic()
    return bool(v and agora - v["lida"] < 300 and agora - v["visto"] > 1200)


def anotar_lista(url, tem_jogo):
    agora = time.monotonic()
    v = _VAZIA.setdefault(url, {"visto": -1e9, "lida": -1e9})
    v["visto" if tem_jogo else "lida"] = agora


def nova_volta():
    coletor.LIDAS.clear()
    USADAS.clear()


# ---------------------------------------------------------------- ESPN (estatísticas do jogo)
def espn(url, pegar, vale=25):
    """As olhadas rápidas (a cada 15 s) reaproveitam a estatística lida há até 25 s."""
    c, agora = _ESPN.get(url), time.monotonic()
    if c and agora - c[0] < vale:
        return c[1]
    t = pegar(url)
    _ESPN[url] = (agora, t)
    if len(_ESPN) > 200:
        for k in [k for k, v in _ESPN.items() if agora - v[0] > 600]:
            _ESPN.pop(k)
    return t


# ---------------------------------------------------------------- ritmo
def espera(cfg, normal, dur):
    """(segundos até a próxima volta, volta com pressa?). `normal` = ritmo de sempre; `dur` = quanto dura uma volta comum.
    Pressa = preço recém-renovado: a volta vai direto para a comparação, sem as tarefas periódicas."""
    agora, limite, passo = time.monotonic(), cfg.get("aovivo_idade_max_seg", 60), cfg.get("sincronia_passo_seg", 15)
    vivas = [_PIN[u] for u in USADAS if u in VIVO.values() and u in _PIN]
    if any(agora - c["gerado"] + passo <= limite - 5 for c in vivas):
        return min(normal, passo), True
    proximas = [c["vence"] - agora for c in vivas]
    if proximas:
        p = min(proximas)
        if p <= normal + min(dur, 60):  # uma volta comum atravessaria a renovação: espera por ela
            return max(1.0, p), True
    return normal, False


# ---------------------------------------------------------------- última conferência antes do alerta
def _odd_agora(p):
    """Odd atual da Unibet para a aposta p; None = suspensa ou fora do ar. Levanta exceção se a consulta falhar."""
    u = url_jogo(p["evento_id"])
    if u not in coletor.LIDAS:
        coletor.LIDAS[u] = coletor._json(u)
    of = coletor.kambi_ofertas({"id": str(p["evento_id"]).lstrip("k"), "homeName": p["casa_time"], "awayName": p["fora_time"]}, u)
    return coletor.odd_kambi(p, of)


def _refazer(cfg, p, msg, odd, ev, dif):
    """Aposta e mensagem com a odd nova da Unibet."""
    if p["esporte"] == "Futebol":
        teto = cfg.get("linha_baixa_aposta_maxima_pct", 0.01) if "linha_principal" in p else cfg.get("aovivo_aposta_maxima_pct", 0.02)
        frac = min(ev / (odd - 1) * cfg["fracao_kelly"], teto)
        stake, txt = cfg["banca"] * frac, f"{frac * 100:.1f}% da banca = R$ {cfg['banca'] * frac:.0f}"
    else:
        un = 0.5 if ev < 0.06 or p.get("tipo") == "Remontada" else 1.0 if ev < 0.10 else 1.5
        stake = un * cfg.get("unidade", 100)
        frac, txt = stake / cfg["banca"], f"{un:g} un = R$ {stake:.0f}"
    novo = dict(p, odd=round(odd, 3), ev=round(ev, 4), stake=round(stake, 2), stake_pct=round(frac, 4), odd_antes=p["odd"], idade_justa=round(dif))
    linhas = [(f"EV {ev * 100:.1f}% · {txt}", b) if t.startswith("EV ") else
              (re.sub(r"@ [\d.]+", f"@ {odd:.2f}", t, count=1), b) if t.startswith("➡️") else (t, b) for t, b in msg]
    return novo, linhas


def reconferir(cfg, al, minimo_seg=5):
    """Relê a Unibet logo antes do envio. Mesma odd: sai como estava. Odd mudou: refaz a conta, e só sai se ainda tiver valor
    com os preços a até aovivo_idade_max_seg um do outro. Odd suspensa: segura. Devolve (alertas, segurados)."""
    limite, sai, segura, t_antes = cfg.get("aovivo_idade_max_seg", 60), [], [], {}
    for p, _ in al:
        u, eid = url_jogo(p["evento_id"]), str(p["evento_id"])
        if p.get("idade_justa") is None or not eid.lstrip("k").isdigit() or eid in t_antes or lida(u) is None:
            continue
        if time.monotonic() - lida(u) >= minimo_seg:
            t_antes[eid] = lida(u)
            coletor.LIDAS.pop(u, None)
    coletor.RELENDO[0] = True
    try:
        adiantar([url_jogo(e) for e in t_antes])
    finally:
        coletor.RELENDO[0] = False
    mudou = set()  # (jogo, mercado, lado) com linha extra segurada ou alterada: a lista "também" da mensagem ficaria errada
    grupo = lambda p: (p["evento_id"], p["mercado"], p["selecao"].rsplit(" ", 1)[0])
    for p, msg in al:
        eid = str(p["evento_id"])
        if eid not in t_antes:
            sai.append((p, msg))
            continue
        try:
            odd = _odd_agora(p)
        except Exception:
            sai.append((p, msg))  # a releitura falhou: vale a comparação já feita
            continue
        dif = p["idade_justa"] + max(0.0, lida(url_jogo(eid)) - t_antes[eid])
        if odd is not None and abs(odd - p["odd"]) < 0.0051:
            sai.append((dict(p, reconferida=True), msg))
            continue
        ev = None if odd is None else odd / p["odd_justa"] - 1
        parado = any(x in str(p["minuto"]) for x in ("intervalo", "fim do", "técnico"))
        minimo = min(p["ev"], cfg.get("aovivo_ev_minimo", 0.03) if p["esporte"] == "Futebol" or parado else cfg.get("nba_ev_rolando", 0.06))
        maximo = max(p["ev"], cfg.get("ev_maximo", 0.15))
        ok = ev is not None and dif <= limite and minimo <= ev <= maximo and cfg.get("aovivo_odd_minima", 1.5) <= odd <= cfg.get("odd_maxima", 3.5)
        if p.get("conta_el") and odd is not None and odd > p["odd"] * 1.05:
            ok = False  # a nossa conta é a do placar de antes: odd que sobe assim costuma ser ponto do adversário. A próxima volta refaz a conta
        mudou.add(grupo(p))
        print(f"reconferência Unibet: {p['jogo']} {p['selecao']} @ {p['odd']} -> " + ("suspensa" if odd is None else f"{odd:.2f} (EV {ev * 100:.1f}%, {dif:.0f} s entre as casas)")
              + (" | segue" if ok else " | segurada"), flush=True)
        if ok:
            sai.append(tuple(dict(x, reconferida=True) if i == 0 else x for i, x in enumerate(_refazer(cfg, p, msg, odd, ev, dif))))
        else:
            motivo = ("odd suspensa" if odd is None else "odd subiu, refazer a conta" if p.get("conta_el") and ev >= minimo and odd > p["odd"] * 1.05 else "preços a mais de 60 s" if dif > limite and minimo <= ev <= maximo
                      else "odd subiu demais" if ev > maximo else "odd perdeu o valor")
            # a odd anotada é a que dava para pegar na releitura (suspensa: fica a antiga, só como referência)
            nova = {} if odd is None else {"odd": round(odd, 3), "ev": round(ev, 4)}
            segura.append((dict(p, **nova, odd_antes=p["odd"], dif_casas=round(dif), releitura=motivo), msg))
    if mudou:
        sai = [(p, [x for x in msg if not x[0].startswith("➕")] if grupo(p) in mudou else msg) for p, msg in sai]
        # linha extra (sem mensagem) só entra na planilha se a principal do mesmo grupo saiu
        com_msg = {grupo(p) for p, msg in sai if msg}
        perdeu = {grupo(p) for p, msg in segura if msg}
        segura += [(dict(p, releitura="extra da principal segurada"), m) for p, m in sai if not m and grupo(p) in perdeu - com_msg]
        sai = [(p, m) for p, m in sai if m or grupo(p) not in perdeu - com_msg]
    return sai, segura


FILTRO = "releitura: "


def anotar_seguradas(avisados, segura, quase):
    """Guarda as seguradas em silêncio na planilha de quase entradas (com resultado, sem alerta, fora do lucro), uma vez por placar."""
    for p, _ in segura:
        quase(avisados, f"releitura|{p['evento_id']}|{p['mercado']}|{p['selecao']}|{p.get('placar_alerta')}", p, FILTRO + p["releitura"])


def resumo(quase, plan):
    """Linhas do relatório: quanto as seguradas teriam rendido. As que saíram numa olhada seguinte não são perda e contam à parte."""
    ps = [p for p in quase if str(p.get("filtro", "")).startswith(FILTRO)]
    out = [("", False), ("SEGURADAS NA RELEITURA DA UNIBET (não apostadas):", True)]
    if not ps:
        return out + [("  nenhuma ainda", False)]
    chave = lambda p: (p["evento_id"], p["mercado"], p["selecao"])
    saiu = {}
    for x in plan:
        saiu[chave(x)] = max(saiu.get(chave(x), ""), x.get("detectada") or "")
    depois = [p for p in ps if saiu.get(chave(p), "") > p["detectada"]]
    vistas, fora = set(), []
    for p in ps:  # a mesma aposta segurada em dois placares conta uma vez
        if p not in depois and chave(p) not in vistas:
            vistas.add(chave(p))
            fora.append(p)
    for m in sorted({p["filtro"] for p in fora}):
        g = [p for p in fora if p["filtro"] == m]
        fim = [p for p in g if p["resultado"] not in ("pendente", "sem placar")]
        v, d = sum(p["lucro_unidade"] > 0 for p in fim), sum(p["lucro_unidade"] < 0 for p in fim)
        out.append((f"  {m[len(FILTRO):]}: {v}V {d}D, {sum(p['lucro_unidade'] for p in fim):+.2f} un se tivessem sido apostadas; {len(g) - len(fim)} sem resultado", False))
    return out + [(f"  saíram numa olhada seguinte (não são perda): {len(depois)}", False)]


def liberar(avisados, antes, segura):
    """Alerta segurado não conta como avisado: a próxima olhada pode dar outra chance. `antes` = tamanho da lista antes da volta."""
    ids = {str(p["evento_id"]).lstrip("k") for p, _ in segura}
    novos = [c for c in avisados[antes:] if c.startswith("q|") or not any(i in str(c).split("|") for i in ids)]
    avisados[antes:] = novos
