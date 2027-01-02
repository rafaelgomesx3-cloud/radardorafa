"""Nossa API de odds grátis (sem cota): Pinnacle (referência sharp) + Kambi (Unibet/LeoVegas, onde apostar).

Mercados:
  1x2 e gols (total)          -> preço justo da Pinnacle (Shin), odd da Kambi
  chutes ao gol e finalizações -> preço justo do nosso modelo (histórico de chutes, football-data.co.uk), odd da Kambi
Saída no mesmo formato das apostas do bot.py, para o site, o analista, a planilha e o Telegram.
Fontes não oficiais (endpoints públicos dos sites): podem mudar ou bloquear sem aviso; se falharem, o bot segue só com a The Odds API.
"""
import csv
import io
import json
import math
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import escada_pin
import ferias

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}
PIN = "https://guest.api.arcadia.pinnacle.com/0.1"
KAMBI = "https://eu-offering-api.kambicdn.com/offering/v2018/ub"
TZ_BR = timezone(timedelta(hours=-3))

# campeonatos acompanhados: nome, id na Pinnacle, caminho na Kambi, chave da The Odds API (p/ analista/ESPN), código football-data
LIGAS = [
    ("Premier League", 1980, "football/england/premier_league", "soccer_epl", "E0"),
    ("Championship", 1977, "football/england/the_championship", "soccer_efl_champ", "E1"),
    ("La Liga", 2196, "football/spain/la_liga", "soccer_spain_la_liga", "SP1"),
    ("Serie A (Itália)", 2436, "football/italy/serie_a", "soccer_italy_serie_a", "I1"),
    ("Bundesliga", 1842, "football/germany/bundesliga", "soccer_germany_bundesliga", "D1"),
    ("Ligue 1", 2036, "football/france/ligue_1", "soccer_france_ligue_one", "F1"),
    ("Eredivisie", 1928, "football/netherlands/eredivisie", "soccer_netherlands_eredivisie", "N1"),
    ("Primeira Liga", 2386, "football/portugal/primeira_liga", "soccer_portugal_primeira_liga", "P1"),
    ("Pro League (Bélgica)", 1817, "football/belgium/jupiler_pro_league", "soccer_belgium_first_div", "B1"),
    ("Süper Lig", 2592, "football/turkey/super_lig", "soccer_turkey_super_league", "T1"),
    ("Premiership (Escócia)", 2421, "football/scotland/scottish_premiership", "soccer_spl", "SC0"),
    ("Brasileirão Série A", 1834, "football/brazil/brasileirao_serie_a", "soccer_brazil_campeonato", None),
    ("Liga Profesional (Argentina)", 210697, "football/argentina/liga_profesional", "soccer_argentina_primera_division", None),
    ("MLS", 2663, "football/usa/mls", "soccer_usa_mls", None),
    ("Liga MX", 2242, "football/mexico/liga_mx", "soccer_mexico_ligamx", None),
    ("Champions League", 2627, "football/champions_league", "soccer_uefa_champs_league", None),
    ("Europa League", 2630, "football/europa_league", "soccer_uefa_europa_league", None),
    ("Conference League", 214101, "football/conference_league", "soccer_uefa_europa_conference_league", None),
    ("Libertadores", 1875, "football/copa_libertadores", "soccer_conmebol_copa_libertadores", None),
    ("Liga Saudita", 10419, "football/saudi_arabia/professional_league", "soccer_saudi_arabia_pro_league", None),  # 31/12/2026, pedido do usuário
    # 22/12/2026: 2ª divisão alemã e copas dos 10 países de liga mais forte (no fim: as ligas principais são coletadas antes)
    ("2. Bundesliga", 1843, "football/germany/2__bundesliga", "soccer_germany_bundesliga2", "D2"),
    ("FA Cup", 1979, "football/england/fa_cup", "soccer_fa_cup", None),
    ("Copa da Liga Inglesa", 1982, "football/england/efl_cup", "soccer_england_efl_cup", None),
    ("Copa do Rei", 2462, "football/spain/copa_del_rey", "soccer_spain_copa_del_rey", None),
    ("Copa da Itália", 2147, "football/italy/coppa_italia", "soccer_italy_coppa_italia", None),
    ("Copa da Alemanha", 2067, "football/germany/dfb_pokal", "soccer_germany_dfb_pokal", None),
    ("Copa da França", 2032, "football/france/coupe_de_france", "soccer_france_coupe_de_france", None),
    ("Taça de Portugal", 2384, "football/portugal/taca_de_portugal", "soccer_portugal_taca", None),
    ("Copa da Holanda", 1930, "football/netherlands/knvb_beker", "soccer_netherlands_knvb_beker", None),
    ("Copa do Brasil", 1833, "football/brazil/copa_do_brasil", "soccer_brazil_copa_do_brasil", None),
    ("Copa da Bélgica", 1819, "football/belgium/beker_van_belgie", "soccer_belgium_cup", None),
    ("Copa da Turquia", 2586, "football/turkey/turkiye_kupasi", "soccer_turkey_cup", None),
]
# copas nacionais: param por semanas, e a Pinnacle responde 401 para liga parada. Várias recusas seguidas ligariam a pausa de
# proteção e tirariam as ligas principais do ar; por isso o monitor só consulta a Pinnacle se a Unibet tiver jogo perto.
COPAS = {l[3] for l in LIGAS[[l[3] for l in LIGAS].index("soccer_fa_cup"):]}
SO_COM_JOGO = COPAS | {"soccer_germany_bundesliga2"}
SEM_ODDS_API = {"soccer_portugal_taca", "soccer_netherlands_knvb_beker", "soccer_brazil_copa_do_brasil", "soccer_belgium_cup", "soccer_turkey_cup"}
_COM_JOGO = {}  # caminho na Kambi -> (hora, inícios dos jogos)
_LISTA_FALHOU = set()  # caminhos cuja última lista falhou (agenda.py não confia nelas)


def jogo_perto(kpath, horas=48, na_duvida=False):
    """A Unibet tem jogo desta liga nas próximas `horas`? (lista guardada por 3 h). na_duvida: resposta se a Unibet falhar."""
    t = time.monotonic()
    if kpath not in _COM_JOGO or t - _COM_JOGO[kpath][0] > VAZIA_SEG:
        volta = ferias.dormindo(kpath)
        if volta:  # campeonato de férias: não pede a lista até 1 dia antes do primeiro jogo
            _LISTA_FALHOU.discard(kpath)
            _COM_JOGO[kpath] = (t, [volta.isoformat()])
            return False
        try:
            ini = [e["start"] for e in kambi_eventos(kpath) if e.get("homeName") and e.get("awayName")]
            _LISTA_FALHOU.discard(kpath)
        except EmDescanso:
            _LISTA_FALHOU.add(kpath)
            return na_duvida
        except Exception as e:
            (_LISTA_FALHOU.discard if getattr(e, "code", None) == 404 else _LISTA_FALHOU.add)(kpath)
            if na_duvida and getattr(e, "code", None) != 404:  # 404 = sem jogos; o resto é falha e não prova nada
                return True
            ini = []
        if kpath not in _LISTA_FALHOU:
            ferias.anotar(kpath, ini)
        _COM_JOGO[kpath] = (t, ini)
    agora = datetime.now(timezone.utc)
    return any(agora < datetime.fromisoformat(i.replace("Z", "+00:00")) <= agora + timedelta(hours=horas) for i in _COM_JOGO[kpath][1])
# basquete: mesmo formato (sem código football-data)
LIGAS_BASQ = [
    ("NBA", 487, "basketball/nba", "basketball_nba", None),
    ("EuroLeague", 382, "basketball/euroleague", "basketball_euroleague", None),
]
PERFIL_BASQ = {"NBA": "nba", "EuroLeague": "euroleague"}
PIN_ID = {}  # evento_id -> id do jogo na Pinnacle, da última coleta (oddspapi.py reconfere o preço)
SEM_REFERENCIA = set()  # ligas em que a Pinnacle recusou a última coleta e nada cobriu
METODO_BTTS = []  # jogos que passaram no método Ambas Marcam (com ou sem valor na Kambi): o bot busca odds melhores
AGENDA = []  # início de todos os jogos vistos na última coleta (reserva de créditos da noite)
AGENDA_COMPLETA = False  # False se alguma liga falhou: aí a reserva da noite fica no padrão
ESCANTEIOS_PIN = []  # total de escanteios com preço justo da Pinnacle e sem valor na Kambi (3ª prioridade da cota extra)
QUASE_VALOR = []  # seleções com preço justo da Pinnacle em que a Kambi ficou um pouco abaixo do EV mínimo


# ritmo do monitor ao vivo: jogos em andamento vistos na volta e se alguma fonte de odds falhou (aovivo.pausa decide a espera)
RITMO = {"jogos": 0, "falha": False}


# proteção contra bloqueio: se a fonte recusar (401/403/429/451), o robô para de consultá-la por um tempo, que dobra a cada
# nova recusa (1, 2, 4... até 30 min). 429 (excesso de consultas) para na hora; as outras, na 2ª recusa seguida.
RECUSAS = (401, 403, 429, 451)
_FONTE = {}   # fonte -> {"seguidas": n, "ate": relógio monotônico até quando fica em descanso}
_SAUDE = {}   # fonte -> contagem desde a última gravação

# 401 da Pinnacle (causa achada em 21/12/2026): a API só responde sem autorização quando a Cloudflare tem uma cópia guardada
# (até 15 min). Sem cópia, a consulta chega à origem e volta 401 "No authorization token provided". Acontece mais em liga
# parada, que quase ninguém abre: por isso liga sem jogos fica VAZIA_SEG sem ser consultada pelos favoritos.
VAZIA_SEG = 3 * 3600
_VAZIAS = {}  # id da liga na Pinnacle -> relógio monotônico em que foi vista sem jogos


def marcar_vazia(liga_id, vazia=True):
    if vazia:
        _VAZIAS[liga_id] = time.monotonic()
    else:
        _VAZIAS.pop(liga_id, None)


def liga_vazia(liga_id):
    return liga_id in _VAZIAS and time.monotonic() - _VAZIAS[liga_id] < VAZIA_SEG


class EmDescanso(RuntimeError):
    pass


class SemLeitura(EmDescanso):
    """Pré-jogo do basquete no modelo novo fora da vez de gastar crédito: é o normal, não é falha."""


def _fonte(url):
    return "Pinnacle" if url.startswith(PIN) else "Unibet (Kambi)" if url.startswith(KAMBI) else "outras"


VALIDADE = {}  # url -> por quantos segundos a cópia vale (max-age)
QUANDO = {}  # url da Unibet -> relógio monotônico da última resposta (sincronia.py mede a diferença entre as casas)
LIDAS = {}  # url da Unibet -> resposta já lida nesta volta do monitor ao vivo (vazio nos outros robôs)
IDADE = {}  # url -> segundos desde que a fonte gerou a resposta (None = não informou)


def _idade(h):
    """Idade da resposta em segundos. A Pinnacle entrega cópias guardadas por até 15 min: preço velho cria EV falso."""
    # só o Age vale. Sem ele a idade é DESCONHECIDA: visto em 24/12/2026, a 1ª resposta veio sem Age e com Last-Modified de "agora",
    # e 11 s depois a mesma cópia se declarou com 756 s
    try:
        return max(0.0, float(h["Age"]))
    except (TypeError, ValueError, KeyError):
        return None


def _validade(h):
    """Por quantos segundos a cópia vale (max-age), ou None."""
    m = re.search(r"max-age=(\d+)", h.get("Cache-Control") or "")
    return int(m.group(1)) if m else None


_FRESCO = {}  # esporte -> última situação avisada no log


def preco_fresco(cfg, idade, esporte):
    """Trava de todos os alertas ao vivo que usam a Pinnacle: o preço justo tem que ter sido gerado há pouco."""
    ok = idade is not None and idade <= cfg.get("aovivo_idade_max_seg", 60)
    if _FRESCO.get(esporte) != ok:
        _FRESCO[esporte] = ok
        print(f"{datetime.now(timezone.utc):%H:%M} preço da Pinnacle ({esporte}): " + ("recente, alertas liberados" if ok else "antigo, alertas em espera")
              + ("" if idade is None else f" ({idade:.0f} s)"), flush=True)
    return ok


_ESPORTE = {}      # id do jogo na Unibet -> esporte, aprendido das listas (só para a contagem por tipo)
CHEIOS = set()     # ids dos jogos de basquete que já usaram as vagas do ao vivo: a leitura deles é contada à parte
RELENDO = [False]  # releitura antes do alerta em curso (sincronia.reconferir)
_NOMES = {"football": "futebol", "basketball": "basquete", "tennis": "tênis", "esports": "cs2"}


def somar(campo, nome, f="Unibet (Kambi)"):
    """Contagem por tipo de consulta ("tipos") e de alertas enviados ("alertas"), guardada junto com a saúde das fontes."""
    d = _SAUDE.setdefault(f, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0}).setdefault(campo, {})
    d[nome] = d.get(nome, 0) + 1


def tipo_consulta(url, d=None):
    """Que consulta à Unibet é esta: lista ao vivo, lista de tênis, agenda das ligas ou odds de um jogo."""
    caminho = url[len(KAMBI):].split("?")[0]
    if caminho.startswith("/listView/"):
        esporte = _NOMES.get(caminho.split("/")[2].split(".")[0], "outro")
        if len(_ESPORTE) > 5000:
            _ESPORTE.clear()
        for e in (d or {}).get("events", []):
            v = e.get("event") or {}
            _ESPORTE[str(v.get("id"))] = _NOMES.get(str(v.get("sport", "")).lower(), "outro") if caminho.startswith("/listView/all/") else esporte
        return "lista tênis" if caminho == "/listView/tennis.json" else "lista ao vivo única" if caminho.startswith("/listView/all/") else f"lista ao vivo {esporte}" if "in-play" in caminho else f"agenda {esporte}"
    if RELENDO[0]:
        return "releitura antes do alerta"
    i = caminho.rsplit("/", 1)[-1].split(".")[0]
    if "," in i:
        return "odds em pacote"
    return f"odds {_ESPORTE.get(i, 'outro')}" + (" (vagas cheias)" if i in CHEIOS else "")


# HTTP 410 da Unibet (22 e 26/12/2026): às vezes o servidor de entrega que atende a máquina responde 410 vazio a TUDO, da primeira à
# última consulta, e a rodada seguinte volta ao normal. O robô do pré-jogo espera e tenta de novo a mesma consulta (conexão nova) antes
# de seguir, no máximo uma vez por rodada; se continuar, ou no monitor após 5 seguidas, a Unibet descansa em vez de ser consultada à toa.
ESPERAS_410 = []          # segundos entre as tentativas; vazio = não espera (monitor, varredura e revisão da escalação)
DESCANSO_410 = [180]      # descanso depois de falhar; o robô do pré-jogo usa o resto da rodada
SEGUIDAS_410 = 5
ESPEROU = [0.0]           # segundos gastos nas esperas (não contam no limite de tempo da coleta)
_SEM_JOGOS = {}           # lista de liga que respondeu 404 -> relógio monotônico: não é pedida de novo por SEM_JOGOS_SEG
SEM_JOGOS_SEG = 600


# Unibet recusou no pré-jogo: PARA tudo do pré-jogo nela e avisa o dono por e-mail; só volta quando ele decidir (pedido do usuário, 27/12/2026:
# "recusou, você me consulta e pausa até eu decidir"). Voltar = apagar dados/unibet_pausa.json do repositório. O monitor ao vivo não usa isto.
PRE = [False]  # True no robô, na varredura e no tênis pré-jogo
PAUSA_ARQ = Path(__file__).parent / "dados" / "unibet_pausa.json"


def pausa_unibet():
    """{"quando", "http", "onde", "so_pacote", "avisado"} com a Unibet pausada; {} sem pausa. Arquivo estragado = pausada."""
    if not PRE[0] or not PAUSA_ARQ.exists():
        return {}
    try:
        return json.loads(PAUSA_ARQ.read_text(encoding="utf-8")) or {"http": "?"}
    except (OSError, ValueError):
        return {"http": "?"}


def pausar_unibet(http, onde, so_pacote=False):
    antes = pausa_unibet()
    if antes and (so_pacote or not antes.get("so_pacote")):
        return
    PAUSA_ARQ.write_text(json.dumps({"quando": datetime.now(TZ_BR).isoformat(timespec="seconds"), "http": http, "onde": onde, "so_pacote": so_pacote, "avisado": False},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"UNIBET PAUSADA no pré-jogo (HTTP {http}, {onde}): " + ("só o pacote de odds" if so_pacote else "nenhuma consulta") + " até o dono decidir", flush=True)


def avisar_pausa():
    """E-mail ao dono, uma vez por pausa; se o envio falhar, a próxima rodada tenta de novo."""
    p = pausa_unibet()
    if not p or p.get("avisado"):
        return
    import aviso_dono
    try:
        aviso_dono.enviar("Unibet recusou consulta no pré-jogo", f"HTTP {p.get('http')} em {p.get('onde')}, {p.get('quando')}. "
                          + ("O pacote de odds parou; o robô lê um jogo por vez." if p.get("so_pacote") else "O pré-jogo parou de consultar a Unibet e não procura apostas novas.")
                          + " Só muda quando você decidir: abra o Claude e escreva \"radar do rafa\".")
        PAUSA_ARQ.write_text(json.dumps({**p, "avisado": True}, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"aviso da pausa da Unibet não enviado: {type(e).__name__} {e}", flush=True)


def _abrir(url, timeout, f):
    if url.startswith((PIN, KAMBI)) and (n := _novas()) and not n.direta(url):
        raise EmDescanso("fonte direta desligada")  # última trava: nem por engano
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        d = json.load(r)
        IDADE[url.split("?")[0]] = _idade(r.headers)
        VALIDADE[url.split("?")[0]] = _validade(r.headers)
        if f != "Pinnacle":
            QUANDO[url] = time.monotonic()
        return d


def _lista_de_liga(url):
    return url.startswith(f"{KAMBI}/listView/") and "in-play" not in url


def _tentar_410(url, timeout, f, est, c):
    """Chamada num 410 da Unibet. Devolve a resposta se uma nova tentativa der certo; senão None (e liga o descanso se for geral)."""
    est["gone"] = est.get("gone", 0) + 1
    geral = est["gone"] >= SEGUIDAS_410
    if ESPERAS_410 and not est.get("esperou") and (geral or not est.get("respondeu")):
        est["esperou"] = geral = True
        for s in ESPERAS_410:
            print(f"Unibet respondeu 410: nova tentativa em {s} s", flush=True)
            time.sleep(s)
            ESPEROU[0] += s
            try:
                d = _abrir(url, timeout, f)
                print("Unibet voltou a responder", flush=True)
                return d
            except Exception as e:
                c["falhas"] += 1
                if getattr(e, "code", None) != 410:  # outro erro: não insiste
                    return None
    if geral:
        est["gone"] = SEGUIDAS_410 - 1  # depois do descanso, uma consulta só decide se volta
        est["ate"] = time.monotonic() + DESCANSO_410[0]
        print(f"Unibet fora do ar para esta máquina (HTTP 410): sem consultar por {DESCANSO_410[0] // 60} min", flush=True)
    return None


def _novas(basquete=False):
    """fontes.py com o modelo de 30/12 ligado ("fontes_diretas": false), ou None. basquete=True: a pergunta é sobre o basquete, que pode seguir no modelo atual."""
    import fontes
    return fontes if fontes.LIGADO[0] and not (basquete and fontes.BASQ_ATUAL[0]) else None


def casa_ao_vivo(basquete=False):
    """De onde vem a odd ao vivo. O API-Football não diz de qual casa é: fica vazio, e o site mostra um traço (usuário, 29/12/2026: não escrever o nome da fonte)."""
    return "Unibet (Kambi)" if not _novas(basquete) else "BetRivers (confira na sua casa)" if basquete else ""


def casa_gols():
    """Casa da odd ao vivo de GOLS (usuário, 29/12/2026: "traga a casa de apostas"). O API-Football não informa: as 16 odds de gols da 1ª noite existem todas na
    grade de preços da bet365 (8 na da Unibet, 9 na da Pinnacle; 850 jogos gravados). Indício forte, a confirmar com ele num jogo real. Só no site: o Telegram não cita a casa (dele)."""
    return "bet365" if _novas() else casa_ao_vivo()


def _json(url, timeout=25):
    if url.startswith((PIN, KAMBI)) and (f := _novas()) and not f.direta(url):  # nada sai para a Unibet nem para a Pinnacle
        if url not in LIDAS:
            d = f.responder(url)
            QUANDO[url] = time.monotonic()
            return d
    if url in LIDAS:
        return LIDAS[url]
    f = _fonte(url)
    if url in _SEM_JOGOS and time.monotonic() - _SEM_JOGOS[url] < SEM_JOGOS_SEG:
        raise urllib.error.HTTPError(url, 404, "liga sem jogos (já respondido há pouco)", {}, None)
    est = _FONTE.setdefault(f, {"seguidas": 0, "ate": 0.0})
    c = _SAUDE.setdefault(f, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    if PRE[0] and url.startswith(KAMBI) and (p := pausa_unibet()) and not p.get("so_pacote"):
        c["poupadas"] += 1
        raise EmDescanso("Unibet pausada no pré-jogo até o dono decidir")
    falta = est["ate"] - time.monotonic()
    if est["ate"] and falta > 0:
        c["poupadas"] += 1
        raise EmDescanso(f"{f} em descanso por mais {falta:.0f} s (recusou consultas)")
    try:
        d = _abrir(url, timeout, f)
    except urllib.error.HTTPError as e:
        if e.code not in RECUSAS:
            c["falhas"] += 1
            if e.code != 404:  # 404 = liga sem jogos
                try:
                    corpo = " ".join(e.read(160).decode("utf-8", "replace").split())
                except Exception:
                    corpo = ""
                print(f"FALHA {f}: HTTP {e.code} em {url.split('?')[0].replace(PIN, '').replace(KAMBI, '')} | servidor {(e.headers or {}).get('X-Amz-Cf-Pop')} | {corpo}", flush=True)
            elif _lista_de_liga(url):
                _SEM_JOGOS[url] = time.monotonic()
            d = _tentar_410(url, timeout, f, est, c) if e.code == 410 and f != "Pinnacle" and url.startswith(KAMBI) else None
            if d is None:
                raise
            return _contar(url, f, est, c, d)
        c["recusas"] += 1
        c["ultima"] = f"{datetime.now(TZ_BR):%d/%m %H:%M} HTTP {e.code}"
        try:
            corpo = e.read(300).decode("utf-8", "replace")
        except Exception:
            corpo = ""
        motivo = "sem cópia no cache" if e.code == 401 and "No authorization token" in corpo else f"HTTP {e.code}"
        qual = f"{url.split('?')[0].replace(PIN, '').replace(KAMBI, '')} ({motivo})"
        c.setdefault("quais", {})[qual] = c.get("quais", {}).get(qual, 0) + 1
        print(f"RECUSA {f}: HTTP {e.code} em {qual}", flush=True)
        if PRE[0] and url.startswith(KAMBI):
            try:
                pausar_unibet(e.code, tipo_consulta(url))
            except OSError as e2:
                print(f"pausa da Unibet não gravada: {e2}", flush=True)
        if e.code == 403:  # guarda a mensagem para descobrir a causa (sem o endereço IP da máquina)
            texto = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "[ip]", " ".join(re.sub(r"<[^>]*>", " ", corpo).split()))[:200]
            c["msg403"] = f"{c['ultima']} | {(e.headers or {}).get('CF-RAY', '').rpartition('-')[2]} | {texto}"
            print(f"  mensagem do 403: {c['msg403']}", flush=True)
        est["seguidas"] += 1
        n = est["seguidas"] - (0 if e.code == 429 else 1)
        if n > 0:
            espera = min(60 * 2 ** (n - 1), 1800)
            try:  # a própria fonte pode dizer quanto esperar
                espera = max(espera, min(int((e.headers or {}).get("Retry-After") or 0), 3600))
            except ValueError:
                pass
            est["ate"] = time.monotonic() + espera
            print(f"PROTEÇÃO: {f} recusou (HTTP {e.code}, {est['seguidas']}ª seguida); sem consultar por {espera // 60} min", flush=True)
        raise
    except Exception:
        c["falhas"] += 1
        raise
    return _contar(url, f, est, c, d)


def _contar(url, f, est, c, d):
    est["seguidas"], est["ate"], est["gone"], est["respondeu"] = 0, 0.0, 0, True
    c["ok"] += 1
    if f == "Unibet (Kambi)":
        try:
            if n := _novas():
                n.anotar_basquete(url, d)
            somar("tipos", tipo_consulta(url, d))
        except Exception:
            pass  # a contagem nunca atrapalha a leitura
    return d


SAUDE_BOT = Path(__file__).parent / "dados" / "saude_bot.json"  # só o bot.yml grava; o monitor ao vivo tem o dele
SAUDE_VARREDURA = SAUDE_BOT.with_name("saude_varredura.json")  # só o varredura.yml grava


def guardar_saude(arq):
    """Soma as contagens no arquivo, por dia e fonte, para acompanhar o risco de bloqueio (relatorio.py)."""
    if not any(v for c in _SAUDE.values() for v in c.values()):
        return
    try:
        tudo = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tudo = {}
    dia = tudo.setdefault(f"{datetime.now(TZ_BR):%Y-%m-%d}", {})
    for f, c in _SAUDE.items():
        d = dia.setdefault(f, {})
        for k, v in list(c.items()):
            if isinstance(v, dict):         # "quais", "tipos", "alertas", "nba_frente"
                for q, n in list(v.items()):
                    d.setdefault(k, {})[q] = d.get(k, {}).get(q, 0) + n
            else:
                d[k] = v if k in ("ultima", "msg403") else d.get(k, 0) + v
    arq.parent.mkdir(exist_ok=True)
    arq.write_text(json.dumps(tudo, ensure_ascii=False, indent=1), encoding="utf-8")
    _SAUDE.clear()


def _dec(americano):
    return round(1 + americano / 100, 3) if americano > 0 else round(1 + 100 / -americano, 3)


# ---------------------------------------------------------------- Pinnacle
LIDAS_PIN = {}  # liga -> (relógio, jogos) da última leitura, para os favoritos da mesma rodada


def pinnacle(liga_id):
    """{matchupId: {casa, fora, inicio, h2h:{home,draw,away}, totals:{linha:{over,under}}}} (só linhas principais)."""
    if f := _novas(liga_id in {l[1] for l in LIGAS_BASQ}):
        return f.pinnacle(liga_id)
    jogos, filhos = {}, {}
    ms = _json(f"{PIN}/leagues/{liga_id}/matchups")
    for m in ms:
        if m.get("type") != "matchup" or m.get("units") != "Regular" or m.get("parentId"):
            continue
        ps = {p.get("alignment"): p.get("name") for p in m.get("participants", [])}
        if "home" in ps and "away" in ps:
            jogos[m["id"]] = {"casa": ps["home"], "fora": ps["away"], "inicio": m.get("startTime"),
                              "h2h": {}, "totals": {}, "escanteios": {}, "spreads": {}, "parciais": {}, "btts": {},
                              "h2h_1t": {}, "spreads_1t": {}}
    btts = {}  # especial "Both Teams To Score?": matchupId -> (jogo pai, {participantId: "Sim"/"Não"})
    for m in ms:  # escanteios vêm como um "jogo filho" (units = Corners)
        if m.get("type") == "matchup" and m.get("units") == "Corners" and m.get("parentId") in jogos:
            filhos[m["id"]] = m["parentId"]
        if (m.get("type") == "special" and (m.get("special") or {}).get("description") == "Both Teams To Score?"
                and m.get("parentId") in jogos):
            btts[m["id"]] = (m["parentId"], {p["id"]: {"Yes": "Sim", "No": "Não"}.get(p.get("name")) for p in m.get("participants", [])})
    for mk in _json(f"{PIN}/leagues/{liga_id}/markets/straight"):
        mid = mk.get("matchupId")
        if mid in btts:
            if mk.get("status", "open") == "open" and mk.get("period") == 0:  # especiais vêm sem "status"
                pai, nomes = btts[mid]
                pr = {nomes.get(p.get("participantId")): _dec(p["price"]) for p in mk.get("prices", [])}
                if pr.get("Sim") and pr.get("Não"):
                    jogos[pai]["btts"] = {"Sim": pr["Sim"], "Não": pr["Não"]}
            continue
        j = jogos.get(mid) or jogos.get(filhos.get(mid))
        if j and mid not in filhos and mk.get("status") == "open" and (mk.get("type") == "team_total" or (mk.get("type") == "total" and mk.get("period"))):
            # totais parciais (basquete): por período (1 = 1º tempo, 3-6 = quartos) e por time (team_total)
            pr = {p["designation"]: p for p in mk.get("prices", [])}
            if "over" in pr and "under" in pr and pr["over"].get("points") is not None:
                chave = (mk.get("period"), mk.get("side") if mk["type"] == "team_total" else None)
                j["parciais"].setdefault(chave, {})[float(pr["over"]["points"])] = {"over": _dec(pr["over"]["price"]), "under": _dec(pr["under"]["price"])}
            continue
        if j and mid not in filhos and mk.get("period") == 1 and mk.get("status") == "open":  # 1º tempo: resultado e handicap
            if mk.get("type") == "moneyline" and not mk.get("isAlternate"):
                j["h2h_1t"] = {p["designation"]: _dec(p["price"]) for p in mk["prices"]}
            elif mk.get("type") == "spread":
                lados = {p["designation"]: (_dec(p["price"]), p.get("points")) for p in mk["prices"]}
                if "home" in lados and "away" in lados and lados["home"][1] is not None:
                    j["spreads_1t"][float(lados["home"][1])] = {"home": lados["home"][0], "away": lados["away"][0]}
            continue
        if not j or mk.get("period") != 0 or mk.get("status") != "open":
            continue
        campo = "escanteios" if mid in filhos else "totals"
        if mk["type"] == "moneyline" and campo == "totals" and not mk.get("isAlternate"):
            j["h2h"] = {p["designation"]: _dec(p["price"]) for p in mk["prices"]}
        elif mk["type"] == "spread" and campo == "totals":  # handicap: chave = pontos do mandante
            lados = {p["designation"]: (_dec(p["price"]), p.get("points")) for p in mk["prices"]}
            if "home" in lados and "away" in lados and lados["home"][1] is not None:
                j["spreads"][float(lados["home"][1])] = {"home": lados["home"][0], "away": lados["away"][0]}
        elif mk["type"] == "total":  # linha principal e alternativas (todas com preço sharp)
            lados = {p["designation"]: _dec(p["price"]) for p in mk["prices"]}
            linha = mk["prices"][0].get("points")
            if linha is not None and len(lados) == 2:
                j[campo][float(linha)] = lados
    LIDAS_PIN[liga_id] = (time.monotonic(), jogos)
    return jogos


# ---------------------------------------------------------------- Kambi
def kambi_eventos(caminho):
    q = "lang=en_GB&market=GB&useCombined=true"
    d = _json(f"{KAMBI}/listView/{caminho}.json?{q}")  # HTTP 410: ver _tentar_410
    # sem homeName/awayName = aposta de campeão da liga, não é jogo; _ofertas = odds da listagem (nomes.py confere o par)
    return [{**e["event"], "_ofertas": e.get("betOffers", [])} for e in d.get("events", [])
            if e["event"].get("state") == "NOT_STARTED" and e["event"].get("homeName") and e["event"].get("awayName")]


# Odds de até 3 jogos numa consulta só, no pré-jogo (pedidos do usuário, 27/12/2026: tirar o excesso de consultas; "6 por consulta é muito").
# São as mesmas odds; o jogo que faltar é lido sozinho. A Unibet corta a resposta em 2.000 ofertas SEM AVISAR: sem o filtro TIPOS, 1 jogo da
# NBA tem ~700; com ele, ~150. Erro no pacote: um jogo por vez até o fim da rodada. Recusa: ver pausar_unibet.
LOTE = [True]
LOTE_CORTE, LOTE_VALE = 2000, 60
_LOTE = {}  # id do jogo -> (relógio monotônico, ofertas)
# Só os tipos de mercado que kambi_ofertas lê ("usar somente as ofertas que usamos"): 1 handicap, 2 vencedor, 6 mais/menos, 7 handicap asiático,
# 18 ambas marcam, 21 total asiático. Mercado novo em kambi_ofertas = conferir se o tipo dele está aqui.
TIPOS = {"basquete": "1,2,6", "futebol": "1,2,6,7,18,21"}


# Ao vivo (pedido do usuário, 28/12/2026: "só ler o mercado que trabalhamos"): 1 handicap, 2 vencedor, 6 mais/menos (pontos, gols, escanteios).
# A maior parte do resto é aposta de jogador. Liga em aovivo.main ("vivo_so_mercados": lista de esportes);
# esporte fora da lista lê tudo. O futebol entra depois de conferido com jogo ao vivo.
TIPOS_VIVO = {"basquete": "1,2,6", "futebol": "2,6"}
SO_MERCADOS = [()]  # esportes com o filtro ligado


def url_vivo(ids):
    """Endereço das odds ao vivo de um jogo, ou de vários do mesmo esporte. O de um jogo tem de ser sempre igual: as leituras são reaproveitadas por ele."""
    ids = [str(i).lstrip("k") for i in ids]
    esporte = _ESPORTE.get(ids[0])
    tipos = TIPOS_VIVO.get(esporte) if esporte in SO_MERCADOS[0] else None
    return f"{KAMBI}/betoffer/event/{','.join(ids)}.json?lang=en_GB&market=GB" + (f"&type={tipos}" if tipos else "")


def _esporte(evento):
    return _NOMES.get(str(evento.get("sport", "")).lower())


def _odds_url(ids, esporte):
    tipos = TIPOS.get(esporte) if PRE[0] else None  # o monitor ao vivo segue lendo como sempre
    return f"{KAMBI}/betoffer/event/{','.join(ids)}.json?lang=en_GB&market=GB" + (f"&type={tipos}" if tipos else "")


def _no_lote(i):
    x = _LOTE.get(str(i))
    return bool(x) and time.monotonic() - x[0] <= LOTE_VALE


def _lote_ligado(cfg, basquete=False):
    return LOTE[0] and PRE[0] and cfg.get("lote_unibet", True) and not _novas(basquete) and not pausa_unibet()


def adiantar_odds(cfg, eventos):
    """Lê de uma vez as odds dos primeiros jogos de eventos, do mesmo esporte (até lote_unibet_max); kambi_ofertas usa o que veio."""
    ids, esporte = [], None
    for e in eventos:
        if not _lote_ligado(cfg, _esporte(e) == "basquete"):
            return
        if str(e["id"]) in ids or _no_lote(e["id"]):
            continue
        if ids and _esporte(e) != esporte:
            break
        esporte = _esporte(e)
        if esporte not in TIPOS:
            return
        ids.append(str(e["id"]))
        if len(ids) >= cfg.get("lote_unibet_max", 3):
            break
    if len(ids) < 2:
        return
    try:
        ofertas = _json(_odds_url(ids, esporte)).get("betOffers", [])
    except Exception as e:
        LOTE[0], cod = False, getattr(e, "code", None)
        print(f"Unibet, pacote de odds: {type(e).__name__} {cod or ''}; volta a ler um jogo por vez", flush=True)
        if cod and 400 <= cod < 500 and cod not in (404, 410, *RECUSAS):  # 404 = jogo saiu do ar; 410 = falha do servidor de entrega
            pausar_unibet(cod, "pacote de odds", so_pacote=True)
        return
    if len(ofertas) >= LOTE_CORTE:
        print("Unibet, pacote de odds: resposta cortada, um jogo por vez", flush=True)
        LOTE[0] = False
        return
    por, agora = {}, time.monotonic()
    for b in ofertas:
        por.setdefault(str(b.get("eventId")), []).append(b)
    _LOTE.update({i: (agora, {"betOffers": por[i]}) for i in ids if por.get(i)})


def kambi_ofertas(evento, url=None):
    """Odds da Kambi por mercado: h2h, totals (gols), chutes_gol, finalizacoes (jogo e por time)."""
    if not url and (f := _novas(_esporte(evento) == "basquete")):
        return f.ofertas(evento)
    pronto = _no_lote(evento["id"])
    lido = _LOTE.pop(str(evento["id"]), None)
    d = lido[1] if pronto else _json(url or _odds_url([str(evento["id"])], _esporte(evento)))
    casa, fora = evento.get("homeName"), evento.get("awayName")
    out = {"h2h": {}, "totals": {}, "chutes_gol": {}, "finalizacoes": {}, "escanteios": {}, "spreads": {}, "parciais": {},
           "chutes_gol_time": {}, "finalizacoes_time": {}, "escanteios_time": {}, "btts": {}, "h2h_1t": {}, "spreads_1t": {}}
    for b in d.get("betOffers", []):
        rotulo = b.get("criterion", {}).get("label", "")
        if b.get("suspended"):
            continue
        res = [o for o in b.get("outcomes", []) if o.get("status", "OPEN") == "OPEN" and o.get("odds")]
        if rotulo == "Both Teams To Score":
            m = {"Yes": "Sim", "No": "Não"}
            out["btts"] = {m[o["label"]]: o["odds"] / 1000 for o in res if o.get("label") in m}
            continue
        if rotulo == "Full Time":
            m = {"OT_ONE": casa, "OT_CROSS": "Draw", "OT_TWO": fora}
            out["h2h"] = {m[o["type"]]: o["odds"] / 1000 for o in res if o.get("type") in m}
            continue
        if rotulo == "Half Time":  # futebol: resultado do 1º tempo
            m = {"OT_ONE": casa, "OT_CROSS": "Draw", "OT_TWO": fora}
            out["h2h_1t"] = {m[o["type"]]: o["odds"] / 1000 for o in res if o.get("type") in m}
            continue
        if rotulo in ("Asian Handicap", "Asian Handicap - 1st Half", "Handicap"):  # futebol, 2 lados; chave = linha do mandante
            um = next((o for o in res if o.get("participant") == casa and o.get("line") is not None), None)
            dois = next((o for o in res if o.get("participant") == fora and o.get("line") is not None), None)
            if len(res) == 2 and um and dois and um["line"] == -dois["line"]:
                d_ = out["spreads_1t" if rotulo.endswith("1st Half") else "spreads"].setdefault(um["line"] / 1000, {})
                for lado, o in (("home", um), ("away", dois)):
                    d_[lado] = max(d_.get(lado, 0), o["odds"] / 1000)
            continue
        if rotulo in ("Total Goals - 1st Half", "Asian Total - 1st Half", f"Total Goals by {casa}", f"Total Goals by {fora}"):
            chave = (1, None) if rotulo.endswith("1st Half") else (0, "home" if rotulo.endswith(f" by {casa}") else "away")
            for o in res:
                if o.get("type") in ("OT_OVER", "OT_UNDER") and o.get("line") is not None:
                    d_ = out["parciais"].setdefault(chave, {}).setdefault(o["line"] / 1000, {})
                    lado = "Over" if o["type"] == "OT_OVER" else "Under"
                    d_[lado] = max(d_.get(lado, 0), o["odds"] / 1000)
            continue
        if rotulo == "Moneyline - Including Overtime":  # basquete
            m = {"OT_ONE": casa, "OT_TWO": fora}
            out["h2h"] = {m[o["type"]]: o["odds"] / 1000 for o in res if o.get("type") in m}
            continue
        if rotulo == "Point Spread - Including Overtime":
            um = next((o for o in res if o.get("type") == "OT_ONE" and o.get("line") is not None), None)
            dois = next((o for o in res if o.get("type") == "OT_TWO"), None)
            if um and dois:
                out["spreads"][um["line"] / 1000] = {"home": um["odds"] / 1000, "away": dois["odds"] / 1000}
            continue
        if rotulo.startswith("Total Points") and rotulo != "Total Points - Including Overtime" and " - " in rotulo:
            # basquete: "Total Points by X - Including Overtime", "Total Points - 1st Half", "Total Points by X - Quarter 1"
            corpo, per_txt = rotulo.rsplit(" - ", 1)
            per = {"Including Overtime": 0, "1st Half": 1, "Quarter 1": 3, "Quarter 2": 4, "Quarter 3": 5, "Quarter 4": 6}.get(per_txt)
            lado = None
            if corpo.startswith("Total Points by "):
                nome_t = corpo[len("Total Points by "):]
                lado = "home" if nome_t == casa else "away" if nome_t == fora else "?"
            elif corpo != "Total Points":
                per = None
            if per is None or lado == "?" or (per == 0 and lado is None):
                continue
            for o in res:
                if o.get("type") in ("OT_OVER", "OT_UNDER") and o.get("line") is not None:
                    out["parciais"].setdefault((per, lado), {}).setdefault(o["line"] / 1000, {})[
                        "Over" if o["type"] == "OT_OVER" else "Under"] = o["odds"] / 1000
            continue
        alvo = None
        if rotulo in ("Total Goals", "Total Points - Including Overtime"):
            alvo = ("totals", None)
        elif rotulo == "Total Corners":
            alvo = ("escanteios", None)
        elif rotulo.startswith("Total Corners by "):
            alvo = ("escanteios_time", rotulo[len("Total Corners by "):].split(" (")[0])
        elif rotulo.startswith("Total Shots on Target"):
            alvo = ("chutes_gol", None) if " by " not in rotulo else ("chutes_gol_time", rotulo.split(" by ", 1)[1].split(" (")[0])
        elif rotulo.startswith("Total Shots"):
            alvo = ("finalizacoes", None) if " by " not in rotulo else ("finalizacoes_time", rotulo.split(" by ", 1)[1].split(" (")[0])
        if not alvo:
            continue
        for o in res:
            if o.get("type") not in ("OT_OVER", "OT_UNDER") or o.get("line") is None:
                continue
            linha = o["line"] / 1000
            lado = "Over" if o["type"] == "OT_OVER" else "Under"
            chave = linha if alvo[1] is None else (alvo[1], linha)
            out[alvo[0]].setdefault(chave, {})[lado] = o["odds"] / 1000
    return out


# ---------------------------------------------------------------- modelo de chutes (football-data.co.uk)
_hist = {}


def historico(fd):
    if fd in _hist:
        return _hist[fd]
    agora = datetime.now(timezone.utc)
    a = agora.year % 100 if agora.month >= 7 else agora.year % 100 - 1
    linhas = []
    for t in (f"{a - 1:02d}{a:02d}", f"{a:02d}{a + 1:02d}"):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"https://www.football-data.co.uk/mmz4281/{t}/{fd}.csv", headers=UA), timeout=25) as r:
                txt = r.read().decode("utf-8-sig", "replace")
            for x in csv.DictReader(io.StringIO(txt)):
                if x.get("HS") and x.get("HST") and x.get("HC") and x.get("HomeTeam"):
                    linhas.append(x)
        except Exception:
            pass
    _hist[fd] = linhas
    return linhas


def _nb_acima(media, disp, linha):
    """P(X > linha) numa binomial negativa com variância = média x (1 + disp)."""
    r = media / disp
    p = r / (r + media)
    k_max = int(math.floor(linha))
    cdf = sum(math.exp(math.lgamma(k + r) - math.lgamma(r) - math.lgamma(k + 1) + r * math.log(p) + k * math.log(1 - p))
              for k in range(k_max + 1))
    return max(0.0, min(1.0, 1 - cdf))


# Ajuste de 20/12/2026: calibrado em 2024/25 e conferido em 2025/26 (11 ligas, ~3.700 jogos cada).
# Por tipo: (quanto da força relativa vale, dispersão do total do jogo, dispersão por time)
VERSAO_MODELO = "v2"
AJUSTE_CHUTES = {"finalizacoes": (0.8, 0.30, 0.65), "chutes_gol": (0.6, 0.10, 0.14), "escanteios": (0.6, 0.14, 0.46)}
PESO_MOMENTO = 0.15  # últimos 5 jogos; o resto vem dos últimos 38 (qualquer mando, ajustados ao mando pela liga)


def modelo_chutes(fd, casa, fora, casar):
    """Médias esperadas de finalizações, chutes ao gol e escanteios de cada time.

    - times: ataque de um x defesa do outro, com mando de campo (casa/fora)
    - estilo de jogo: quanto cada time finaliza e cede (perfil ofensivo/defensivo)
    - momento: últimos 5 jogos pesam 15%; os últimos 38 pesam 85% (o backtest mostrou que a fase curta é quase só ruído)
    """
    h = historico(fd)
    if len(h) < 100:
        return None
    times = {x["HomeTeam"] for x in h} | {x["AwayTeam"] for x in h}
    tc, tf = casar(casa, times), casar(fora, times)
    if not tc or not tf or tc == tf:
        return None
    rec = h[-380:]  # cerca de uma temporada, com a atual

    def media(v):
        v = [float(x) for x in v if x not in ("", None)]
        return sum(v) / len(v) if v else None

    def pro_contra(t, ch, ca, n=None, mando=None):
        """Média de chutes a favor e contra do time t (opcional: só em casa/fora, só últimos n)."""
        jogos = [x for x in rec if (mando != "fora" and x["HomeTeam"] == t) or (mando != "casa" and x["AwayTeam"] == t)]
        jogos = jogos[-n:] if n else jogos
        a = media([x[ch] if x["HomeTeam"] == t else x[ca] for x in jogos])
        c = media([x[ca] if x["HomeTeam"] == t else x[ch] for x in jogos])
        return a, c, len(jogos)

    res, contexto = {}, []
    for tipo, (ch, ca), rot in (("finalizacoes", ("HS", "AS"), "finalizações"), ("chutes_gol", ("HST", "AST"), "chutes ao gol"),
                                ("escanteios", ("HC", "AC"), "escanteios")):
        liga_casa, liga_fora = media([x[ch] for x in rec]), media([x[ca] for x in rec])
        ac_t, dc_t, _ = pro_contra(tc, ch, ca, 10, "casa")     # mandante jogando em casa (temporada)
        af_t, df_t, _ = pro_contra(tf, ch, ca, 10, "fora")     # visitante jogando fora (temporada)
        ac_m, dc_m, _ = pro_contra(tc, ch, ca, 5)              # momento: últimos 5 jogos
        af_m, df_m, _ = pro_contra(tf, ch, ca, 5)
        ac_l, dc_l, _ = pro_contra(tc, ch, ca, 38)             # base: cerca de uma temporada
        af_l, df_l, _ = pro_contra(tf, ch, ca, 38)
        if None in (liga_casa, liga_fora, ac_t, dc_t, af_t, df_t, ac_m, dc_m, af_m, df_m):
            return None
        liga_media = (liga_casa + liga_fora) / 2
        # mistura temporada e momento, ambos ajustados ao mando pela proporção da liga
        w = PESO_MOMENTO
        ataque_casa = ((1 - w) * ac_l + w * ac_m) * liga_casa / liga_media
        defesa_casa = ((1 - w) * dc_l + w * dc_m) * liga_fora / liga_media
        ataque_fora = ((1 - w) * af_l + w * af_m) * liga_fora / liga_media
        defesa_fora = ((1 - w) * df_l + w * df_m) * liga_casa / liga_media
        # força relativa encolhida rumo à média da liga (evita médias exageradas)
        forca, disp_total, disp_time = AJUSTE_CHUTES[tipo]
        mc = liga_casa * (1 + forca * (ataque_casa / liga_casa * defesa_fora / liga_casa - 1))
        mf = liga_fora * (1 + forca * (ataque_fora / liga_fora * defesa_casa / liga_fora - 1))
        # dispersão medida em torno da previsão (variância = média x (1 + disp)); por time varia mais que no total
        res[tipo] = {"casa": mc, "fora": mf, "total": mc + mf, "disp": disp_total, "disp_time": disp_time, "nomes": (tc, tf)}
        contexto += [f"{tc} ({rot}): em casa {ac_t:.1f} a favor / {dc_t:.1f} contra; últimos 5: {ac_m:.1f} / {dc_m:.1f}",
                     f"{tf} ({rot}): fora {af_t:.1f} a favor / {df_t:.1f} contra; últimos 5: {af_m:.1f} / {df_m:.1f}",
                     f"Esperado no jogo ({rot}): {tc} {mc:.1f}, {tf} {mf:.1f}, total {mc + mf:.1f} | média da liga {liga_casa + liga_fora:.1f}"]
    res["contexto"] = contexto
    return res


# ---------------------------------------------------------------- montagem
def _shin(odds):
    try:
        from penaltyblog.implied import calculate_implied
        ks = list(odds)
        return dict(zip(ks, calculate_implied([odds[k] for k in ks], method="shin").probabilities))
    except Exception:
        inv = {k: 1 / v for k, v in odds.items()}
        t = sum(inv.values())
        return {k: v / t for k, v in inv.items()}


# ---------------------------------------------------------------- mercados novos do futebol (20/12/2026)
NOVOS_FUT = {"spreads", "gols_time", "h2h_1t", "gols_1t", "spreads_1t"}


def _fator_ev(corte, cobre):
    """Quanto do EV simples (p x odd - 1) vale de verdade quando parte da aposta pode ser devolvida.
    corte = valor que o resultado precisa passar; cobre = {corte em ,5: prob. de passar}. Linha ,5 = 1 (sem devolução);
    linha inteira = 1 - P(empatar com a linha); linha ,25/,75 = 1 - metade disso. None = sem dado para calcular."""
    if corte % 1 == 0.5:
        return 1.0
    a = round(corte)
    if a - 0.5 not in cobre or a + 0.5 not in cobre:
        return None
    devolve = cobre[a - 0.5] - cobre[a + 0.5]
    if not 0 < devolve < 1:
        return None
    return 1 - devolve * (1 if corte % 1 == 0 else 0.5)


def candidatos_novos(casa, fora, pj, of, casa_nome):
    """Handicap asiático, gols por time e 1º tempo (resultado, gols, handicap): preço justo da Pinnacle, odd da Kambi.
    Devolve [(mercado, seleção, odd, prob_justa, info, False)] como os outros mercados."""
    out = []

    def junta(merc, ref, odds, fator=1.0):
        pr = _shin(ref)
        info = {"referencia": "Pinnacle", "n_casas": 2, "odds_referencia": ref, "fator_ev": round(fator, 4),
                "prob_justa": {k: round(v, 4) for k, v in pr.items()},
                "melhores": {k: {"odd": v, "casa": casa_nome} for k, v in odds.items()}}
        out.extend((merc, sel, odd, pr[sel], info, False) for sel, odd in odds.items() if sel in pr)

    for suf in ("", "_1t"):
        h = {k: v for k, v in pj["h2h" + suf].items() if v}
        ph = _shin(h) if len(h) == 3 else None
        if suf and ph and len(of["h2h_1t"]) == 3:
            junta("h2h_1t", {casa: h["home"], "Draw": h["draw"], fora: h["away"]}, of["h2h_1t"])
        cobre = {-l: _shin(x)["home"] for l, x in pj["spreads" + suf].items() if l % 1 == 0.5}
        if not suf:  # linha torta já tirada: a chance que as vizinhas dão a ela, só para a devolução
            cobre.update({-l: p for l, p in (pj.get("_prevista") or {}).get("spreads", {}).items() if l % 1 == 0.5})
        if ph:  # vencer = handicap -0,5; não perder = +0,5
            cobre.setdefault(0.5, ph["home"])
            cobre.setdefault(-0.5, 1 - ph["away"])
        for linha, lados in pj["spreads" + suf].items():
            k = of["spreads" + suf].get(linha)
            f = _fator_ev(-linha, cobre) if k and len(k) == 2 else None
            if f is None:
                continue
            nomes = {"home": f"{casa} {linha + 0.0:+g}", "away": f"{fora} {0.0 - linha:+g}"}
            # -0,5 é a mesma aposta que o time vencer (já coberta pelo 1x2): não entra duas vezes
            odds = {nomes[l]: o for l, o in k.items() if (linha if l == "home" else -linha) != -0.5}
            junta("spreads" + suf, {nomes[l]: o for l, o in lados.items()}, odds, f)
    for chave, merc, time_ in (((0, "home"), "gols_time", casa), ((0, "away"), "gols_time", fora), ((1, None), "gols_1t", None)):
        linhas = pj["parciais"].get(chave) or {}
        cobre = {l: _shin({"o": x["over"], "u": x["under"]})["o"] for l, x in linhas.items() if l % 1 == 0.5}
        for linha, x in linhas.items():
            k = (of["parciais"].get(chave) or {}).get(linha)
            f = _fator_ev(linha, cobre) if k and len(k) == 2 else None
            if f is None:
                continue
            rot = lambda l: (f"{time_} " if time_ else "") + f"{l} {linha:g}"
            junta(merc, {rot("Over"): x["over"], rot("Under"): x["under"]}, {rot(l): o for l, o in k.items()}, f)
    return out


PER_NBA = {0: "jogo", 1: "1t", 3: "q1", 4: "q2", 5: "q3", 6: "q4"}


def _mistura_nba(cfg, casa, fora, per, linha, lado_t, p_pin_over, info, liga="nba"):
    """Combina a Pinnacle (70%) com o perfil da temporada por quarto/tempo e casa/fora (30%).
    Devolve a prob. de Over final, ou None se o perfil discordar demais do mercado (aí não entra)."""
    try:
        import nba_perfil
        p_mod, mu = nba_perfil.prob_over(casa, fora, PER_NBA[per], linha, lado_t, liga)
    except Exception:
        p_mod = None
    if p_mod is None:
        return p_pin_over
    if abs(p_mod - p_pin_over) > cfg.get("modelo_divergencia_max", 0.12):
        return None
    info["referencia"] = "Pinnacle 70% + perfil por quarto 30%"
    info["perfil_quartos"] = {"pontos_esperados": round(mu, 1), "prob_over_perfil": round(p_mod, 4)}
    return 0.7 * p_pin_over + 0.3 * p_mod


def renovar(copia, novo):
    """Jogo da cópia grátis com os preços de agora (oddspapi.converter). Mercado que não veio no novo fica com o da cópia; "_novo" diz quais vieram."""
    j = {**copia, "_novo": set()}
    for c, v in novo.items():
        if not v:
            continue
        if c == "parciais":  # por período e lado
            j[c] = {**copia[c], **v}
            j["_novo"] |= set(v)
        else:
            j[c] = v
            j["_novo"].add(c)
    return j


def preco_de(mercado, j):
    """De quando é o preço da Pinnacle usado no mercado: "agora" (OddsPapi) ou "copia" (até 15 min); None = mercado sem Pinnacle."""
    if mercado not in MERCADOS_FECH:
        return None
    novo = j.get("_novo") or ()
    if mercado not in _PER_FECH:
        return "agora" if mercado in novo else "copia"
    per, com_time = _PER_FECH[mercado], mercado.endswith("_time") or mercado == "pontos_time"
    chaves = [k for k in j["parciais"] if k[0] == per and bool(k[1]) == com_time]
    return "agora" if chaves and all(k in novo for k in chaves) else "copia"


AGENDA_LIGAS = Path(__file__).parent / "dados" / "agenda_ligas.json"  # caminho na Kambi -> {"lida": quando, "inicios": [...]}


class Listas:
    """Listas de jogos da Unibet no pré-jogo (pedido do usuário, 26/12/2026: menos consultas sem perder aposta). A lista traz os jogos
    de dias à frente: na revisão, liga sem jogo até o fim da janela (com 3 h de folga) na última leitura não é pedida de novo por
    agenda_ligas_horas. As buscas das 6h e das 12h leem todas; na dúvida, lê. Desligar: "agenda_ligas": false."""

    def __init__(self, cfg, limite, poupar):
        self.limite, self.agora, self.poupadas = limite + timedelta(hours=3), datetime.now(timezone.utc), set()
        self.ligado, self.validade = cfg.get("agenda_ligas", True), timedelta(hours=cfg.get("agenda_ligas_horas", 7))
        self.poupar, self.ferias = poupar and self.ligado, cfg.get("ferias_ligas", True)
        try:
            self.d = json.loads(AGENDA_LIGAS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.d = {}

    def ler(self, kpath):
        """Jogos abertos da liga, ou None se a leitura foi dispensada."""
        if self.poupar and self._sem_jogo(kpath):
            self.poupadas.add(kpath)
            _COM_JOGO[kpath] = (time.monotonic(), self.d[kpath]["inicios"])  # os favoritos também não pedem a lista de novo
            return None
        volta = ferias.dormindo(kpath) if self.ferias else None
        if volta:  # campeonato de férias (ferias.py): só volta a ser lido 1 dia antes do primeiro jogo
            self.poupadas.add(kpath)
            _COM_JOGO[kpath] = (time.monotonic(), [volta.isoformat()])
            return None
        try:
            evs = kambi_eventos(kpath)
        except Exception as e:
            self.d.pop(kpath, None)
            if getattr(e, "code", None) == 404:  # liga sem nenhum jogo aberto
                self._anotar(kpath, [])
            raise
        self._anotar(kpath, [e["start"] for e in evs])
        return evs

    def _anotar(self, kpath, inicios):
        self.d[kpath] = {"lida": self.agora.isoformat(timespec="seconds"), "inicios": sorted(set(inicios))}

    def _sem_jogo(self, kpath):
        try:
            x, h = self.d[kpath], lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
            return timedelta(0) <= self.agora - h(x["lida"]) < self.validade and not any(self.agora < h(i) <= self.limite for i in x["inicios"])
        except (KeyError, TypeError, ValueError):
            return False

    def fechar(self):
        if not self.ligado:
            return
        if self.poupadas:
            print(f"Unibet: {len(self.poupadas)} lista(s) de ligas sem jogo no dia não pedida(s) de novo", flush=True)
        try:
            AGENDA_LIGAS.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            print(f"agenda das ligas: {e}", flush=True)


def buscar_gratis(cfg, so_hoje=True, limite_seg=300, so_ligas=None, ate_min=None, cobrir=None, fresco=None, poupar=False, so_jogos=None):
    """Coleta todas as LIGAS e devolve (apostas, eventos, erros) no formato do bot.py. so_ligas: só essas; ate_min: só jogos que
    começam em até N minutos (usado depois da escalação da NBA); cobrir: chamada quando a Pinnacle recusa a liga (cobertura.py);
    fresco: oddspapi.Fresco, que troca o preço da cópia grátis da Pinnacle (até 15 min) pelo de agora; poupar: revisão, não pede
    de novo a lista de liga sem jogo no dia (Listas); so_jogos: evento_id ("k123") dos únicos jogos a olhar (revisão imediata)."""
    from analista import casar
    from bot import fim_do_dia
    import linha_pre
    import nomes as nomes_
    inicio_t = time.monotonic()
    esperou = ESPEROU[0]
    agora = datetime.now(timezone.utc)
    fim_dia = fim_do_dia(cfg, agora)
    apostas, eventos, erros = [], 0, []
    METODO_BTTS.clear()
    SEM_REFERENCIA.clear()
    PIN_ID.clear()
    QUASE_VALOR.clear()
    ESCANTEIOS_PIN.clear()
    AGENDA.clear()
    global AGENDA_COMPLETA
    AGENDA_COMPLETA = not so_jogos
    casa_nome = "Unibet (Kambi)"
    limite = agora + timedelta(minutes=ate_min) if ate_min else fim_dia if so_hoje else agora + timedelta(days=7)
    na_janela = lambda evs: [e for e in evs if agora < datetime.fromisoformat(e["start"].replace("Z", "+00:00")) <= limite
                               and (not so_jogos or f"k{e['id']}" in so_jogos)]
    ligas = [l for l in LIGAS + LIGAS_BASQ if not so_ligas or l[0] in so_ligas]
    listas = Listas(cfg, limite, poupar)
    adiantadas = {}  # listas da Unibet lidas antes da vez (OddsPapi: até 5 ligas por consulta; pacote de odds: até 6 jogos); não são pedidas de novo
    sem_lista = set()  # já tentadas antes da vez, sem lista

    def seguintes(i):
        """(sport_key, jogos na janela) das ligas depois da i-ésima que têm jogo."""
        for _, _, k, sk, _ in ligas[i + 1:]:
            if k in sem_lista:
                continue
            if k not in adiantadas:
                try:
                    evs = listas.ler(k)
                except Exception:
                    evs = None  # na vez dela a consulta é refeita e o erro tratado
                if evs is None:
                    sem_lista.add(k)
                    continue
                adiantadas[k] = evs
            if evs := na_janela(adiantadas[k]):
                yield sk, evs

    def proximas(i):
        return (sk for sk, _ in seguintes(i))

    def a_ler(i, resto):
        """Jogos que faltam da liga e, para completar o pacote, os das ligas seguintes."""
        yield from resto
        for _, evs in seguintes(i):
            yield from evs

    for i_liga, (nome, pin_id, kpath, sport_key, fd) in enumerate(ligas):
        esporte = "Basquete" if kpath.startswith("basketball") else "Futebol"
        if time.monotonic() - inicio_t - (ESPEROU[0] - esperou) > limite_seg:
            erros.append("coletor: tempo esgotado")
            AGENDA_COMPLETA = False
            break
        try:
            kev = adiantadas.pop(kpath) if kpath in adiantadas else listas.ler(kpath)
            if kev is None:
                continue  # sem jogo no dia, pela última leitura
        except SemLeitura:
            SEM_REFERENCIA.add(nome)  # as apostas já publicadas da liga continuam na lista
            continue
        except Exception as e:
            if getattr(e, "code", None) != 404:  # 404 = liga sem jogos; o resto é falha de verdade
                if _novas():  # modelo novo: diz qual liga ficou sem fonte, e as apostas já publicadas dela continuam na lista
                    erros.append(f"{nome}: fonte sem resposta agora")
                    SEM_REFERENCIA.add(nome)
                elif isinstance(e, EmDescanso) and "Unibet em descanso: coleta incompleta" not in erros:
                    erros.append("Unibet em descanso: coleta incompleta")
                AGENDA_COMPLETA = False  # 404 da Kambi não marca a liga da Pinnacle como parada (os favoritos consultam a Pinnacle)
            continue  # liga sem jogos na Kambi agora (fora de temporada) ou caminho mudou
        _COM_JOGO[kpath] = (time.monotonic(), [e["start"] for e in kev if e.get("homeName") and e.get("awayName")])  # poupa a consulta dos favoritos
        semana = kev  # todos os jogos abertos: os nomes são aprendidos dias antes do jogo
        kev = na_janela(kev)
        if not kev:
            continue
        AGENDA.extend(e["start"] for e in kev)
        try:
            pin = pinnacle(pin_id)
        except Exception as e:
            erros.append(f"pinnacle {nome}: {e}")
            pin = {}
            coberto = None
            if cobrir and (isinstance(e, EmDescanso) or getattr(e, "code", None) in RECUSAS):
                try:
                    coberto = cobrir(nome, sport_key, esporte, [k["start"] for k in kev])
                except Exception as e2:
                    erros.append(f"cobertura {nome}: {type(e2).__name__}")
            if not coberto:
                SEM_REFERENCIA.add(nome)
        else:
            coberto = None
        try:
            nomes_.aprender(nome, semana, list(pin.values()))  # só com os nomes da própria Pinnacle
        except Exception as e:
            erros.append(f"nomes {nome}: {e}")
        pin = coberto or pin
        novos = fresco.liga(sport_key, proximas(i_liga)) if fresco and pin and not coberto else {}
        for n_ke, ke in enumerate(kev):
            ini = datetime.fromisoformat(ke["start"].replace("Z", "+00:00"))
            pj = None
            for pid_, j in pin.items():
                try:
                    pi = datetime.fromisoformat(j["inicio"].replace("Z", "+00:00"))
                except Exception:
                    continue
                if abs((pi - ini).total_seconds()) <= 3 * 3600 and casar(ke["homeName"], [j["casa"]], 0.6) and casar(ke["awayName"], [j["fora"]], 0.6):
                    pj = j
                    PIN_ID[f"k{ke['id']}"] = pid_
                    break
            copia, novo = pj, novos.get(str(PIN_ID.get(f"k{ke['id']}"))) if pj else None
            if novo:
                pj = renovar(copia, novo)
            if pj and esporte == "Futebol" and cfg.get("escada_pinnacle", True):      # linha da Pinnacle que contradiz as vizinhas não serve de preço justo
                try:
                    pj, tiradas = escada_pin.limpar(pj, _shin)
                    if tiradas:
                        print(f"linha torta da Pinnacle fora: {ke['homeName']} x {ke['awayName']} {tiradas}", flush=True)
                except Exception as e:
                    erros.append(f"linhas vizinhas {ke.get('name')}: {type(e).__name__}")
            if nome in PERFIL_BASQ and pj and not coberto:
                linha_pre.guardar(ke["id"], ini, pj["spreads"])  # o monitor ao vivo usa na projeção do handicap
            try:
                if not _no_lote(ke["id"]) and _lote_ligado(cfg, esporte == "Basquete"):
                    adiantar_odds(cfg, a_ler(i_liga, kev[n_ke:]))
                of = kambi_ofertas(ke)
                time.sleep(0.15)
            except Exception as e:
                erros.append(f"kambi {ke.get('name')}: {e}")
                continue
            eventos += 1
            casa, fora = ke["homeName"], ke["awayName"]
            base = {"esporte": esporte, "liga": nome, "jogo": f"{casa} x {fora}", "inicio": ini.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "casa": casa_nome, "referencia": "Pinnacle", "n_casas": 2, "e_melhor_odd": True,
                    "evento_id": f"k{ke['id']}", "sport_key": sport_key, "casa_time": casa, "fora_time": fora, "origem": "coletor", **({"cobertura": True} if coberto else {})}
            if novo:
                fresco.comparar(base, copia, pj, of)
            marca = lambda m: {"preco_pin": preco_de(m, pj)} if pj and not coberto and preco_de(m, pj) else {}
            cand = []  # (mercado, selecao, odd_kambi, prob_justa, info, por_modelo)
            # 1x2 e gols: referência Pinnacle
            if pj and pj["h2h"] and of["h2h"]:
                ref = {casa: pj["h2h"].get("home"), "Draw": pj["h2h"].get("draw"), fora: pj["h2h"].get("away")}
                ref = {k: v for k, v in ref.items() if v}
                if len(ref) == (2 if esporte == "Basquete" else 3):
                    pj_ = _shin(ref)
                    info = {"referencia": "Pinnacle", "n_casas": 2, "odds_referencia": ref,
                            "prob_justa": {k: round(v, 4) for k, v in pj_.items()},
                            "melhores": {k: {"odd": v, "casa": casa_nome} for k, v in of["h2h"].items()}}
                    for sel, odd in of["h2h"].items():
                        if sel in pj_:
                            cand.append(("h2h", sel, odd, pj_[sel], info, False))
            for campo in ("totals", "escanteios"):  # gols e escanteios: referência Pinnacle (sharp)
                if not pj or not pj[campo]:
                    continue
                for linha, lados in pj[campo].items():
                    k = of[campo].get(linha)
                    ref = {"Over": lados.get("over"), "Under": lados.get("under")}
                    if not k or None in ref.values():
                        continue
                    pj_ = _shin(ref)
                    info = {"referencia": "Pinnacle", "n_casas": 2,
                            "odds_referencia": {f"Over {linha:g}": ref["Over"], f"Under {linha:g}": ref["Under"]},
                            "prob_justa": {f"{l} {linha:g}": round(p, 4) for l, p in pj_.items()},
                            "melhores": {f"{l} {linha:g}": {"odd": o, "casa": casa_nome} for l, o in k.items()}}
                    if esporte == "Futebol" and linha % 1 != .5:  # asiática (9, 9,25...): devolve parte da aposta (pedido do usuário, 28/12/2026)
                        fator = _fator_ev(linha, {**{l: p for l, p in (pj.get("_prevista") or {}).get(campo, {}).items() if l % 1 == .5},
                                                  **{l: _shin({"o": x["over"], "u": x["under"]})["o"] for l, x in pj[campo].items() if l % 1 == .5 and len(x) == 2}})
                        if fator is None:
                            continue
                        info["fator_ev"] = round(fator, 4)
                    if esporte == "Basquete" and nome in PERFIL_BASQ and campo == "totals":
                        po = _mistura_nba(cfg, casa, fora, 0, linha, None, pj_["Over"], info, PERFIL_BASQ[nome])
                        if po is None:
                            continue
                        pj_ = {"Over": po, "Under": 1 - po}
                    for lado, odd in k.items():
                        cand.append((campo, f"{lado} {linha:g}", odd, pj_[lado], info, False))
            if esporte == "Futebol" and pj and pj["escanteios"] and cfg.get("odds_api_escanteios", True):
                itens, melhor_k = [], -0.5
                for linha, lados in pj["escanteios"].items():
                    if linha % 1 != 0.5 or not lados.get("over") or not lados.get("under"):
                        continue  # linha inteira devolve a aposta e inflaria o EV
                    pr = _shin({"Over": lados["over"], "Under": lados["under"]})
                    info = {"referencia": "Pinnacle", "n_casas": 2, "melhores": {},
                            "odds_referencia": {f"Over {linha:g}": lados["over"], f"Under {linha:g}": lados["under"]},
                            "prob_justa": {f"{l} {linha:g}": round(p, 4) for l, p in pr.items()}}
                    for lado, p in pr.items():
                        k = (of["escanteios"].get(linha) or {}).get(lado)
                        if k and cfg["odd_minima"] <= k <= cfg["odd_maxima"]:
                            melhor_k = max(melhor_k, p * k - 1)
                        itens.append({"base": {**base, **marca("escanteios")}, "mercado": "escanteios", "selecao": f"{lado} {linha:g}", "p": p, "info": info})
                if itens and melhor_k < cfg["ev_minimo"]:
                    ESCANTEIOS_PIN.append({"base": {**base, **marca("escanteios")}, "itens": itens, "ev_kambi": melhor_k})
            # AMBAS MARCAM (método): só "Sim", e só quando o cenário do método se confirma; preço justo = Pinnacle
            if esporte == "Futebol" and pj and len(pj.get("btts") or {}) == 2 and len(of.get("btts") or {}) == 2 and cfg.get("btts", True):
                try:
                    import futebol_perfil
                    from analista import ESPN
                    import contexto as ctx_
                    nec = [ctx_.necessidade(sport_key, casa), ctx_.necessidade(sport_key, fora)]
                    met = futebol_perfil.metodo_btts(ESPN.get(sport_key), casa, fora, pj.get("h2h") or {}, nec)
                except Exception:
                    met = None
                if met and met["ok"]:
                    pj_ = _shin(pj["btts"])
                    info = {"referencia": "Pinnacle", "n_casas": 2, "odds_referencia": dict(pj["btts"]),
                            "prob_justa": {k: round(v, 4) for k, v in pj_.items()}, "metodo_btts": met["txt"],
                            "melhores": {k: {"odd": v, "casa": casa_nome} for k, v in of["btts"].items()}}
                    cand.append(("btts", "Sim", of["btts"]["Sim"], pj_["Sim"], info, False))
                    if pj_["Sim"] * of["btts"]["Sim"] - 1 < cfg["ev_minimo"]:  # Kambi já paga valor? então não gasta cota
                        METODO_BTTS.append({"base": {**base, **marca("btts")}, "p_sim": pj_["Sim"], "info": info})
            if esporte == "Futebol" and pj and cfg.get("futebol_mercados_novos", True):
                try:
                    cand += candidatos_novos(casa, fora, pj, of, casa_nome)
                except Exception as e:
                    erros.append(f"mercados novos {base['jogo']}: {e}")
            if esporte == "Basquete" and pj and pj.get("spreads") and of["spreads"]:  # handicap (basquete): referência Pinnacle
                for linha, lados in pj["spreads"].items():
                    k = of["spreads"].get(linha)
                    if not k or len(k) != 2:
                        continue
                    pj_ = _shin(lados)
                    nomes = {"home": f"{casa} {linha:+g}", "away": f"{fora} {-linha:+g}"}
                    info = {"referencia": "Pinnacle", "n_casas": 2,
                            "odds_referencia": {nomes[l]: o for l, o in lados.items()},
                            "prob_justa": {nomes[l]: round(p, 4) for l, p in pj_.items()},
                            "melhores": {nomes[l]: {"odd": o, "casa": casa_nome} for l, o in k.items()}}
                    for lado, odd in k.items():
                        cand.append(("spreads", nomes[lado], odd, pj_[lado], info, False))
            if esporte == "Basquete" and pj and pj.get("parciais") and of["parciais"]:
                # totais por time, 1º tempo e quartos: referência Pinnacle
                PER = {0: ("pontos_time", ""), 1: ("pontos_1t", ""), 3: ("pontos_q1", ""), 4: ("pontos_q2", ""),
                       5: ("pontos_q3", ""), 6: ("pontos_q4", "")}
                for (per, lado_t), linhas in pj["parciais"].items():
                    k_l = of["parciais"].get((per, lado_t))
                    if per not in PER or not k_l:
                        continue
                    merc = PER[per][0] + ("_time" if lado_t and per != 0 else "")
                    time_ = (casa if lado_t == "home" else fora) if lado_t else None
                    for linha, lados in linhas.items():
                        k = k_l.get(linha)
                        if not k or len(k) != 2:
                            continue
                        pj_ = _shin({"Over": lados["over"], "Under": lados["under"]})
                        rot = lambda l: (f"{time_} " if time_ else "") + f"{l} {linha:g}"
                        info0 = {}
                        if nome in PERFIL_BASQ:
                            po = _mistura_nba(cfg, casa, fora, per, linha, lado_t, pj_["Over"], info0, PERFIL_BASQ[nome])
                            if po is None:
                                continue  # perfil por quarto contradiz o mercado: fica de fora
                            pj_ = {"Over": po, "Under": 1 - po}
                        info = {"referencia": "Pinnacle", "n_casas": 2,
                                "odds_referencia": {rot("Over"): lados["over"], rot("Under"): lados["under"]},
                                "prob_justa": {rot(l): round(p, 4) for l, p in pj_.items()},
                                "melhores": {rot(l): {"odd": o, "casa": casa_nome} for l, o in k.items()}, **info0}
                        for lado, odd in k.items():
                            cand.append((merc, rot(lado), odd, pj_[lado], info, False))
            com_pin_esc = bool(pj and pj["escanteios"])
            # chutes ao gol, finalizações (e escanteios sem Pinnacle): modelo ancorado no mercado
            tipos = ["chutes_gol", "finalizacoes"] + ([] if com_pin_esc else ["escanteios"])
            if fd and any(of[t] or of[f"{t}_time"] for t in tipos):
                mod = modelo_chutes(fd, casa, fora, casar)
                if mod:
                    peso_mod = cfg.get("modelo_peso", 0.4)
                    for tipo in tipos:
                        m = mod[tipo]
                        linhas = [(None, linha, lados, m["total"]) for linha, lados in of[tipo].items()]
                        if not com_pin_esc or tipo != "escanteios":
                            for (time_, linha), lados in of[f"{tipo}_time"].items():
                                lado_t = "casa" if casar(time_, [casa, fora]) == casa else "fora"
                                linhas.append((time_, linha, lados, m[lado_t]))
                        for time_, linha, lados, media in linhas:
                            if len(lados) != 2:
                                continue  # sem os dois lados não dá para tirar a margem do mercado
                            pm = _shin(lados)
                            po = _nb_acima(media, m["disp" if time_ is None else "disp_time"], linha)
                            if abs(po - pm["Over"]) > cfg.get("modelo_divergencia_max", 0.12):
                                continue  # modelo muito longe do mercado: o mais provável é o modelo estar errado
                            for lado, odd in lados.items():
                                p = (1 - peso_mod) * pm[lado] + peso_mod * (po if lado == "Over" else 1 - po)
                                merc = tipo if time_ is None else f"{tipo}_time"
                                sel = f"{lado} {linha:g}" if time_ is None else f"{time_} {lado} {linha:g}"
                                cand.append((merc, sel, odd, p, {"referencia": "Mercado 60% + modelo 40%",
                                                                 "contexto": mod["contexto"],
                                                                 "media_esperada": round(media, 2),
                                                                 "prob_modelo": round(po if lado == "Over" else 1 - po, 4),
                                                                 "prob_mercado": round(pm[lado], 4)}, True))
            for mercado, sel, odd, p, info, por_modelo in cand:
                ev = (p * odd - 1) * info.get("fator_ev", 1)
                if (not por_modelo and mercado in ("h2h", "totals", "spreads", "pontos_time", "pontos_1t", "gols_time") and cfg.get("odds_api_quase_ev", -0.04) <= ev < cfg["ev_minimo"]
                        and cfg["odd_minima"] <= odd <= cfg["odd_maxima"]):
                    QUASE_VALOR.append({"base": {**base, **marca(mercado)}, "mercado": mercado, "selecao": sel, "p": p, "info": info, "ev_kambi": ev})
                na_faixa = cfg["odd_minima"] <= odd <= cfg["odd_maxima"]
                minimo = cfg.get("chutes_ev_minimo", 0.08) if por_modelo else cfg["ev_minimo"]
                desaj = (not por_modelo and ev >= cfg.get("desajuste_ev_minimo", 0.08)
                         and cfg.get("desajuste_odd_minima", 1.2) <= odd <= cfg.get("desajuste_odd_maxima", 10))
                maximo = cfg.get("chutes_ev_maximo", 0.20) if por_modelo else cfg.get("ev_maximo", 0.15)
                if desaj and ev > cfg.get("desajuste_ev_maximo", 0.25):
                    desaj = False  # EV irreal: provável erro de dado
                if not ((na_faixa and minimo <= ev <= maximo) or desaj):
                    continue
                teto = cfg["aposta_maxima_pct"] if na_faixa else cfg.get("desajuste_aposta_maxima_pct", 0.02)
                if por_modelo:
                    teto = min(teto, cfg.get("chutes_aposta_maxima_pct", 0.02))
                frac = min(ev / (odd - 1) * cfg["fracao_kelly"], teto)
                apostas.append({**base, "casa": getattr(odd, "casa", None) or casa_nome, "mercado": mercado, "selecao": sel, "odd": odd, "odd_justa": round(1 / p, 3),
                                "prob": round(p, 4), "ev": round(ev, 4), "stake": round(cfg["banca"] * frac, 2),
                                "stake_pct": round(frac, 4),
                                "unidades": round(cfg["banca"] * frac / cfg.get("unidade", cfg["banca"] / 100), 2),
                                "referencia": info["referencia"], "mercado_info": info, "desajustada": desaj,
                                "por_modelo": por_modelo, "versao_modelo": VERSAO_MODELO if por_modelo else ""})
                if not por_modelo:
                    apostas[-1].update(marca(mercado))
                    if novo:  # quanto a cópia velha diria da mesma odd
                        try:
                            pc = prob_fechamento(apostas[-1], copia)
                        except Exception:
                            pc = None
                        apostas[-1]["ev_copia"] = round(pc * odd - 1, 4) if pc else None
    listas.fechar()
    return apostas, eventos, erros


# ---------------------------------------------------------------- fechamento (CLV)
_PER_FECH = {"pontos_time": 0, "pontos_1t": 1, "pontos_1t_time": 1, "pontos_q1": 3, "pontos_q1_time": 3,
             "pontos_q2": 4, "pontos_q3": 5, "pontos_q4": 6, "gols_time": 0, "gols_1t": 1}
MERCADOS_FECH = {"h2h", "totals", "escanteios", "spreads", "btts", "h2h_1t", "spreads_1t", *_PER_FECH}


def _num_final(sel):
    import re
    m = re.search(r"([+-]?\d+(?:\.\d+)?)$", sel)
    return float(m.group(1)) if m else None


def prob_fechamento(p, pj):
    """Probabilidade justa (Shin) da seleção da aposta p no jogo pj da Pinnacle, ou None se a linha não existe mais."""
    from analista import casar
    m, sel = p["mercado"], p["selecao"]
    lado_time = lambda nome: "home" if casar(nome, [p["casa_time"], p["fora_time"]]) == p["casa_time"] else "away"
    if m in ("h2h", "h2h_1t"):
        ref = {k: v for k, v in pj[m].items() if v}
        if len(ref) < 2:
            return None
        alvo = "draw" if sel == "Draw" else lado_time(sel)
        return _shin(ref).get(alvo)
    if m == "btts":
        return _shin(pj["btts"]).get(sel) if len(pj.get("btts") or {}) == 2 else None
    linha = _num_final(sel)
    if linha is None:
        return None
    if m in ("spreads", "spreads_1t"):
        time_ = sel[: sel.rfind(" ")].strip()
        lado = lado_time(time_)
        lados = pj[m].get(linha if lado == "home" else -linha)
        return _shin(lados).get(lado) if lados and len(lados) == 2 else None
    lado_ou = "Over" if " Over " in f" {sel} " else "Under" if " Under " in f" {sel} " else None
    if not lado_ou:
        return None
    if m in ("totals", "escanteios"):
        lados = pj[m].get(linha)
    else:
        per = _PER_FECH[m]
        time_ = sel[: sel.find(lado_ou)].strip()
        side = lado_time(time_) if (m.endswith("_time") or m == "pontos_time") else None
        lados = (pj["parciais"].get((per, side)) or {}).get(linha)
    if not lados or not lados.get("over") or not lados.get("under"):
        return None
    return _shin({"Over": lados["over"], "Under": lados["under"]})[lado_ou]


def _idade_preco(pj, ini):
    """Quantos minutos antes do jogo a fonte leu este preço (futebol, API-Football). Medido em 01/01/2027: ela só relê a cada ~4 h, e a captura a 1 minuto do
    jogo trazia preço de horas antes. Sem a hora (Pinnacle direta, basquete), nada é anotado."""
    if "em" not in pj:
        return {}
    try:
        return {"preco_min": round((ini - datetime.fromisoformat(pj["em"].replace("Z", "+00:00"))).total_seconds() / 60)}
    except (AttributeError, TypeError, ValueError):
        return {"preco_min": None}


def fechamento(apostas, ler=None):
    """Odd justa da Pinnacle agora (perto do início) para cada aposta: {chave: {odd_justa, prob, capturada, min_antes}}. ler = outra fonte dos jogos da liga (pinnradar.py)."""
    from analista import casar
    import bot
    liga_de = {sk: pid for _, pid, _, sk, _ in LIGAS + LIGAS_BASQ}
    agora = datetime.now(timezone.utc)
    out, cache = {}, {}
    for p in apostas:
        pid = liga_de.get(p.get("sport_key"))
        if not pid or p["mercado"] not in MERCADOS_FECH:
            continue
        if pid not in cache:
            try:
                cache[pid] = (ler or pinnacle)(pid)
            except Exception as e:
                if not isinstance(e, SemLeitura):  # o do basquete no modelo novo sai do robô (nba_pre.guardar_fechamento)
                    print(f"fechamento pinnacle {p.get('liga')}: {e}", flush=True)
                cache[pid] = {}
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        pj = None
        for j in cache[pid].values():
            try:
                pi = datetime.fromisoformat(j["inicio"].replace("Z", "+00:00"))
            except Exception:
                continue
            if abs((pi - ini).total_seconds()) <= 3 * 3600 and casar(p["casa_time"], [j["casa"]], 0.6) and casar(p["fora_time"], [j["fora"]], 0.6):
                pj = j
                break
        if not pj:
            continue
        try:
            pr = prob_fechamento(p, pj)
        except Exception:
            pr = None
        ref = None
        if not pr:  # a linha exata saiu do ar (o mercado andou): estima pela linha mais próxima da Pinnacle
            try:
                import clv
                pr, ref = clv.estimar(p, pj, _PER_FECH, _num_final, casar, _shin) or (None, None)
            except Exception as e:
                print(f"fechamento estimado {p.get('jogo')}: {e}", flush=True)
        if pr and 0 < pr < 1:
            out[bot.chave_fech(p)] = {"odd_justa": round(1 / pr, 3), "prob": round(pr, 4), "capturada": agora.isoformat(timespec="seconds"),
                                      "min_antes": round((ini - agora).total_seconds() / 60),
                                      **({"linha_ref": ref} if ref is not None else {}), **_idade_preco(pj, ini)}
    return out


# ---------------------------------------------------------------- disponibilidade da odd na Kambi (Unibet)
def odd_kambi(p, of):
    """Odd atual da Kambi para a seleção da aposta p (ofertas of de kambi_ofertas), ou None se saiu do ar."""
    m, sel = p["mercado"], p["selecao"]
    if m in ("h2h", "btts", "h2h_1t"):
        return of[m].get(sel)
    linha = _num_final(sel)
    if linha is None:
        return None
    if m in ("spreads", "spreads_1t"):
        time_ = sel[: sel.rfind(" ")].strip()
        if time_ == p["casa_time"]:
            return (of[m].get(linha) or {}).get("home")
        return (of[m].get(-linha) or {}).get("away")
    lado = "Over" if " Over " in f" {sel} " else "Under" if " Under " in f" {sel} " else None
    if not lado:
        return None
    time_ = sel[: sel.find(lado)].strip()
    if m in ("totals", "escanteios", "chutes_gol", "finalizacoes"):
        return (of[m].get(linha) or {}).get(lado)
    if m in ("escanteios_time", "chutes_gol_time", "finalizacoes_time"):
        return (of[m].get((time_, linha)) or {}).get(lado)
    if m in _PER_FECH:
        side = None
        if m.endswith("_time") or m == "pontos_time":
            side = "home" if time_ == p["casa_time"] else "away" if time_ == p["fora_time"] else None
            if side is None:
                return None
        return ((of["parciais"].get((_PER_FECH[m], side)) or {}).get(linha) or {}).get(lado)
    return None


def conferir_kambi(apostas):
    """Reconsulta na Kambi a odd de cada aposta (só as da nossa API, evento_id 'k...'). {chave: odd atual ou None}."""
    import bot
    out, cache = {}, {}
    for p in apostas:
        eid = str(p.get("evento_id", ""))
        if not eid.startswith("k") or "kambi" not in p.get("casa", "").lower():
            continue
        if eid not in cache:
            try:
                if p.get("esporte") == "Basquete" and (n := _novas()):
                    n.JOGOS_BASQ.add(eid[1:])                    # a lista do dia pode ter sido lida por outro programa
                cache[eid] = kambi_ofertas({"id": eid[1:], "homeName": p["casa_time"], "awayName": p["fora_time"], "sport": "BASKETBALL" if p.get("esporte") == "Basquete" else ""})
                time.sleep(0.15)
            except Exception as e:  # só 404 quer dizer que o evento saiu do ar; falha de rede ou descanso não é "odd sumiu"
                cache[eid] = None if getattr(e, "code", None) == 404 else False
        of = cache[eid]
        if of is False:
            continue
        try:
            out[bot.chave_fech(p)] = odd_kambi(p, of) if of else None
        except Exception:
            out[bot.chave_fech(p)] = None
    return out
