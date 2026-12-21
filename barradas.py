"""Apostas ao vivo barradas pela trava de idade do preço da Pinnacle: anotadas em silêncio (sem Telegram, sem push, fora do
lucro e do site), com resultado, para medir no fim do teste se a trava protege ou faz perder oportunidade."""
import json
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_barradas.json"
ARQ_AV = ARQ.with_name("barradas_avisados.json")


def ler(arq):
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


AVISADOS = ler(ARQ_AV)  # listas próprias: a aposta barrada não pode impedir o alerta de verdade minutos depois
POR_JOGO = {}
FILA = []
CANDS = []  # (aposta, mensagem) desta volta, para a confirmação pela The Odds API (confirmar.py)


def gravar():
    """Junta as barradas desta volta ao arquivo."""
    if not FILA:
        return 0
    n, plan = len(FILA), ler(ARQ) + FILA
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    ARQ_AV.write_text(json.dumps(AVISADOS[-2000:]), encoding="utf-8")
    FILA.clear()
    return n


def resumo():
    """Linhas do relatório local: resultado das barradas, por esporte, contando uma linha por aposta."""
    import bot
    plan = bot.marcar_extras(bot.sem_duplicatas(ler(ARQ), lambda p: (p.get("evento_id"), p["mercado"], p["selecao"], p.get("detectada"))))
    out = [("", False), ("BARRADAS PELA TRAVA DO PREÇO VELHO (não apostadas):", True)]
    if not plan:
        return out + [("  nenhuma ainda", False)]
    for esp in sorted({p["esporte"] for p in plan}):
        ps = [p for p in plan if p["esporte"] == esp and not p["extra"]]
        fim = [p for p in ps if p["resultado"] not in ("pendente", "sem placar")]
        v, d = sum(p["lucro_unidade"] > 0 for p in fim), sum(p["lucro_unidade"] < 0 for p in fim)
        out.append((f"  {esp}: {v}V {d}D, {sum(p['lucro_unidade'] for p in fim):+.2f} un se tivessem sido apostadas; {len(ps) - len(fim)} sem resultado", False))
    return out
