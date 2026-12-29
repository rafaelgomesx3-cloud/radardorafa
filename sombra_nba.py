"""Modelo novo da NBA (nossa conta com as odds da balldontlie) EM SOMBRA, ao lado do modelo atual (pedido do usuário, 29/12/2026: "só anotando").

Nunca alerta. Mesma regra e mesmas vagas dos alertas de verdade: 1 aposta de pontos e 1 de resultado por jogo. Fica em dados/planilha_nba_sombra.json, com o resultado
conferido como nas outras planilhas. Os alertas sem preço (pontos de um time) ficam marcados à parte e não entram no lucro.
Desligar: "nba_sombra": false. Comparação com o modelo atual, nos mesmos jogos: python sombra_nba.py"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import bot
import coletor

ARQ = Path(__file__).resolve().parent / "dados" / "planilha_nba_sombra.json"
_ERRO = [None]


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _salvar(plan):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")


def _sem_preco(cfg, reg, msg, push=4):
    """No lugar de sem_preco.enviar: anota, não manda."""
    plan = ler()
    if any(p.get("sem_preco") and p["evento_id"] == reg["evento_id"] for p in plan):
        return False
    _salvar(plan + [{**reg, "detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sem_preco": True, "odd": reg["odd_minima"], "ev": 0.0, "stake": 0.0, "resultado": "pendente"}])
    return True


def rodar(cfg):
    """Uma volta. Devolve quantas apostas anotou. Um erro aqui nunca atrapalha o monitor."""
    import aovivo_nba
    novas = coletor._novas()
    if not cfg.get("nba_sombra", False) or not novas or not novas.BASQ_ATUAL[0]:
        return 0
    try:
        c = {**cfg, **novas.regra_nova(cfg), "_so_anota": _sem_preco}
        com_preco = [p for p in ler() if not p.get("sem_preco")]
        vagas = {}
        for p in com_preco:
            i = int(p["evento_id"][1:])
            vagas[i] = vagas.get(i, 0) + 1
        aovivo_nba.SOMBRA_AVISADOS.clear()           # a repetição é barrada pelas vagas, que valem entre turnos
        al = [x[0] for x in aovivo_nba.checar(c, aovivo_nba.SOMBRA_AVISADOS, vagas, sombra_de=novas)]
        boas = bot.escolher_basquete(c, al, com_preco, pode=lambda p, ac: not bot.contra_aberta(p, com_preco + ac))
        if boas:
            _salvar(ler() + boas)
            print(f"modelo novo da NBA (só anota): {len(boas)} aposta(s)", flush=True)
        _ERRO[0] = None
        return len(boas)
    except Exception as ex:
        if _ERRO[0] != type(ex).__name__:            # fonte parada: uma linha no log, não uma por volta
            print(f"modelo novo da NBA (só anota): {type(ex).__name__} {ex}", flush=True)
        _ERRO[0] = type(ex).__name__
        return 0


def _linha(nome, ps):
    fim = [p for p in ps if p["resultado"] in ("ganhou", "perdeu", "anulada")]
    un = [float(p["odd"]) - 1 if p["resultado"] == "ganhou" else -1 if p["resultado"] == "perdeu" else 0 for p in fim]
    v, d = sum(x > 0 for x in un), sum(x < 0 for x in un)
    return f"{nome:24} {len(ps):3} apostas, {len(fim):3} com resultado: {v}V {d}D, {sum(un):+.2f} un" + (f" ({sum(un) / len(un):+.1%})" if un else "")


def resumo(plan=None, atual=None):
    """O modelo atual e o novo desde a primeira anotação do novo."""
    plan = ler() if plan is None else plan
    if not plan:
        return "Modelo novo da NBA: nada anotado ainda"
    if atual is None:
        try:
            atual = json.loads((ARQ.parent / "planilha_aovivo.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            atual = []
    ini = min(p["inicio"] for p in plan)
    atual, novo, sem = [p for p in atual if p.get("sport_key") == "basketball_nba" and p["inicio"] >= ini], [p for p in plan if not p.get("sem_preco")], [p for p in plan if p.get("sem_preco")]
    out = [f"NBA ao vivo desde {ini[:10]}", _linha("modelo atual (alertas)", atual), _linha("modelo novo (só anota)", novo)]
    for m, nome in (("totals", "total"), ("spreads", "handicap"), ("pontos_time", "pontos de um time")):
        out += [_linha(f"  {nome}, atual", [p for p in atual if p["mercado"] == m]), _linha(f"  {nome}, novo", [p for p in novo if p["mercado"] == m])]
    if sem:
        g = [p for p in sem if p["resultado"] in ("ganhou", "perdeu")]
        out.append(f"  sem preço (novo): {sum(p['resultado'] == 'ganhou' for p in g)} de {len(g)}" + (f"; a conta dizia {sum(p['prob'] for p in g) / len(g):.0%}" if g else ""))
    return "\n".join(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumo())
