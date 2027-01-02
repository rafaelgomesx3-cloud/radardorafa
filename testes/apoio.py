"""Base dos testes: importar ANTES dos módulos do projeto.

Sem internet, sem gravar em dados/ ou web/ e com a data fixa, para o resultado ser sempre o mesmo. Se um teste tentar sair
disso, ele falha no fim, mesmo que o código do robô engula o erro. RADAR_DATA=2026-12-31T23:30 roda os testes em outra data."""
import atexit
import datetime as _dt
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(RAIZ))
os.chdir(RAIZ)
for _k in ("ODDS_API_KEY", "ODDSPAPI_KEY", "TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID", "GEMINI_API_KEY", "GROQ_API_KEY", "GITHUB_TOKEN", "NTFY_TOPICO", "STATS_PASTA", "BALLDONTLIE_KEY", "SPORTSAPI_KEY", "API_FOOTBALL_KEY", "RESEND_KEY", "AVISO_EMAIL", "MOVIODDS_KEY", "PINNODDS_KEY", "PINNRADAR_KEY"):
    os.environ.pop(_k, None)  # um teste nunca usa chave de verdade
os.environ["VIVO_PASTA"] = str(RAIZ / "dados")  # no PC seria a cópia do repositório privado, que o vigia abaixo não protege

try:
    import penaltyblog.implied  # noqa: F401  carregado com a data de verdade: numpy e pandas caem se a data já estiver trocada
except ImportError:
    pass  # sem ele vale a conta simples de coletor._shin

_real_dt, _real_d = _dt.datetime, _dt.date
_desvio = _real_dt.fromisoformat(os.environ.get("RADAR_DATA") or "2027-01-05T15:00").replace(tzinfo=_dt.timezone.utc) - _real_dt.now(_dt.timezone.utc)


class _Tipo(type):
    def __instancecheck__(cls, x):
        return isinstance(x, _real_dt)


class _Agora(_real_dt, metaclass=_Tipo):
    @classmethod
    def now(cls, tz=None):
        t = _real_dt.now(_dt.timezone.utc) + _desvio
        return t.astimezone(tz) if tz else t.replace(tzinfo=None)


class _TipoDia(type):
    def __instancecheck__(cls, x):
        return isinstance(x, _real_d)


class _Hoje(_real_d, metaclass=_TipoDia):
    @classmethod
    def today(cls):
        return (_real_dt.now(_dt.timezone.utc) + _desvio).date()


_dt.datetime, _dt.date = _Agora, _Hoje
PROIBIDO = []


def _vigia(evento, args):
    if evento in ("socket.connect", "socket.getaddrinfo"):
        PROIBIDO.append(f"internet: {args[0] if evento.endswith('info') else args[1]}")
        raise OSError("teste sem internet")
    if evento == "open" and isinstance(args[0], (str, os.PathLike)):
        modo, flags = args[1], args[2] or 0
        if (isinstance(modo, str) and set(modo) & set("wax+")) or (modo is None and flags & (os.O_WRONLY | os.O_RDWR)):
            p = Path(os.path.abspath(args[0]))
            if p.is_relative_to(RAIZ / "dados") or p.is_relative_to(RAIZ / "web"):
                PROIBIDO.append(f"gravação: {p.relative_to(RAIZ)}")
                raise PermissionError("teste não grava nos dados do radar")


sys.addaudithook(_vigia)


@atexit.register
def _fim():
    if PROIBIDO:
        print("FALHOU: o teste tentou sair do isolamento:", *sorted(set(PROIBIDO)), sep="\n  ", flush=True)
        os._exit(3)


import ferias  # noqa: E402  depois da troca da data

import espn  # noqa: E402

import coletor  # noqa: E402

coletor.LOTE[0] = False  # o pacote de odds da Unibet tem teste próprio; os outros trocam kambi_ofertas
espn._CONFIG["v"] = False  # os testes não dependem do modelo ligado no config de verdade; os do modelo novo ligam fontes.LIGADO
espn.DISCO[0] = None  # idem para a cópia em disco
espn.PC[0] = False  # o limite do PC grava arquivo; os testes que precisam dele ligam por conta própria
ferias.ARQ = RAIZ / "dados" / "nenhuma_liga_de_ferias.json"  # os testes não dependem das férias de hoje
