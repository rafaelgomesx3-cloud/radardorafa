"""Projeção do basquete ao vivo: a regra ANTIGA (metade ritmo do jogo + metade perfil da temporada no tempo que falta) e a NOVA
(pontos já feitos + expectativa pré-jogo no tempo que falta + ajuste de fim de jogo parelho).

Desde 26/12/2026 a NOVA vale nas apostas de PONTOS (Over/Under do jogo e do time), a pedido do usuário; voltar: "projecao_nova_pontos": false.
Vencedor e handicap seguem na antiga. As duas ficam gravadas em cada aposta (folga_atual = ANTIGA, folga_nova, aceita_antiga, aceita_nova),
e as que só a antiga pegaria vão para a planilha_quase, com resultado: é a sombra dela (desligar: "projecao_sombra": false).

Resumo com os resultados: python projecao.py
Origem: na NBA 2025/26 completa (1.258 jogos) a nova errou menos até os 36 min; o lucro com odds reais ainda não está provado. Conferir em 04/01/2027."""
import json
import re
from pathlib import Path

import odd_alta

DADOS = Path(__file__).resolve().parent / "dados"
PONTOS = ("totals", "pontos_time")
FILTRO_ANTIGA = "projeção antiga aceitaria (linha desajustada)"
FILTROS_PROJ = ("projeção de ritmo contra", "projeção contra", FILTRO_ANTIGA)


def fim_parelho(cfg, pc, pf, restante, tot):
    """Pontos a somar no último quarto com placar próximo (faltas, lances livres, prorrogação): sobe aos poucos, de 0 no começo do quarto a
    2,5 faltando 2 min. Inteiro com até 8 pontos de diferença, some aos 12. Calibrado numa parte dos jogos e testado na outra: NBA 2025/26
    (1.258 jogos) e EuroLeague 2024/25 e 2025/26 (656), onde o mesmo ajuste serviu. O ganho é claro nos minutos finais."""
    quarto = tot / 4
    jogados, dif = quarto - restante, abs(pc - pf)
    if jogados <= 0 or dif >= 12 or not cfg.get("projecao_fim_parelho", True):
        return 0.0
    return min(2.5, 2.5 * jogados / (quarto - 2)) * min(1.0, (12 - dif) / 4)


def nova(cfg, pc, pf, restante, tot, rh=None, ra=None, esperado=None):
    """(casa, fora) no fim do jogo pela regra nova. rh/ra = perfil dos dois times no tempo que falta; sem perfil, a linha pré-jogo dividida ao meio."""
    if rh is None or ra is None:
        if not esperado:
            return None
        rh = ra = esperado * restante / tot / 2
    mais = fim_parelho(cfg, pc, pf, restante, tot) / 2
    return pc + rh + mais, pf + ra + mais


def escolher(cfg, merc, antiga, nv, base):
    """(casa, fora, texto da base) da regra que vale para a aposta."""
    if merc in PONTOS and nv and cfg.get("projecao_nova_pontos", True):
        return *nv, base.replace("ritmo do jogo", "pontos feitos")
    return *antiga, base


def folga(merc, rot, lado, casa, fora):
    """Pontos a favor da aposta (negativo = projeção contra), na mesma conta do monitor."""
    if merc in PONTOS:
        lado, time = lado if merc == "pontos_time" else (lado, None)
        p = casa + fora if time is None else casa if time == "home" else fora
        linha = float(rot.split()[-1])
        return p - linha if lado == "Over" else linha - p
    margem = casa - fora if lado == "home" else fora - casa
    return margem + (float(rot.split()[-1]) if merc == "spreads" else 0.0)


def desajustada(cfg, merc, f, evp):
    """LINHA DESAJUSTADA nos pontos: EV de 8 a 25%, ou linha longe da projeção (8 pts no jogo, 5 no time) com EV de 1% ou mais."""
    limiar = cfg.get("nba_desajuste_pontos", 8) if merc == "totals" else cfg.get("nba_desajuste_pontos_time", 5)
    return f >= 0 and (cfg.get("desajuste_ev_minimo", 0.08) <= evp <= cfg.get("desajuste_ev_maximo", 0.25)
                       or f >= limiar and cfg.get("nba_desajuste_ev_min", 0.01) <= evp <= cfg.get("ev_maximo", 0.15))


def so_antiga(cfg, merc, rot, lado, antiga, evp):
    """Fora da faixa normal de EV, a regra antiga pegaria esta aposta de pontos como linha desajustada?"""
    return (merc in PONTOS and cfg.get("projecao_sombra", True) and cfg.get("projecao_nova_pontos", True)
            and desajustada(cfg, merc, folga(merc, rot, lado, *antiga), evp))


def _aceita(cfg, linha, f, evp, passa_ev):
    """A aposta sairia com esta folga? Mesmas travas do monitor: projeção, EV, bola rolando e odd alta."""
    pontos = linha["mercado"] in PONTOS
    faixa = cfg.get("aovivo_ev_minimo", 0.03) <= evp <= cfg.get("ev_maximo", 0.15)
    return bool(f >= 0 and passa_ev and (faixa or pontos and desajustada(cfg, linha["mercado"], f, evp))
                and not odd_alta.barrada(cfg, dict(linha, **{"folga" if pontos else "folga_placar": f})))


def anotar(cfg, linha, lado, atual, nv, passa_ev, evp):
    """Campos novos na aposta (alertada, quase ou barrada). passa_ev = EV suficiente com a bola rolando.
    Um erro aqui nunca pode derrubar o alerta."""
    if not cfg.get("projecao_sombra", True) or not nv:
        return
    try:
        f = [round(folga(linha["mercado"], linha["selecao"], lado, *p), 1) for p in (atual, nv)]
        linha.update(proj_atual=[round(x, 1) for x in atual], proj_nova=[round(x, 1) for x in nv], folga_atual=f[0], folga_nova=f[1], passa_ev=bool(passa_ev),
                     aceita_antiga=_aceita(cfg, linha, f[0], evp, passa_ev), aceita_nova=_aceita(cfg, linha, f[1], evp, passa_ev),
                     regra_proj="nova" if linha["mercado"] in PONTOS and cfg.get("projecao_nova_pontos", True) else "antiga")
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
    """Linhas do relatório: o que cada regra aceita, com o resultado. A trava da projeção é igual nas duas; muda só a conta."""
    tem = lambda p: p.get("aceita_nova") is not None
    outra = lambda p: p["aceita_antiga"] if p.get("regra_proj") == "nova" else p["aceita_nova"]  # a regra que NÃO estava valendo
    al = [p for p in aovivo if tem(p)]
    # das não apostadas: as que só a outra regra aceitaria e as que a trava da projeção barrou nas duas
    ba = [p for p in quase if tem(p) and p["aceita_antiga"] != p["aceita_nova"] and outra(p) and str(p.get("filtro", "")).startswith((*FILTROS_PROJ, odd_alta.FILTRO))
          or tem(p) and max(p["folga_atual"], p["folga_nova"]) < 0]
    out = [("", False), ("PROJEÇÃO DO BASQUETE AO VIVO, ANTIGA x NOVA (a nova vale nos pontos desde 26/12/2026):", True)]
    if not al and not ba:
        return out + [("  nenhuma aposta anotada ainda", False)]
    for grupo, ms in (("Pontos", PONTOS), ("Vencedor e handicap", ("h2h", "spreads"))):
        ps = [p for p in al + ba if p["mercado"] in ms]
        for nome, a, n in (("as duas aceitam", True, True), ("só a nova aceita", False, True), ("só a antiga aceita", True, False), ("as duas barram", False, False)):
            g = [p for p in ps if p["aceita_antiga"] == a and p["aceita_nova"] == n]
            if g:
                out.append((f"  {grupo}, {nome}: {_placar(g)}", False))
    return out


if __name__ == "__main__":
    ler = lambda n: json.loads((DADOS / n).read_text(encoding="utf-8")) if (DADOS / n).exists() else []
    print("\n".join(t for t, _ in resumo(ler("planilha_aovivo.json"), ler("planilha_quase.json"))))
