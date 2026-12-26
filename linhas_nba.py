"""Linhas do basquete ao vivo, guardadas para testar regras futuras com preços de verdade: total, handicap e vencedor da Pinnacle e da
Unibet no mesmo momento, com placar e relógio. Só guarda o que o monitor JÁ leu: nenhuma consulta nova, nenhum alerta muda.

Vai para o repositório PRIVADO radar-stats (odds/basquete/AAAA-MM-DD/<rodada>.jsonl, dia de Brasília), nunca para este, que é público, nem
para o log. O aovivo.yml define LINHAS_PASTA e envia no fim do turno; sem ela (no PC, nos testes) nada é gravado.
Desligar: "linhas_nba": false no config.json

Cada linha: t (UTC), id, liga, jogo, inicio, min (minutos jogados), parado, placar, fonte (copia = Pinnacle grátis, perto = chave paga),
idade (segundos do preço da Pinnacle), pin e uni = {"total": [linha, over, under], "hcp": [linha do mandante, casa, fora], "venc": [casa, fora]}.
uni_igual = preço da Unibet nas mesmas linhas da Pinnacle. uni null = Unibet não consultada naquele momento."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

ULTIMA = {}  # (evento, fonte) -> (minuto de jogo, linhas da Pinnacle, tinha Unibet?) da última gravação


def _par(d, a, b):
    d = d or {}
    return [round(d[a], 3), round(d[b], 3)] if d.get(a) and d.get(b) else None


def _principal(linhas, a, b):
    """A linha mais equilibrada: [linha, odd a, odd b]."""
    ok = [[l, *p] for l, p in ((l, _par(o, a, b)) for l, o in (linhas or {}).items()) if p]
    return min(ok, key=lambda x: abs(x[1] - x[2]), default=None)


def _na_linha(linhas, principal, a, b):
    p = principal and _par((linhas or {}).get(principal[0]), a, b)
    return [principal[0], *p] if p else None


def montar(P, of, casa, fora):
    """(pin, uni, uni_igual)"""
    pin = {"total": _principal(P.get("totals"), "over", "under"), "hcp": _principal(P.get("spreads"), "home", "away"), "venc": _par(P.get("h2h"), "home", "away")}
    if of is None:
        return pin, None, None
    uni = {"total": _principal(of.get("totals"), "Over", "Under"), "hcp": _principal(of.get("spreads"), "home", "away"), "venc": _par(of.get("h2h"), casa, fora)}
    igual = {"total": _na_linha(of.get("totals"), pin["total"], "Over", "Under"), "hcp": _na_linha(of.get("spreads"), pin["hcp"], "home", "away")}
    return pin, uni, igual


def anotar(cfg, e, liga, dec, parado, placar, P, of, idade, fonte, agora=None):
    """Uma linha por jogo e minuto de jogo, ou antes disso se a Pinnacle trouxe preço novo. Um erro aqui nunca derruba o monitor."""
    pasta = os.environ.get("LINHAS_PASTA")
    if not pasta or not cfg.get("linhas_nba", True):
        return
    try:
        pin, uni, igual = montar(P, of, e["homeName"], e["awayName"])
        if not any(pin.values()):
            return
        k, m = (e["id"], fonte), ULTIMA.get((e["id"], fonte))
        if m and m[1] == pin and (not uni or (m[0] == int(dec) and m[2])):  # nada de novo: mesma Pinnacle e sem Unibet, ou já gravado neste minuto
            return
        agora = agora or datetime.now(timezone.utc)
        reg = {"t": agora.strftime("%Y-%m-%dT%H:%M:%SZ"), "id": e["id"], "liga": liga, "jogo": f"{e['homeName']} x {e['awayName']}", "inicio": e.get("start"),
               "min": round(dec, 2), "parado": bool(parado), "placar": list(placar), "fonte": fonte, "idade": None if idade is None else round(idade),
               "pin": pin, "uni": uni, "uni_igual": igual}
        arq = Path(pasta) / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
        arq.parent.mkdir(parents=True, exist_ok=True)
        with arq.open("a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n")
        ULTIMA[k] = (int(dec), pin, bool(uni))
    except Exception as ex:
        print(f"linhas do basquete: {type(ex).__name__}", flush=True)  # sem detalhes: o log é público
