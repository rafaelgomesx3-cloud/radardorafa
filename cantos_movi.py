"""ESTATÍSTICAS DE CANTOS ao vivo pela MoviOdds (plano Lite), usuário, 31/12/2026: "pode programar no pc com o teto de 500 pro futebol", "sem prejudicar o basket?".
SÓ ANOTA, menos contagem(), que desde 02/01/2027 segura o canto limite quando ela conta menos cantos do que nós. Serve para comparar com a nossa fonte: quem vê o canto antes e se os números batem. A odd de cantos NÃO vem neste plano.

Uma consulta traz TODOS os jogos ao vivo: cantos de cada time com o minuto, ataques, ataques perigosos, chutes e posse. Só com jogo das ligas do monitor. Usuário, 31/12/2026: "tem que ser inteligente, sem
excessos": a cada PERTO segundos nos minutos da aposta de escanteio (38 a 44 e 83 a 89) e a cada ANTES nos que vêm antes (30 a 37 e 75 a 82), que o estudo de ataques perigosos -> canto
(12/01/2027) precisa ver. Fora disso (acréscimo, 65 a 74) não pergunta. Conta do primeiro dia: nba-calibragem/movi_cantos_uso.py. O que o futebol não gasta é do basquete.
COTA (movi.py): no máximo movi.TETO_FUT por dia. O futebol joga antes do basquete no mesmo dia da cota (9h às 9h de Brasília): sem o teto, poderia deixar a noite da NBA sem a reserva.
A consulta anda em paralelo: o monitor, que também faz a NBA, nunca espera por ela. Uma recusa aqui para só o futebol.

Grava no repositório privado (vivo.PASTA/cantos/AAAA-MM-DD/HH-movi.jsonl), 1 linha por jogo e consulta. Resumo: python cantos_movi.py"""
import gzip
import json
import os
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import analista
import coletor
import movi
import vivo

URL, PRAZO = "https://moviodds.com/odds?sport=soccer&in_play=1&stats=1", 10
NOME = "MoviOdds (cantos)"
PERTO, ANTES = 90, 180                              # segundos entre consultas: nos minutos da aposta; nos que vêm antes
JANELA = {"FIRST_HALF": (30, 38, 44), "SECOND_HALF": (75, 83, 89)}      # começa; aposta de escanteio (um pouco antes de fontes.janela_canto); a linha fecha
CAMPOS = {"cantos": "corners", "ataques": "attacks", "perigosos": "dangerous_attacks", "chutes": "shots", "gol": "shots_on_target", "posse": "possession"}
MARCAS = ("(W)", "Women", "U19", "U20", "U21", "U23", "II", "Reserves")      # feminino, base e time B só casam com o mesmo
_EST = {"t": -1e9, "ate": 0.0, "fio": None}
PRAZO_ALERTA, SERVE, VELHA = 3, 10, 90              # segundos: o alerta espera no máximo isto; a resposta serve aos outros alertas da volta; idade máxima da contagem dela
_ALERTA = [-1e9, None]
_INSISTIU = set()


def na_janela(per, minuto, corre):
    """Segundos entre consultas neste minuto, ou None fora da janela."""
    j = JANELA.get(str(per or "").upper())
    if j is None or corre is False or minuto is None or not j[0] <= minuto <= j[2]:
        return None
    return PERTO if minuto >= j[1] else ANTES


def _abrir(prazo=PRAZO):
    req = urllib.request.Request(URL, headers={"X-API-Key": movi._chave(), "User-Agent": "python", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=prazo) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)


def _marca(nome):
    return tuple(m for m in MARCAS if m in nome.split())


def achar(d, casa, fora):
    """O jogo dela com os DOIS times do nosso, na mesma categoria, ou None. Dois candidatos = nenhum. O e-soccer usa nomes de times de verdade: fica fora."""
    ms = [m for m in d.get("matches") or [] if m.get("in_play") and m.get("stats") and not (m.get("league") or "").lower().startswith("esoccer")
          and _marca(m["home"]) == _marca(casa) and _marca(m["away"]) == _marca(fora) and analista.casar(casa, [m["home"]], .6) and analista.casar(fora, [m["away"]], .6)]
    return ms[0] if len(ms) == 1 else None


def numeros(m):
    st = m["stats"]
    out = {k: [(st.get(l) or {}).get(c) for l in ("home", "away")] for k, c in CAMPOS.items()}
    out["minutos"] = [[x.get("minute"), x["team"]] for x in st.get("timeline") or [] if x.get("type") == "corner" and x.get("team")]
    out["relogio"], out["lido"] = (st.get("clock") or {}).get("minute"), st.get("updated_at")
    return out


def _gravar(jogos, d, agora):
    br = agora - timedelta(hours=3)
    arq = vivo.PASTA / "cantos" / f"{br:%Y-%m-%d}" / f"{br:%H}-movi.jsonl"
    regs = []
    for j in jogos:
        m = achar(d, j["casa"], j["fora"])
        regs.append({"t": f"{agora:%Y-%m-%dT%H:%M:%SZ}", **j, "movi": numeros(m) if m else None})       # null = ela não tem o jogo, ou o nome não bateu
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in regs)


def _buscar(jogos):
    c = coletor._SAUDE.setdefault(NOME, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0})
    try:
        d = _abrir()
        c["ok"] += 1
        _gravar(jogos, d, datetime.now(timezone.utc))
    except Exception as ex:
        cod = getattr(ex, "code", None)
        recusa = cod in (401, 402, 403, 429)
        c["recusas" if recusa else "falhas"] += 1
        _EST["ate"] = time.monotonic() + (1800 if recusa else 60)
        print(f"{NOME}: {type(ex).__name__} {cod or ''}", flush=True)


def rodar(cfg, eventos, liga_de, historico):
    """Uma vez por volta do futebol. eventos = a lista ao vivo; liga_de(evento) = nome da liga do monitor ou None; historico = aovivo.HIST (os nossos números). Nunca derruba o monitor."""
    try:
        if not cfg.get("cantos_movi", False) or not movi._chave() or time.monotonic() < max(_EST["ate"], _EST["t"] + PERTO) or _EST["fio"] and _EST["fio"].is_alive():
            return False
        jogos, passo = [], ANTES
        for e in eventos:
            ev, rel, pl = e.get("event") or {}, (e.get("liveData") or {}).get("matchClock") or {}, (e.get("liveData") or {}).get("score") or {}
            p = na_janela(rel.get("periodId"), rel.get("minute"), rel.get("running")) if liga_de(ev) else None
            if p:
                passo = min(passo, p)
                nosso = (historico.get(ev["id"]) or [(None, {})])[-1][1]
                jogos.append({"id": ev["id"], "liga": liga_de(ev), "casa": ev["homeName"], "fora": ev["awayName"], "min": rel["minute"], "placar": [pl.get("home"), pl.get("away")],
                              "nosso": [nosso.get("cantos_c"), nosso.get("cantos_f")]})
        if not jogos or time.monotonic() < _EST["t"] + passo or not movi.gastar_futebol():      # conta antes de pedir, como no basquete
            return False
        _EST["t"] = time.monotonic()
        _EST["fio"] = threading.Thread(target=_buscar, args=(jogos,), daemon=True)
        _EST["fio"].start()
        return True
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}", flush=True)
        return False


def contagem(cfg, jogo, nova=False):
    """Quantos cantos a MoviOdds conta AGORA neste jogo ("Casa x Fora"), ou None (sem chave, cota, jogo, resposta ou contagem nova). Chamada só quando um canto limite vai alertar.
    Usuário, 02/01/2027: "tem que ajustar isso" (Dundee x Dundee Utd: alertamos Over 9.5 com 9 cantos na nossa fonte e 8 nela; Sofascore e Resultados fecharam em 9).
    Em 436 leituras de 26 jogos ela estava à frente de nós em 81 e atrás em 12: quando conta MENOS, o nosso canto é suspeito."""
    try:
        if not cfg.get("canto_confere_movi", False) or not movi._chave() or time.monotonic() < _EST["ate"]:
            return None
        if nova or time.monotonic() - _ALERTA[0] > SERVE:
            _ALERTA[:] = [time.monotonic(), None]
            if not movi.gastar_futebol():
                return None
            _ALERTA[1] = _abrir(PRAZO_ALERTA)
        m = achar(_ALERTA[1] or {}, *jogo.split(" x ", 1))
        n = numeros(m) if m else None
        if not n or None in n["cantos"] or not n["lido"]:
            return None
        lido = datetime.fromisoformat(n["lido"][:19]).replace(tzinfo=timezone.utc)
        return int(sum(n["cantos"])) if (datetime.now(timezone.utc) - lido).total_seconds() <= VELHA else None
    except Exception as ex:                                            # a conferência nunca derruba o alerta
        if getattr(ex, "code", None) in (401, 402, 403, 429):
            _EST["ate"] = time.monotonic() + 1800
        print(f"{NOME}, conferência do alerta: {type(ex).__name__}", flush=True)
        return None


def confirmar(cfg, jogo, nossos, chave):
    """contagem() com pressa (usuário, 02/01/2027: "essa confirmação tem que ser rápida"): ela responde em 1,3 s, mas a volta seguinte do monitor só vem em uns 53 s.
    Se ela ainda conta menos, pergunta de novo em 4 e em 8 s, uma vez por jogo e tempo; depois disso, uma vez por volta."""
    n = contagem(cfg, jogo)
    if n is not None and n < nossos and chave not in _INSISTIU:
        _INSISTIU.add(chave)
        for _ in range(2):
            time.sleep(4)
            outra = contagem(cfg, jogo, nova=True)
            n = n if outra is None else outra
            if n >= nossos:
                break
    return n


def resumo():
    """Quem está à frente em cada leitura, e quantos jogos ela não tinha."""
    n = {"iguais": 0, "ela à frente": 0, "nós à frente": 0, "desencontrados": 0, "ela sem o jogo": 0, "nós sem cantos": 0}
    faltou = set()
    for arq in sorted((vivo.PASTA / "cantos").glob("*/*-movi.jsonl")):
        for r in map(json.loads, arq.read_text(encoding="utf-8").splitlines()):
            a, b = r["nosso"], (r["movi"] or {}).get("cantos")
            if not b or None in b:
                n["ela sem o jogo"] += 1
                faltou.add(f"{r['casa']} x {r['fora']}")
            elif None in a:
                n["nós sem cantos"] += 1
            else:
                x, y = b[0] - a[0], b[1] - a[1]
                n["iguais" if x == y == 0 else "ela à frente" if min(x, y) >= 0 else "nós à frente" if max(x, y) <= 0 else "desencontrados"] += 1
    return n, sorted(faltou)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    print(*resumo(), sep="\n")
