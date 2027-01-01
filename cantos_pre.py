"""Linhas de escanteio de ANTES do jogo da Liga Saudita (pedido do usuário, 31/12/2026: "monitore se ele paga muito canto asiático - dia 12 você me traz").
Vêm na mesma resposta de odds que o monitor já pede: nenhuma consulta nova. SÓ ANOTA, no repositório privado (LINHAS_PASTA/cantos_pre/AAAA-MM-DD/<rodada>.jsonl);
sem a pasta (bot, PC, testes) nada é gravado. O resultado é conferido depois com a base do radar-stats.
DUAS CONTAS (usuário, 01/01/2027: "pode montar o teste silencioso"): nas ligas do football-data guarda só o total de escanteios, com o nome dos times e o 1x2 e o Over 2.5 da Pinnacle
daquela hora. No PC (estudo-cantos/duas_contas.py) a nossa conta e a conta com as finalizações dos times são feitas com estas odds. Nenhuma dica muda."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor

LIGAS = {"soccer_saudi_arabia_pro_league"}
DUAS = {l[3] for l in coletor.LIGAS if l[4]}      # têm finalizações e escanteios no football-data
_ULT = {}


def so_total(x):
    """O que as duas contas precisam: total de escanteios de cada casa e, da Pinnacle, o 1x2 e os gols 2,5."""
    import ponte
    out = {c: {"Corners Over Under": m["Corners Over Under"]} for c, m in linhas(x).items() if m.get("Corners Over Under")}
    p = next((b for b in x.get("bookmakers") or [] if b.get("name") == ponte.PINNACLE), {})
    jogo = {b["name"]: [[v.get("value"), v.get("odd")] for v in b.get("values") or [] if b["name"] == "Match Winner" or str(v.get("value")).endswith(" 2.5")]
            for b in p.get("bets") or [] if b.get("name") in ("Match Winner", "Goals Over/Under")}
    return {**out, "jogo": jogo} if out and jogo.get("Match Winner") and jogo.get("Goals Over/Under") else {}


def linhas(x):
    """{casa: {mercado: [[opção, linha, odd], ...]}} só dos mercados de escanteio de um item de /odds."""
    import ponte
    out = {}
    for b in x.get("bookmakers") or []:
        if b.get("name") == ponte.PINNACLE or b.get("name") in ponte.CASAS_APOSTA:
            m = {i["name"]: [[v.get("value"), v.get("handicap"), v.get("odd")] for v in i.get("values") or []] for i in b.get("bets") or [] if "corner" in str(i.get("name")).lower()}
            if m:
                out[b["name"]] = m
    return out


def anotar(sk, itens, agora=None, times=None):
    """Uma linha por jogo sempre que alguma odd de escanteio muda. Erro aqui nunca derruba o monitor."""
    pasta = os.environ.get("LINHAS_PASTA")
    if not pasta or sk not in LIGAS | DUAS:
        return 0
    n, agora = 0, agora or datetime.now(timezone.utc)
    try:
        for x in itens or []:
            l, i = linhas(x) if sk in LIGAS else so_total(x), x["fixture"]["id"]
            if not l or _ULT.get(i) == l:
                continue
            arq = Path(pasta) / "cantos_pre" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
            arq.parent.mkdir(parents=True, exist_ok=True)
            with arq.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"t": f"{agora:%Y-%m-%dT%H:%M:%SZ}", "liga": sk, "id": i, "inicio": x["fixture"].get("date"), "em": x.get("update"), **({"times": times[i]} if i in (times or {}) else {}), "casas": l}, ensure_ascii=False, separators=(",", ":")) + "\n")
            _ULT[i] = l
            n += 1
    except Exception as e:  # sem detalhes: o log é público
        print(f"cantos de antes do jogo: {type(e).__name__}", flush=True)
    return n
