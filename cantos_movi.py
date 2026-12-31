"""ESTATÍSTICAS DE CANTOS ao vivo pela MoviOdds (plano Lite), usuário, 31/12/2026: "pode programar no pc com o teto de 500 pro futebol", "sem prejudicar o basket?".
SÓ ANOTA: nenhum alerta muda. Serve para comparar com a nossa fonte: quem vê o canto antes e se os números batem. A odd de cantos NÃO vem neste plano.

Uma consulta traz TODOS os jogos ao vivo: cantos de cada time com o minuto, ataques, ataques perigosos, chutes e posse. Sai a cada PASSO segundos e só com jogo das ligas do
monitor nas janelas de canto (30' ao fim do 1º tempo; 65' ao fim do jogo). Conta de um sábado cheio: ~335 consultas a cada 90 s.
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
PASSO = 90                                          # segundos entre consultas
JANELA = {"FIRST_HALF": 30, "SECOND_HALF": 65}      # minuto em que começa a valer, até o fim do tempo
CAMPOS = {"cantos": "corners", "ataques": "attacks", "perigosos": "dangerous_attacks", "chutes": "shots", "gol": "shots_on_target", "posse": "possession"}
MARCAS = ("(W)", "Women", "U19", "U20", "U21", "U23", "II", "Reserves")      # feminino, base e time B só casam com o mesmo
_EST = {"t": -1e9, "ate": 0.0, "fio": None}


def na_janela(per, minuto, corre):
    ini = JANELA.get(str(per or "").upper())
    return ini is not None and corre is not False and minuto is not None and minuto >= ini


def _abrir():
    req = urllib.request.Request(URL, headers={"X-API-Key": movi._chave(), "User-Agent": "python", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=PRAZO) as r:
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
        if not cfg.get("cantos_movi", False) or not movi._chave() or time.monotonic() < max(_EST["ate"], _EST["t"] + PASSO) or _EST["fio"] and _EST["fio"].is_alive():
            return False
        jogos = []
        for e in eventos:
            ev, rel, pl = e.get("event") or {}, (e.get("liveData") or {}).get("matchClock") or {}, (e.get("liveData") or {}).get("score") or {}
            if liga_de(ev) and na_janela(rel.get("periodId"), rel.get("minute"), rel.get("running")):
                nosso = (historico.get(ev["id"]) or [(None, {})])[-1][1]
                jogos.append({"id": ev["id"], "liga": liga_de(ev), "casa": ev["homeName"], "fora": ev["awayName"], "min": rel["minute"], "placar": [pl.get("home"), pl.get("away")],
                              "nosso": [nosso.get("cantos_c"), nosso.get("cantos_f")]})
        if not jogos or not movi.gastar_futebol():      # conta antes de pedir, como no basquete
            return False
        _EST["t"] = time.monotonic()
        _EST["fio"] = threading.Thread(target=_buscar, args=(jogos,), daemon=True)
        _EST["fio"].start()
        return True
    except Exception as ex:
        print(f"{NOME}: {type(ex).__name__}", flush=True)
        return False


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
