"""Desfalques da NBA pelo relatório OFICIAL da liga (pedido do usuário, 28/12/2026: "veja uma forma de saber os desfalques da NBA").

É o PDF público que os times são obrigados a preencher, refeito a cada 15 minutos no dia do jogo. Vem primeiro; a balldontlie completa o time que
ainda não enviou e assume se o relatório falhar. Quem está fora por ser da G League (contrato de duas vias, emprestado) não conta como desfalque.
No máximo 3 endereços por rodada; recusa não é insistida."""
import io
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

URL = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{}.pdf"
SITUACOES = "Out|Doubtful|Questionable|Probable|Available"
VALE = 900
_COPIA = {}                       # "t" -> relógio, "d" -> relatório lido (ou None)
_LINHA = re.compile(rf"^(.+?, .+?) ({SITUACOES})(?: (.*))?$")
_INICIO = re.compile(r"^(?:(\d\d/\d\d/\d{4}) )?(?:\d\d:\d\d \(ET\) )?(?:[A-Z]{3}@[A-Z]{3} )?")
_CABECALHO = re.compile(r"Injury Report: \S+ \S+ [AP]M|Page \d+ of \d+|Game Date .*? Reason(?= |$)")
_SUFIXO = re.compile(r" (?:Jr\.?|Sr\.?|II|III|IV)$")


def nova_york(t):
    try:
        from zoneinfo import ZoneInfo
        return t.astimezone(ZoneInfo("America/New_York"))
    except Exception:             # Windows sem a tabela de fusos: horário de inverno, que vale na maior parte da temporada
        return t.astimezone(timezone(timedelta(hours=-5)))


def _texto(pdf):
    """Uma linha por jogador. O PDF guarda cada palavra solta, na ordem certa: a linha acaba quando a palavra volta para uma coluna mais à esquerda.
    As colunas saem do cabeçalho da 1ª página."""
    import pypdf
    palavras = []
    for n, pg in enumerate(pypdf.PdfReader(io.BytesIO(pdf)).pages):
        pg.extract_text(visitor_text=lambda t, cm, tm, *_: palavras.extend((n, tm[4] * cm[0] + cm[4], x) for x in t.split()))
    col = {}
    for _, x, t in palavras[:40]:
        col.setdefault(t, x)
    limites = [col["Matchup"], col["Team"], col["Player"], col["Current"], col["Reason"]]   # outro desenho do relatório: KeyError, e vale a balldontlie
    linhas, antes = [[]], (0, 0)
    for n, x, t in palavras:
        aqui = (n, sum(x >= l - 3 for l in limites))
        if aqui[0] != antes[0] or aqui[1] < antes[1]:
            linhas.append([])
        linhas[-1].append(t)
        antes = aqui
    return "\n".join(" ".join(l) for l in linhas)


def ler(texto):
    """{(data "12/28/2026", apelido do time): [(jogador, situação, motivo)] ou None se o time ainda não enviou}."""
    from balldontlie import IDS
    out, dia, time_, ult = {}, None, None, None
    for l in (" ".join(x.split()) for x in texto.splitlines()):
        l = _CABECALHO.sub("", re.sub(r"(?<=\w)- (?=\w)", "-", l)).strip()   # "Jackson- Davis": o PDF parte o nome no hífen
        if not l:
            continue
        m = _INICIO.match(l)
        dia, l = m[1] or dia, l[m.end():]
        novo = next(((k, x) for k in IDS if (x := re.match(rf"(?:[A-Z][\w.]* ){{1,2}}{k}(?: |$)", l))), None)
        if novo:
            time_, l, ult = novo[0], l[novo[1].end():], None
            out.setdefault((dia, time_), [])
        if l.upper().startswith("NOT YET SUBMITTED"):
            out[dia, time_], ult = None, None
        elif (x := _LINHA.match(l)) and time_ and out.get((dia, time_)) is not None:
            sobrenome, _, nome = x[1].partition(", ")
            ult = [f"{nome} {_SUFIXO.sub('', sobrenome)}", x[2], x[3] or ""]
            out[dia, time_].append(ult)
        elif ult and l:           # motivo que continua na linha de baixo
            ult[2] = f"{ult[2]} {l}".strip()
    return {k: v if v is None else [tuple(x) for x in v] for k, v in out.items()}


def _baixar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "python-client/1.0"}), timeout=20) as r:
        return r.read()


def relatorio(agora=None):
    """O relatório mais novo, ou None."""
    import fontes
    if fontes.SO_PAGAS[0]:          # só fonte paga: valem os desfalques da balldontlie
        return None
    if _COPIA and time.monotonic() - _COPIA["t"] < VALE:
        return _COPIA["d"]
    t, d = nova_york(agora or datetime.now(timezone.utc)) - timedelta(minutes=3), None
    t -= timedelta(minutes=t.minute % 15)
    for i in range(3):
        try:
            d = ler(_texto(_baixar(URL.format(f"{t - timedelta(minutes=15 * i):%Y-%m-%d_%I_%M%p}"))))
            break
        except urllib.error.HTTPError as e:
            if e.code not in (403, 404):   # 403/404 = o desse horário não existe
                print(f"relatório de lesões da NBA: HTTP {e.code}", flush=True)
                break
        except Exception as e:
            print(f"relatório de lesões da NBA: {type(e).__name__}", flush=True)
            break
    _COPIA.update(t=time.monotonic(), d=d or None)
    return _COPIA["d"]


def desfalques(times, inicio):
    """(["Time: Jogador - Situação (motivo)"], fonte) dos times pedidos; (None, "") se nem o relatório nem a balldontlie responderam."""
    import balldontlie
    from balldontlie import IDS
    dia = f"{nova_york(datetime.fromisoformat(inicio.replace('Z', '+00:00'))):%m/%d/%Y}"
    rel, out, falta = relatorio() or {}, [], []
    for nome in times:
        js = rel.get((dia, next((k for k in IDS if nome.endswith(k)), None)))
        if js is None:
            falta.append(nome)
            continue
        out += [f"{nome}: {j} - {s} ({re.sub(r'^Injury/Illness - ', '', m) or 'sem motivo'})" for j, s, m in js if s != "Available" and not m.startswith("G League")]
    if falta:
        r = balldontlie.desfalques(falta)
        if r is None:
            return (None, "") if len(falta) == len(times) else (out + [f"{t}: relatório oficial ainda não enviado" for t in falta], "relatório oficial da NBA")
        return out + r, "balldontlie" if len(falta) == len(times) else "relatório oficial da NBA e balldontlie"
    return out, "relatório oficial da NBA"
