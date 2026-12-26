"""Projeção do basquete ao vivo: a regra ANTIGA (metade ritmo do jogo + metade perfil da temporada no tempo que falta) e a NOVA
(pontos já feitos + expectativa pré-jogo no tempo que falta + ajuste de fim de jogo parelho).

Desde 26/12/2026 a NOVA vale nas apostas de PONTOS (Over/Under do jogo e do time), a pedido do usuário; voltar: "projecao_nova_pontos": false.
VENCEDOR e HANDICAP da NBA (também a pedido, 26/12/2026): placar de agora com desconto + handicap PRÉ-JOGO no tempo que falta (resultado);
voltar: "projecao_nova_resultado": false. Na EuroLeague vale a mesma conta, com a linha de linha_pre.py (voltar só nela:
"projecao_nova_resultado_el": false). Sem a linha pré-jogo, seguem na antiga. As duas ficam gravadas em cada aposta (folga_atual = ANTIGA, folga_nova, aceita_antiga, aceita_nova),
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


# peso da vantagem de agora e do handicap pré-jogo, por minuto: ajustados na 1ª metade da NBA 2025/26 e conferidos na 2ª (backtest/handicap_nba.py)
MINUTOS = (6, 12, 18, 24, 30, 36, 40, 42, 45, 48)
PESO_PLACAR = (0.63, 0.72, 0.75, 0.82, 0.82, 0.85, 0.89, 0.91, 0.94, 1.0)
PESO_LINHA = (0.93, 0.91, 1.0, 1.01, 1.13, 1.19, 1.09, 1.05, 1.2, 1.2)


def _peso(tabela, t):
    if t <= MINUTOS[0]:
        return tabela[0]
    for a, b, x, y in zip(MINUTOS, MINUTOS[1:], tabela, tabela[1:]):
        if t <= b:
            return x + (y - x) * (t - a) / (b - a)
    return tabela[-1]


def diferenca(dif, linha_pre, restante, tot=48):
    """Vantagem final do mandante. Na EuroLeague (40 min) os pesos são os da mesma fração do jogo: nos 656 jogos de 2024/25 e 2025/26
    erraram o mesmo que pesos próprios (backtest/handicap_el.py). dif = vantagem de agora; linha_pre = vantagem esperada antes do jogo (favorito em casa por 6,5 = +6,5)."""
    t = 48 * (1 - restante / tot)
    return _peso(PESO_PLACAR, t) * dif + _peso(PESO_LINHA, t) * linha_pre * restante / tot


def resultado(cfg, pc, pf, restante, tot, linha_pre, pontos):
    """(casa, fora) para vencedor e handicap: a diferença vem de diferenca(); a soma, da projeção de pontos. None = segue a antiga."""
    if linha_pre is None or not cfg.get("projecao_nova_resultado", True) or tot != 48 and not cfg.get("projecao_nova_resultado_el", True):
        return None
    d, soma = diferenca(pc - pf, linha_pre, restante, tot), sum(pontos)
    return (soma + d) / 2, (soma - d) / 2


def linha_pre(resumo_espn, casa, casar):
    """Vantagem que o handicap de fechamento dava ao mandante, no resumo da ESPN que o monitor já lê. None na dúvida (time trocado, sem linha)."""
    try:
        comp = resumo_espn["header"]["competitions"][0]["competitors"]
        nomes = {c["homeAway"]: c["team"]["displayName"] for c in comp}
        if casar(casa, [nomes["home"], nomes["away"]], 0.6) != nomes["home"]:
            return None
        for p in resumo_espn.get("pickcenter") or []:
            try:
                v = -float(p["pointSpread"]["home"]["close"]["line"])
            except (KeyError, TypeError, ValueError):
                continue
            if abs(v) <= 25:
                return v
    except (KeyError, IndexError, TypeError):
        pass
    return None


def escolher(cfg, merc, antiga, nv, base, res=None, fonte="handicap pré-jogo"):
    """(casa, fora, texto da base) da regra que vale para a aposta. res = resultado(), só para vencedor e handicap."""
    if merc not in PONTOS and res:
        return *res, f"placar + {fonte}"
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


def anotar(cfg, linha, lado, atual, nv, passa_ev, evp, res=None, pre=None, fonte=None):
    """Campos novos na aposta (alertada, quase ou barrada). passa_ev = EV suficiente com a bola rolando.
    Um erro aqui nunca pode derrubar o alerta."""
    res = res if linha["mercado"] not in PONTOS else None
    nv = res or nv
    if not cfg.get("projecao_sombra", True) or not nv:
        return
    try:
        f = [round(folga(linha["mercado"], linha["selecao"], lado, *p), 1) for p in (atual, nv)]
        linha.update(proj_atual=[round(x, 1) for x in atual], proj_nova=[round(x, 1) for x in nv], folga_atual=f[0], folga_nova=f[1], passa_ev=bool(passa_ev),
                     aceita_antiga=_aceita(cfg, linha, f[0], evp, passa_ev), aceita_nova=_aceita(cfg, linha, f[1], evp, passa_ev),
                     regra_proj="nova" if res or linha["mercado"] in PONTOS and cfg.get("projecao_nova_pontos", True) else "antiga")
        if res:
            linha.update(linha_pre=pre, **({"linha_pre_fonte": fonte} if fonte else {}))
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
    out = [("", False), ("PROJEÇÃO DO BASQUETE AO VIVO, ANTIGA x NOVA (a nova vale desde 26/12/2026 nos pontos, em vencedor e em handicap):", True)]
    if not al and not ba:
        return out + [("  nenhuma aposta anotada ainda", False)]
    com_linha = lambda p: p.get("linha_pre") is not None
    for grupo, vale in (("Pontos", lambda p: p["mercado"] in PONTOS), ("Vencedor e handicap", lambda p: p["mercado"] not in PONTOS and com_linha(p)),
                        ("Vencedor e handicap sem a linha pré-jogo (vale a antiga)", lambda p: p["mercado"] not in PONTOS and not com_linha(p))):
        ps = [p for p in al + ba if vale(p)]
        for nome, a, n in (("as duas aceitam", True, True), ("só a nova aceita", False, True), ("só a antiga aceita", True, False), ("as duas barram", False, False)):
            g = [p for p in ps if p["aceita_antiga"] == a and p["aceita_nova"] == n]
            if g:
                out.append((f"  {grupo}, {nome}: {_placar(g)}", False))
    return out


if __name__ == "__main__":
    ler = lambda n: json.loads((DADOS / n).read_text(encoding="utf-8")) if (DADOS / n).exists() else []
    print("\n".join(t for t, _ in resumo(ler("planilha_aovivo.json"), ler("planilha_quase.json"))))
