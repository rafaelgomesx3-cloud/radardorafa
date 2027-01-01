"""Alertas SEM PREÇO (modelo de 30/12/2026, aprovado pelo usuário em 28/12): o jogo passa nos critérios, mas nenhuma fonte traz a odd daquele mercado.
O alerta diz "entre só com odd X ou maior" e a pessoa confere na casa. Ficam em planilha própria: sem a odd de verdade, não entram no lucro nem no acerto
dos outros alertas. O resultado mostra se a CHANCE estava certa. Resumo: python sem_preco.py"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bot

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_sem_preco.json"
CASA = "Sem preço (confira na sua casa)"


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(plan):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


def ja(evento_id, mercado):
    return any(p["evento_id"] == evento_id and p["mercado"] == mercado for p in ler())


def enviar(cfg, reg, msg, push=4, manda=True):
    """reg: linha da planilha com prob e odd_minima (ou uma lista delas, na mesma mensagem). Um por jogo e mercado. A anotação vem antes do envio: falha no envio não vira alerta repetido.
    manda=False: só anota, para medir."""
    regs = reg if isinstance(reg, list) else [reg]
    if any(ja(r["evento_id"], r["mercado"]) for r in regs):
        return False
    _salvar(ler() + [{**r, "detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"), "casa": CASA, "sem_preco": True, "resultado": "pendente", **({} if manda else {"so_anotado": True})} for r in regs])
    if manda:
        try:
            bot.enviar(cfg, msg, push=push)
        except Exception:                 # ninguém recebeu: fica só para medir, sem green/red no grupo
            chaves = {(r["evento_id"], r["mercado"]) for r in regs}
            _salvar([{**p, "so_anotado": True} if (p["evento_id"], p["mercado"]) in chaves else p for p in ler()])
            raise
    return True


def liquidar(agora=None, conferir=None):
    """conferir(p) -> ("placar", "ganhou"/"perdeu"/"anulada") ou None; padrão: o mesmo dos outros alertas."""
    if conferir is None:
        import analista
        conferir = analista.resultado_espn
    plan, agora, n = ler(), agora or datetime.now(timezone.utc), 0
    for p in plan:
        ini = datetime.fromisoformat(p["inicio"].replace("Z", "+00:00"))
        if p["resultado"] != "pendente" or agora < ini + timedelta(hours=2):
            continue
        try:
            r = conferir(p)
        except Exception:
            r = None
        if r:
            p["placar"], p["resultado"] = r
        elif agora > ini + timedelta(days=2):
            p["resultado"] = "sem placar"
        n += p["resultado"] != "pendente"
    if n:
        _salvar(plan)
    return n


def resumo():
    por = {}
    for p in ler():
        if p["resultado"] in ("ganhou", "perdeu"):
            por.setdefault(p["mercado"], []).append(p)
    out = [f"ALERTAS SEM PREÇO: {len(ler())} no total"]
    for m, ps in sorted(por.items()):
        g = sum(p["resultado"] == "ganhou" for p in ps)
        out.append(f"   {m}: {g} de {len(ps)} ({g / len(ps):.0%}); a conta dizia {sum(p['prob'] for p in ps) / len(ps):.0%}")
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
