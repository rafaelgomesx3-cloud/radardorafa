"""Linhas de escanteio de ANTES do jogo da Liga Saudita (pedido do usuário, 31/12/2026: "monitore se ele paga muito canto asiático - dia 12 você me traz").
Vêm na mesma resposta de odds que o monitor já pede: nenhuma consulta nova. SÓ ANOTA, no repositório privado (LINHAS_PASTA/cantos_pre/AAAA-MM-DD/<rodada>.jsonl);
sem a pasta (bot, PC, testes) nada é gravado. O resultado é conferido depois com a base do radar-stats."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

LIGAS = {"soccer_saudi_arabia_pro_league"}
_ULT = {}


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


def anotar(sk, itens, agora=None):
    """Uma linha por jogo sempre que alguma odd de escanteio muda. Erro aqui nunca derruba o monitor."""
    pasta = os.environ.get("LINHAS_PASTA")
    if not pasta or sk not in LIGAS:
        return 0
    n, agora = 0, agora or datetime.now(timezone.utc)
    try:
        for x in itens or []:
            l, i = linhas(x), x["fixture"]["id"]
            if not l or _ULT.get(i) == l:
                continue
            arq = Path(pasta) / "cantos_pre" / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
            arq.parent.mkdir(parents=True, exist_ok=True)
            with arq.open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"t": f"{agora:%Y-%m-%dT%H:%M:%SZ}", "liga": sk, "id": i, "inicio": x["fixture"].get("date"), "em": x.get("update"), "casas": l}, ensure_ascii=False, separators=(",", ":")) + "\n")
            _ULT[i] = l
            n += 1
    except Exception as e:  # sem detalhes: o log é público
        print(f"cantos de antes do jogo: {type(e).__name__}", flush=True)
    return n
