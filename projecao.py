"""Projeção do basquete ao vivo: a regra ATUAL (metade ritmo do jogo + metade perfil da temporada no tempo que falta) ao lado da NOVA
(pontos já feitos + expectativa pré-jogo no tempo que falta). Modo sombra: só grava as duas em cada aposta; nenhum alerta muda.

Resumo com os resultados: python projecao.py | Desligar: "projecao_sombra": false no config.json
Origem: na NBA 2025/26 completa (1.258 jogos) a nova errou menos até os 36 min; o lucro com odds reais ainda não está provado. Decidir em 04/01/2027."""
import json
import re
from pathlib import Path

DADOS = Path(__file__).resolve().parent / "dados"
FILTROS_PROJ = ("projeção de ritmo contra", "projeção contra")


def nova(pc, pf, restante, tot, rh=None, ra=None, esperado=None):
    """(casa, fora) no fim do jogo pela regra nova. rh/ra = perfil dos dois times no tempo que falta; sem perfil, a linha pré-jogo dividida ao meio."""
    if rh is None or ra is None:
        if not esperado:
            return None
        rh = ra = esperado * restante / tot / 2
    return pc + rh, pf + ra


def folga(merc, rot, lado, casa, fora):
    """Pontos a favor da aposta (negativo = projeção contra), na mesma conta do monitor."""
    if merc in ("totals", "pontos_time"):
        lado, time = lado if merc == "pontos_time" else (lado, None)
        p = casa + fora if time is None else casa if time == "home" else fora
        linha = float(rot.split()[-1])
        return p - linha if lado == "Over" else linha - p
    margem = casa - fora if lado == "home" else fora - casa
    return margem + (float(rot.split()[-1]) if merc == "spreads" else 0.0)


def anotar(cfg, linha, lado, atual, nv, passa_ev):
    """Campos novos na aposta (alertada, quase ou barrada). passa_ev = EV suficiente com a bola rolando, porque a trava da projeção vem antes dessa.
    Um erro aqui nunca pode derrubar o alerta."""
    if not cfg.get("projecao_sombra", True) or not nv:
        return
    try:
        f = [round(folga(linha["mercado"], linha["selecao"], lado, *p), 1) for p in (atual, nv)]
        linha.update(proj_atual=[round(x, 1) for x in atual], proj_nova=[round(x, 1) for x in nv], folga_atual=f[0], folga_nova=f[1], passa_ev=bool(passa_ev))
    except Exception as e:
        print(f"projeção em sombra: {e}", flush=True)


def _placar(ps):
    """Uma aposta por jogo, mercado e lado (a primeira vista): linhas vizinhas do mesmo jogo não contam como apostas separadas."""
    vistas = {}
    for p in sorted(ps, key=lambda p: (p["detectada"], -p["ev"])):
        lado = re.sub(r"\s*[-+]?\d+(\.\d+)?$", "", p["selecao"])
        vistas.setdefault((p["evento_id"], p["mercado"], lado), p)
    fim = [p for p in vistas.values() if p["resultado"] in ("ganhou", "perdeu")]
    v = sum(p["resultado"] == "ganhou" for p in fim)
    un = sum(p["odd"] - 1 if p["resultado"] == "ganhou" else -1 for p in fim)
    return f"{v}V {len(fim) - v}D, {un:+.2f} un (1 un por aposta), {len({p['evento_id'] for p in fim})} jogo(s), {len(vistas) - len(fim)} sem green/red"


def resumo(aovivo, quase):
    """Linhas do relatório: o que cada regra mudaria."""
    al = [p for p in aovivo if p.get("folga_nova") is not None]
    ba = [p for p in quase if p.get("folga_nova") is not None and str(p.get("filtro", "")).startswith(FILTROS_PROJ)]
    out = [("", False), ("PROJEÇÃO DO BASQUETE AO VIVO, ATUAL x NOVA (sombra, nenhum alerta muda):", True)]
    if not al and not ba:
        return out + [("  nenhuma aposta anotada ainda", False)]
    for nome, ps in (("alertadas que a nova manteria", [p for p in al if p["folga_nova"] >= 0]),
                     ("alertadas que a nova barraria", [p for p in al if p["folga_nova"] < 0]),
                     ("barradas pela atual que a nova liberaria", [p for p in ba if p["folga_nova"] >= 0 and p.get("passa_ev")]),
                     ("barradas pelas duas", [p for p in ba if p["folga_nova"] < 0])):
        out.append((f"  {nome}: {_placar(ps)}", False))
    return out


if __name__ == "__main__":
    ler = lambda n: json.loads((DADOS / n).read_text(encoding="utf-8")) if (DADOS / n).exists() else []
    print("\n".join(t for t, _ in resumo(ler("planilha_aovivo.json"), ler("planilha_quase.json"))))
