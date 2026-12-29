"""Porta única das consultas à ESPN (26/12/2026, pedido do usuário: "temos que criar um mecanismo pra evitar bloqueio").

A ESPN passou a responder 403 a este PC e o robô não percebia. O mecanismo é consultar menos e parar quando ela recusa; nunca
disfarçar a origem (outro IP, proxy ou navegador trocado).
  1. cópia: a mesma página não é pedida de novo enquanto vale (a liquidação pedia o placar uma vez por APOSTA, não por jogo);
     Calendário de mês ENCERRADO fica 24 h em disco e serve às rodadas seguintes: era a página mais pedida, e não muda mais (27/12/2026).
     Médias da temporada (calendário do mês atual usado nos perfis, números e líderes dos times da NBA, tabela da NBA) ficam em disco só até
     as 4h da manhã seguinte, depois do último jogo da noite: time não joga duas vezes no dia (28/12/2026). Lesões e elenco, nunca;
  2. ritmo: intervalo mínimo entre consultas, mesmo com várias tarefas ao mesmo tempo;
  3. descanso: 429 na hora, ou 3 recusas seguidas, param tudo por 10, 20, 40 e até 60 min; depois, uma consulta só decide se volta;
  4. contagem: entra na saúde das fontes, junto com a Pinnacle e a Unibet (com quantos bloqueios e quantos minutos), e gera um aviso por e-mail.
No PC (fora do GitHub) o limite é mais duro: 1 consulta por segundo, 300 por dia e 24 h de descanso na 1ª recusa."""
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

RECUSAS = (401, 403, 429, 451)
PC = [not os.environ.get("GITHUB_ACTIONS")]
ARQ_PC = Path(__file__).resolve().parent / ".espn_pc.json"  # fora do git: contagem do dia e descanso do PC
LIMITE_PC, DESCANSO_PC = 300, 24 * 3600
INTERVALO = [0.1]      # segundos entre consultas no GitHub; base_stats.py, que baixa muito de uma vez, usa mais
MAX_COPIAS, MAX_BYTES = 200, 60_000_000

DISCO = [Path(__file__).resolve().parent / ".cache_espn"]  # fora do git; entre as rodadas do GitHub vai pelo actions/cache. None = desligado
VALE_DISCO = 24 * 3600
FIM_DO_MES = timedelta(days=2)  # folga: jogo adiado por horas ou que atravessa a meia-noite ainda conta no mês
_COPIA = {}            # url -> (vence, corpo)
_EST = {"seguidas": 0, "nivel": 0, "ate": 0.0, "proxima": 0.0, "avisado": False}
_TRAVA = threading.Lock()
_EM_CURSO = {}         # url -> trava: duas tarefas não pedem a mesma página ao mesmo tempo
_DEPOIS = {}           # jogo sem resposta -> quando procurar de novo
FALHAS = [0]


def _disco_ligado():
    try:
        return json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8")).get("espn_disco", True)
    except (OSError, ValueError):
        return True


if not _disco_ligado():
    DISCO[0] = None


def eh(url):
    return re.match(r"https?://[^/]*\bespn\.com/", url) is not None


def tipo(url):
    p = url.split("?")[0].rsplit("/", 1)[-1]
    if p == "scoreboard":
        return "calendário do mês" if re.search(r"dates=\d{6}(&|$)", url) else "placar do dia"
    return {"summary": "ficha do jogo", "standings": "tabela"}.get(p, "times")


def _vale(url, corpo):
    """Por quantos segundos a cópia serve. Jogo rolando: 10 s (o monitor já tem o ritmo dele em sincronia.espn)."""
    t = tipo(url)
    if t == "ficha do jogo":
        try:
            fim = json.loads(corpo)["header"]["competitions"][0]["status"]["type"].get("completed") is True
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            fim = False
        return 600 if fim else 10
    return {"placar do dia": 60, "calendário do mês": 600}.get(t, 1800)


# ---------------------------------------------------------------- cópia em disco: mês encerrado e médias da temporada
VIRA = 7  # hora UTC (4h de Brasília)
DO_DIA = re.compile(r"/basketball/(?:leagues/)?nba/(?:standings|teams/\d+/statistics|seasons/\d+/types/2/teams/\d+/leaders)(?:\?|$)")
CHAVES_DO_DIA = {"standings": "children", "statistics": "results", "leaders": "categories"}


def _do_dia(url, agora):
    """Página que só muda com jogo encerrado. O calendário do mês atual conta apenas no formato dos perfis (limit=1000)."""
    return DO_DIA.search(url) is not None or re.search(rf"/scoreboard\?dates={agora:%Y%m}&limit=1000$", url) is not None


def _serve(url, quando, agora):
    """A cópia feita em `quando` (segundos) ainda serve?"""
    if not 0 <= agora.timestamp() - quando < VALE_DISCO:
        return False
    if _encerrado(url, agora):
        return True
    virada = agora.replace(hour=VIRA, minute=0, second=0, microsecond=0)
    return quando >= (virada if agora >= virada else virada - timedelta(days=1)).timestamp()


def _encerrado(url, agora):
    m = re.search(r"/scoreboard\?dates=(\d{4})(\d\d)(&|$)", url)
    if not m or not 1 <= int(m[2]) <= 12:
        return False
    ano, mes = int(m[1]), int(m[2])
    return agora >= datetime(ano + mes // 12, mes % 12 + 1, 1, tzinfo=timezone.utc) + FIM_DO_MES


def _arquivo(url):
    return DISCO[0] / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.z"


def _do_disco(url):
    """Corpo guardado que ainda serve, ou None. Arquivo estragado ou vencido é como se não existisse."""
    agora = datetime.now(timezone.utc)
    if not DISCO[0] or not (_encerrado(url, agora) or _do_dia(url, agora)):
        return None
    try:
        quando, corpo = zlib.decompress(_arquivo(url).read_bytes()).split(b"\n", 1)
        serve = _serve(url, float(quando), agora)
    except (OSError, ValueError, zlib.error):
        return None
    return corpo if serve else None


def _para_o_disco(url, corpo):
    """A hora vai dentro do arquivo: a data do arquivo muda quando o GitHub traz a cópia de uma rodada para outra."""
    agora = datetime.now(timezone.utc)
    if not DISCO[0] or not (_encerrado(url, agora) or _do_dia(url, agora)):
        return
    try:
        d, chave = json.loads(corpo), CHAVES_DO_DIA.get(url.split("?")[0].rsplit("/", 1)[-1])
        if not (d[chave] if chave else isinstance(d["events"], list)):
            return
        DISCO[0].mkdir(exist_ok=True)
        novo = _arquivo(url).with_suffix(f".{os.getpid()}-{threading.get_ident()}")
        novo.write_bytes(zlib.compress(b"%d\n" % agora.timestamp() + corpo, 6))
        novo.replace(_arquivo(url))  # troca de uma vez: ninguém lê pela metade
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"cópia da ESPN em disco: {type(e).__name__}", flush=True)


def limpar_disco():
    """Apaga o que passou de 24 h: a cópia é temporária, não uma base de dados."""
    n = 0
    for f in DISCO[0].glob("*") if DISCO[0] and DISCO[0].is_dir() else []:
        try:
            velho = not 0 <= datetime.now(timezone.utc).timestamp() - float(zlib.decompress(f.read_bytes()).split(b"\n", 1)[0]) < VALE_DISCO
        except (OSError, ValueError, zlib.error):
            velho = True
        if velho:
            f.unlink(missing_ok=True)
            n += 1
    return n


def _guardar(url, corpo):
    agora = time.monotonic()
    _COPIA[url] = (agora + _vale(url, corpo), corpo)
    for k in [k for k, v in _COPIA.items() if v[0] <= agora]:
        _COPIA.pop(k, None)
    while len(_COPIA) > MAX_COPIAS or sum(len(v[1]) for v in _COPIA.values()) > MAX_BYTES:
        _COPIA.pop(next(iter(_COPIA)))


def _contas():
    return coletor._SAUDE.setdefault("ESPN", {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})


def _mais(campo, n=1):
    c = _contas()
    c[campo] = c.get(campo, 0) + n


# ---------------------------------------------------------------- PC
def _ler_pc():
    try:
        return json.loads(ARQ_PC.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _conferir_pc():
    """Conta a consulta do dia; recusa se o PC estiver de descanso ou no limite."""
    d, hoje = _ler_pc(), f"{datetime.now(coletor.TZ_BR):%Y-%m-%d}"
    if d.get("ate") and datetime.now(timezone.utc) < datetime.fromisoformat(d["ate"]):
        raise coletor.EmDescanso(f"ESPN: este PC foi recusado e descansa até {datetime.fromisoformat(d['ate']).astimezone(coletor.TZ_BR):%d/%m %H:%M}")
    n = d.get("n", 0) if d.get("dia") == hoje else 0
    if n >= LIMITE_PC:
        raise coletor.EmDescanso(f"ESPN: limite de {LIMITE_PC} consultas por dia neste PC")
    ARQ_PC.write_text(json.dumps({"dia": hoje, "n": n + 1}), encoding="utf-8")


def descansar_pc(motivo):
    d = _ler_pc()
    d.update(ate=(datetime.now(timezone.utc) + timedelta(seconds=DESCANSO_PC)).isoformat(), motivo=motivo)
    ARQ_PC.write_text(json.dumps(d), encoding="utf-8")


# ---------------------------------------------------------------- consulta
def em_descanso():
    return time.monotonic() < _EST["ate"]


_CONFIG = {}


def desligada():
    """Modelo de 30/12 ("fontes_diretas": false): nenhuma consulta sai para a ESPN, nem de programa que não leu a configuração (base_stats.py)."""
    if coletor._novas():
        return True
    if "v" not in _CONFIG:
        try:
            _CONFIG["v"] = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8")).get("fontes_diretas", True) is False
        except (OSError, ValueError):
            _CONFIG["v"] = False
    return _CONFIG["v"]


def falhando():
    """A ESPN está recusando? Quem liquida usa para não marcar "sem placar" por culpa do bloqueio."""
    if desligada():
        import sem_espn
        return sem_espn.falhando()
    return _EST["seguidas"] > 0


def _vez():
    """Espera a vez desta consulta; devolve a hora em que ela saiu."""
    with _TRAVA:
        falta = _EST["ate"] - time.monotonic()
        if falta > 0:
            _mais("poupadas")
            raise coletor.EmDescanso(f"ESPN em descanso por mais {falta:.0f} s (recusou consultas)")
        if PC[0]:
            _conferir_pc()
        agora = time.monotonic()
        vai = max(agora, _EST["proxima"])
        _EST["proxima"] = vai + (1.0 if PC[0] else INTERVALO[0])
    if vai > agora:
        time.sleep(vai - agora)
        if em_descanso():  # outra tarefa foi recusada enquanto esta esperava
            _mais("poupadas")
            raise coletor.EmDescanso("ESPN em descanso (recusou consultas)")
    return vai


def _recusada(e, url, saiu):
    with _TRAVA:
        c = _contas()
        c["recusas"] += 1
        c["ultima"] = f"{datetime.now(coletor.TZ_BR):%d/%m %H:%M} HTTP {e.code}"
        qual = f"{tipo(url)} (HTTP {e.code})"
        c.setdefault("quais", {})[qual] = c.get("quais", {}).get(qual, 0) + 1
        print(f"RECUSA ESPN: HTTP {e.code} em {url.split('?')[0]}", flush=True)
        if PC[0]:
            descansar_pc(f"HTTP {e.code}")
        if saiu <= _EST.get("desde", -1e9):
            return  # já tinha saído quando o descanso começou: não aumenta a pena
        _EST["seguidas"] += 1
        if e.code != 429 and _EST["seguidas"] < 3 and not PC[0]:
            return
        _EST["seguidas"] = max(_EST["seguidas"], 3)
        if not _EST["nivel"]:
            _mais("bloqueios")
            _EST["medido"] = time.monotonic()
        _EST["nivel"] += 1
        espera = min(600 * 2 ** (_EST["nivel"] - 1), 3600)
        try:
            espera = max(espera, min(int((e.headers or {}).get("Retry-After") or 0), 6 * 3600))
        except ValueError:
            pass
        _EST["desde"] = time.monotonic()
        _EST["ate"] = _EST["desde"] + espera
        print(f"PROTEÇÃO: ESPN recusou (HTTP {e.code}); sem consultar por {espera // 60} min", flush=True)


def pegar(url, abrir):
    """Corpo da página. abrir(url) faz a consulta de verdade; levanta coletor.EmDescanso se a ESPN estiver de descanso."""
    if desligada():
        import sem_espn
        try:
            return sem_espn.pegar(url)
        except Exception:
            FALHAS[0] += 1
            raise
    c = _COPIA.get(url)
    if c and time.monotonic() < c[0]:
        _mais("repetidas")
        return c[1]
    with _TRAVA:
        t = _EM_CURSO.setdefault(url, threading.Lock())
    try:
        with t:
            c = _COPIA.get(url)
            if c and time.monotonic() < c[0]:
                _mais("repetidas")
                return c[1]
            corpo = _do_disco(url)
            if corpo is not None:
                with _TRAVA:
                    _mais("do_disco")
                    _guardar(url, corpo)
                return corpo
            return _consultar(url, abrir)
    finally:
        with _TRAVA:
            _EM_CURSO.pop(url, None)


def medir():
    """Soma os minutos de bloqueio até agora (chamada na volta e a cada gravação da saúde das fontes)."""
    if _EST["nivel"]:
        agora = time.monotonic()
        _mais("min_bloqueio", round((agora - _EST["medido"]) / 60, 1))
        _EST["medido"] = agora


def _consultar(url, abrir):
    try:
        saiu = _vez()
        corpo = abrir(url)
    except urllib.error.HTTPError as e:
        FALHAS[0] += 1
        if e.code in RECUSAS:
            _recusada(e, url, saiu)
        else:
            _mais("falhas")
        raise
    except coletor.EmDescanso:
        FALHAS[0] += 1
        raise
    except Exception:
        FALHAS[0] += 1
        _mais("falhas")
        raise
    with _TRAVA:
        if saiu > _EST.get("desde", -1e9):  # resposta de antes do descanso não prova que voltou
            medir()
            _EST.update(seguidas=0, nivel=0, ate=0.0)
        c = _contas()
        c["ok"] += 1
        c.setdefault("tipos", {})[tipo(url)] = c.get("tipos", {}).get(tipo(url), 0) + 1
        _guardar(url, corpo)
    _para_o_disco(url, corpo)
    return corpo


def achar(guardado, chave, buscar, vazio=None):
    """Id do jogo na ESPN, guardado pelo turno. Se a ESPN falhou, não guarda o "não achei": procura de novo em 5 min."""
    if chave in guardado:
        return guardado[chave]
    if time.monotonic() < _DEPOIS.get(chave, -1e9):
        return vazio
    antes = FALHAS[0]
    try:
        r = buscar()
    except Exception:
        r = vazio
    if r != vazio and (not isinstance(r, tuple) or r[1]) or FALHAS[0] == antes:
        guardado[chave] = r
    else:
        _DEPOIS[chave] = time.monotonic() + 300
    return r


def avisar(enviar):
    """Um aviso quando a ESPN bloqueia e outro quando volta. Só no monitor, que fica ligado o dia todo."""
    if _EST["nivel"] and not _EST["avisado"]:
        enviar("ESPN recusou o robô", "Parei de consultar a ESPN por um tempo e volto a tentar sozinho. Resultados e estatísticas ao vivo "
               "ficam em espera; as odds da Unibet e da Pinnacle seguem normais.")
        _EST["avisado"] = True
    elif _EST["avisado"] and not falhando():
        enviar("ESPN voltou a responder", "Resultados e estatísticas ao vivo normalizados.")
        _EST["avisado"] = False


if __name__ == "__main__":  # python espn.py: limpa a cópia vencida antes de guardar para a próxima rodada
    print(f"cópia da ESPN em disco: {limpar_disco()} página(s) vencida(s) apagada(s)")
