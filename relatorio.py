"""Relatório diário do teste (Telegram): resultado das apostas desde o início do teste, por mercado e por filtro."""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import bot
import clv as clv_calc
import nomes

NOME_COTA = {"btts": "Ambas Marcam", "basquete": "Basquete", "futebol": "Futebol", "escanteios": "Escanteios"}
GRUPO = {"escanteios_1t": "Escanteios 1º tempo", "gols_time": "Gols do time", "h2h_1t": "1x2 do 1º tempo", "gols_1t": "Gols 1º tempo", "spreads_1t": "Handicap 1º tempo", "h2h": "1x2", "totals": "Gols", "spreads": "Handicap", "escanteios": "Escanteios", "escanteios_time": "Escanteios",
         "chutes_gol": "Chutes ao gol", "chutes_gol_time": "Chutes ao gol", "finalizacoes": "Finalizações",
         "finalizacoes_time": "Finalizações"}


def resumo(linhas, un):
    fech = [p for p in linhas if p["resultado"] in ("ganhou", "perdeu", "anulada", "meia vitória", "meia derrota")]
    if not fech:
        return "sem apostas conferidas"
    g = sum(p["resultado"] in ("ganhou", "meia vitória") for p in fech)
    pe = sum(p["resultado"] in ("perdeu", "meia derrota") for p in fech)
    st, lu = sum(p["stake"] for p in fech), sum(p["lucro"] for p in fech)
    roi = lu / st * 100 if st else 0
    return f"{g}V {pe}D | {lu / un:+.2f} un (R$ {lu:+.2f}) | ROI {roi:+.1f}%"


def clv(linhas):
    """CLV médio (odd anotada x odd justa da Pinnacle no fechamento): positivo de forma consistente = valor de verdade."""
    com = [p for p in linhas if p.get("clv") is not None]
    c = [p["clv"] for p in com]
    if not c:
        return "sem fechamento capturado"
    pos = sum(x > 0 for x in c)
    est = sum(bool(p.get("clv_estimado")) for p in com)
    return (f"CLV médio {sum(c) / len(c) * 100:+.1f}% em {len(c)} aposta(s) de {len({bot.chave_jogo(p) for p in com})} jogo(s)"
            + (f", {est} estimada(s)" if est else "") + f" | {pos / len(c) * 100:.0f}% bateram o fechamento")


def clv_por_jogo(linhas):
    """Média e margem de 95% contando cada jogo uma vez (apostas do mesmo jogo andam juntas)."""
    md, m, n = clv_calc.por_jogo([(bot.chave_jogo(p), p["clv"] * 100) for p in linhas if p.get("clv") is not None])
    if not n:
        return "sem fechamento capturado"
    return f"{md:+.1f}%" + (f" (±{m:.1f})" if m is not None else "") + f" em {n} jogo(s): {clv_calc.veredito(md, m)}"


def grupo_credito(p):
    """Grupo da cota da The Odds API a que a aposta pertence (mesma divisão de bot.GRUPOS_COTA)."""
    if p["mercado"] in ("btts", "escanteios"):
        return p["mercado"]
    return "basquete" if p.get("esporte") == "Basquete" else "futebol"


def ranking_creditos(dirig, medicao, un):
    """Grupos ordenados pelo CLV médio das consultas dirigidas, com margem de 95%: base para rever a ordem na análise final (04/01/2027)."""
    creditos = {}
    for chave, (n, _) in medicao.items():
        esp, merc = chave.split("|")
        g = "btts" if merc == "btts" else "escanteios" if "corners" in merc else "basquete" if esp == "Basquete" else "futebol"
        creditos[g] = creditos.get(g, 0) + n
    itens = []
    for g in bot.GRUPOS_COTA:
        ps = [p for p in dirig if grupo_credito(p) == g]
        c = [p["clv"] * 100 for p in ps if p.get("clv") is not None]
        media = sum(c) / len(c) if c else None
        if len(c) < 10:
            txt = (f"CLV {media:+.1f}%, " if c else "") + f"só {len(c)} medida(s), pouco para decidir"
        else:
            txt = f"CLV {media:+.1f}% em {len(c)}; por jogo {clv_por_jogo(ps)}"
        itens.append((len(c) >= 10, media if media is not None else -999,
                      f"    {NOME_COTA[g]}: {txt} | ~{creditos.get(g, 0)} créditos no mês, {len(ps)} aposta(s) | {resumo(ps, un)}"))
    return [t for *_, t in sorted(itens, key=lambda i: i[:2], reverse=True)]


def _ler(nome):
    try:
        return json.loads((bot.RAIZ / "dados" / nome).read_text(encoding="utf-8"))
    except Exception:
        return []


def risco_bloqueio():
    """Consultas aceitas e recusadas pela Unibet (Kambi), pela Pinnacle e pela ESPN, por dia."""
    dias = {}
    for arq in ("saude_aovivo.json", "saude_bot.json", "saude_varredura.json"):
        for dia, fontes in (_ler(arq) or {}).items():
            for f, c in fontes.items():
                d = dias.setdefault(f, {}).setdefault(dia, {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0, "repetidas": 0, "bloqueios": 0, "min_bloqueio": 0, "ultimas": [], "quais": {}, "tipos": {}, "alertas": {}})
                for k in ("ok", "recusas", "falhas", "poupadas", "repetidas", "bloqueios", "min_bloqueio"):
                    d[k] += c.get(k, 0)
                for campo in ("quais", "tipos", "alertas"):
                    for q, n in (c.get(campo) or {}).items():
                        d[campo][q] = d[campo].get(q, 0) + n
                if c.get("ultima"):
                    d["ultimas"].append(c["ultima"])
    l = [("", False), ("RISCO DE BLOQUEIO (Unibet, Pinnacle, ESPN e balldontlie):", True)]
    if not dias:
        return l + [("  sem medição ainda", False)]
    for f in sorted(dias):
        for dia, d in sorted(dias[f].items()):
            tot = d["ok"] + d["recusas"]
            # "sem cópia" (401 da Pinnacle quando a Cloudflare não tem cópia guardada) não é bloqueio: não entra no nível de risco
            sem_copia = sum(n for q, n in d["quais"].items() if "(sem cópia no cache)" in q)
            bloqueio = sum(d["quais"].values()) - sem_copia
            sem_detalhe = max(d["recusas"] - sem_copia - bloqueio, 0)  # antes de o robô anotar o motivo
            taxa = bloqueio / tot * 100 if tot else 0
            nivel = "ALTO" if taxa >= 1 else "atenção" if bloqueio or sem_detalhe else "baixo"
            l.append((f"  {f} {dia[8:]}/{dia[5:7]}: {nivel} | {d['ok']} aceitas | bloqueio: {bloqueio} ({taxa:.1f}%) | sem cópia: {sem_copia}"
                      + (f" | recusas sem motivo anotado: {sem_detalhe}" if sem_detalhe else "") + f" | {d['falhas']} outras falhas"
                      + (f", {d['poupadas']} poupadas no descanso" if d["poupadas"] else "")
                      + (f", {d['repetidas']} evitadas pela cópia" if d["repetidas"] else "")
                      + (f" | fora do ar por bloqueio: {d['bloqueios']}x, {d['min_bloqueio']:.0f} min" if d["bloqueios"] or d["min_bloqueio"] else "")
                      + (f" | última recusa {', '.join(d['ultimas'])}" if d["ultimas"] else ""), False))
            for q, n in sorted(d["quais"].items(), key=lambda t: ("(sem cópia no cache)" in t[0], -t[1]))[:8]:
                l.append((f"    {n}x {q}", False))
            for campo, nome in (("tipos", "consultas por tipo"), ("alertas", "alertas ao vivo enviados")):
                if d[campo]:
                    l.append((f"    {nome}: " + " | ".join(f"{q} {n}" for q, n in sorted(d[campo].items(), key=lambda t: -t[1])), False))
    return l


def uso_ia(hoje):
    """Uso do GPT (GitHub Models, 1ª opção) e do Gemini (reserva) no dia e no teste."""
    u = _ler("uso_ia.json") or {}
    if not isinstance(u, dict) or not u:
        return [("", False), ("Uso das IAs: nenhum parecer registrado ainda", True)]
    def txt(d):
        ok, er = d.get("ok", 0), d.get("erro", 0)
        mods = ", ".join(f"{m.split('(')[-1].rstrip(')')} {n}" for m, n in d.get("modelos", {}).items())
        return f"{ok} parecer(es), {er} falha(s)" + (f" [{mods}]" if mods else "") + (f" | último erro: {d['ultimo_erro']}" if er and d.get("ultimo_erro") else "")
    out = [("", False), ("Uso das IAs (GPT no Groq primeiro, Gemini reserva):", True)]
    for dia in (hoje.isoformat(), (hoje - timedelta(days=1)).isoformat()):
        if dia in u:
            out += [(f"{dia[8:]}/{dia[5:7]} {n}: " + txt(u[dia].get(k, {})), False) for n, k in (("GPT (Groq)", "groq"), ("GPT (GitHub)", "gpt"), ("Gemini", "gemini"))
                    if k in u[dia] and not (k == "groq" and "sem GROQ" in u[dia][k].get("ultimo_erro", "") and not u[dia][k].get("ok"))]
    tot = {k: sum(v.get(k, {}).get("ok", 0) for v in u.values()) for k in ("groq", "gpt", "gemini")}
    out.append((f"Total registrado: GPT no Groq {tot['groq']} | GPT no GitHub {tot['gpt']} | Gemini {tot['gemini']}", False))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = bot.carregar_config()
    un = cfg.get("unidade", 100)
    ini = cfg.get("teste_inicio", "2026-12-20")
    dias = int(cfg.get("teste_dias", 10))
    plan_tudo = bot.marcar_extras([p for p in bot.sem_duplicatas(bot.ler_planilha()) if p.get("detectada", p["inicio"])[:10] >= ini])
    plan = plan_tudo  # resultado oficial: todas as linhas (linhas extras são permitidas pelas regras do projeto)
    princ = [p for p in plan_tudo if not p.get("extra")]
    extras = [p for p in plan_tudo if p.get("extra")]
    hoje = datetime.now(bot.TZ_BR).date()
    dia_n = (hoje - datetime.fromisoformat(ini).date()).days + 1
    linhas = [(f"Radar do Rafa - relatório do teste, dia {dia_n} de {dias}", True), ("", False),
              ("PRÉ-JOGO: " + resumo(plan, un), True),
              (f"Pendentes: {sum(p['resultado'] == 'pendente' for p in plan)} | sem resultado: {sum(p['resultado'] == 'sem placar' for p in plan)}", False),
              ("Só linha principal (maior EV de cada posição): " + resumo(princ, un), False),
              (f"Só linhas extras ({len(extras)}): " + resumo(extras, un), False),
              ("", False), ("CLV (valor contra o fechamento da Pinnacle):", True),
              ("Pré-jogo: " + clv(plan), False),
              ("Contando cada jogo uma vez: " + clv_por_jogo(plan), False)]
    if any(p.get("clv_estimado") for p in plan):  # linha exata sumiu no fechamento: medida à parte para conferência
        linhas += [("  Só linha exata: " + clv_por_jogo([p for p in plan if not p.get("clv_estimado")]), False),
                   ("  Só estimadas: " + clv_por_jogo([p for p in plan if p.get("clv_estimado")]), False)]
    for gname in sorted({GRUPO.get(p["mercado"], p["mercado"]) for p in plan if p.get("clv") is not None}):
        linhas.append((f"  {gname}: " + clv([p for p in plan if GRUPO.get(p["mercado"], p["mercado"]) == gname]), False))
    # mercados novos do futebol (desde 20/12/2026), à parte para não misturar com os que já estavam no teste
    from coletor import NOVOS_FUT
    eh_novo = lambda p: p.get("esporte") == "Futebol" and p.get("origem") == "coletor" and p["mercado"] in NOVOS_FUT
    novos = [p for p in plan if eh_novo(p)]
    linhas += [("", False), ("Mercados novos do futebol (handicap, gols do time, 1º tempo):", True)]
    if novos:
        antigos = [p for p in plan if not eh_novo(p)]
        linhas += [(f"  Só os novos ({len(novos)}): " + clv(novos) + " | " + resumo(novos, un), False),
                   ("  Sem os novos: " + clv(antigos) + " | " + resumo(antigos, un), False)]
        for m in sorted({p["mercado"] for p in novos}):
            ms = [p for p in novos if p["mercado"] == m]
            linhas.append((f"    {GRUPO.get(m, m)} ({len(ms)}): " + clv(ms) + " | " + resumo(ms, un), False))
    else:
        linhas.append(("  nenhuma aposta ainda", False))
    # consultas dirigidas na The Odds API (desde 21/12/2026, no lugar da busca paga de 1x2)
    dirig = [p for p in plan if p.get("busca") == "dirigida"]
    linhas += [("", False), (f"Consultas dirigidas em outras casas ({len(dirig)}):", True), ("  " + clv(dirig) + " | " + resumo(dirig, un), False)]
    # teste silencioso (22/12/2026): odd até 2,00 e valor de pé 15+ min depois, no basquete pré-jogo
    med = [p for p in plan if "teste_firme" in p]
    linhas += [("", False), (f"Basquete, teste do valor que dura ({len(med)} medidas):", True)]
    for rot, q in (("odd até 2,00 e valor durou", [p for p in med if p["teste_firme"]]), ("as outras", [p for p in med if not p["teste_firme"]]),
                   ("valor durou, qualquer odd", [p for p in med if p["valor_durou"]]), ("valor sumiu", [p for p in med if not p["valor_durou"]])):
        linhas.append((f"  {rot} ({len(q)}): " + clv(q) + " | " + resumo(q, un), False))
    pose = [p for p in plan if p.get("busca") == "pos_escalacao"]
    linhas += [("", False), (f"NBA pós-escalação ({len(pose)}):", True), ("  " + clv(pose) + " | " + resumo(pose, un), False)]
    mad = [p for p in plan if p.get("madrugada")]  # desde 25/12/2026: jogo de 0h a 2h anotado na véspera
    linhas += [("", False), (f"Jogos da madrugada anotados na véspera ({len(mad)}):", True), ("  " + clv(mad) + " | " + resumo(mad, un), False)]
    uso = _ler("btts_odds_api.json") or {}
    cob = [p for p in plan if p.get("cobertura")]
    linhas += [("", False), (f"Preço pago quando a Pinnacle recusou ({len(cob)}; {uso.get('pre_gasto', 0)} créditos do pré-jogo no mês):", True),
               ("  " + clv(cob) + " | " + resumo(cob, un), False)]
    linhas += [(t, False) for t in ranking_creditos(dirig, uso.get("medicao", {}), un)]
    # modelo de chutes/escanteios: antes x depois do ajuste de 20/12/2026 (backtest)
    dep = [p for p in plan if p.get("versao_modelo")]
    ant = [p for p in plan if not p.get("versao_modelo") and p["mercado"].startswith(("chutes_gol", "finalizacoes", "escanteios"))]
    linhas += [("", False), ("Modelo de chutes e escanteios:", True),
               (f"  Modelo ajustado ({len(dep)}): " + resumo(dep, un), False),
               (f"  Modelo antigo ou preço da Pinnacle ({len(ant)}): " + resumo(ant, un), False)]
    # a odd ainda estava na Unibet 5 e 15 min depois? (o valor anotado dava para pegar de verdade?)
    linhas += [("", False), ("Odd ainda disponível na Unibet:", True)]
    for k in ("5", "15"):
        conf = [p for p in plan if p.get(f"disp_{k}min") is not None]
        if not conf:
            linhas.append((f"  {k} min depois: sem conferência ainda", False))
            continue
        sim = [p for p in conf if p[f"disp_{k}min"]]
        nao = [p for p in conf if not p[f"disp_{k}min"]]
        linhas += [(f"  {k} min depois: {len(sim)}/{len(conf)} ({len(sim) / len(conf) * 100:.0f}%) ainda disponíveis", False),
                   ("    disponíveis: " + clv(sim) + " | " + resumo(sim, un), False),
                   ("    já tinham caído: " + clv(nao) + " | " + resumo(nao, un), False)]
    for esp in ("Futebol", "Basquete"):
        if any(p.get("esporte") == esp and p.get("clv") is not None for p in plan):
            linhas.append((f"  {esp}: " + clv([p for p in plan if p.get("esporte") == esp]), False))
            linhas.append(("    por jogo: " + clv_por_jogo([p for p in plan if p.get("esporte") == esp]), False))
    linhas += [
              ("", False), ("Por mercado:", True)]
    for gname in sorted({GRUPO.get(p["mercado"], p["mercado"]) for p in plan}):
        linhas.append((f"{gname}: " + resumo([p for p in plan if GRUPO.get(p["mercado"], p["mercado"]) == gname], un), False))
    linhas += [("", False), ("Por filtro:", True),
               *[(f"Parecer do {n}: " + resumo(ps, un) + " | " + clv(ps), False) for n, k in (("GPT (Groq)", "Groq"), ("GPT (GitHub)", "GitHub"), ("Gemini", "Gemini"))
                 if (ps := [p for p in plan if p.get("ia_modelo", "").startswith(k)])],
               ("IA disse APOSTAR: " + resumo([p for p in plan if p.get("veredito_ia", "").upper().startswith("APOSTAR")], un), False),
               ("IA disse NÃO: " + resumo([p for p in plan if "NAO" in p.get("veredito_ia", "").upper().replace("Ã", "A")], un), False),
               ("IA barrou (fato concreto contra): " + resumo([p for p in plan if p.get("ia_barrou")], un) + " | " + clv([p for p in plan if p.get("ia_barrou")]), False),
               *[(f"IA com confiança {n}: " + resumo(ps, un) + " | " + clv(ps), False) for c, n in (("alta", "alta"), ("media", "média"), ("baixa", "baixa"))
                 if (ps := [p for p in plan if p.get("ia_confianca") == c])],
               ("Sem parecer da IA: " + resumo([p for p in plan if not p.get("veredito_ia")], un), False),
               ("Odds desajustadas: " + resumo([p for p in plan if p.get("desajustada")], un), False),
               ("API própria (Pinnacle+Kambi): " + resumo([p for p in plan if p.get("origem") == "coletor"], un), False),
               ("The Odds API: " + resumo([p for p in plan if p.get("origem", "odds_api") == "odds_api"], un), False)]
    linhas += uso_ia(hoje)
    try:
        import historico_ia
        if "--enviar" not in sys.argv:  # não vai ao Telegram (pedido do usuário): fica guardada para a análise final (04/01/2027)
            linhas += historico_ia.relatorio(bot.ler_planilha())
            linhas += risco_bloqueio()
            linhas += nomes.resumo()
            import barradas
            import canto_limite
            linhas += barradas.resumo()
            import sincronia
            linhas += sincronia.resumo(barradas.ler(barradas.ARQ.with_name("planilha_quase.json")), barradas.ler(barradas.ARQ.with_name("planilha_aovivo.json")))
            linhas += canto_limite.resumo()
            import projecao
            linhas += projecao.resumo(barradas.ler(barradas.ARQ.with_name("planilha_aovivo.json")), barradas.ler(barradas.ARQ.with_name("planilha_quase.json")))
            import posse
            linhas += posse.do_disco()
            import odd_alta
            linhas += odd_alta.resumo(bot.ler_planilha(), *(barradas.ler(barradas.ARQ.with_name(f"planilha_{n}.json")) for n in ("aovivo", "quase")))
            import oddspapi
            linhas += oddspapi.resumo(bot.ler_planilha())
            import varredura
            linhas += varredura.resumo()
    except Exception as e:
        print(f"histórico da IA: {e}")
    # basquete pré-jogo: volume e se as linhas extras (mesma aposta em outra linha) somam lucro ou só risco
    bq = [p for p in plan_tudo if p.get("esporte") == "Basquete"]
    if bq:
        princ = [p for p in bq if not p.get("extra")]
        extra = [p for p in bq if p.get("extra")]
        nd = len({bot.dia_br(p) for p in bq}) or 1
        linhas += [("", False), ("Basquete pré-jogo (volume):", True),
                   (f"{len(bq)} apostas em {len({bot.chave_jogo(p) for p in bq})} jogos ({len(bq) / nd:.0f}/dia) | {len(princ)} posições", False),
                   ("Linha principal (maior EV): " + resumo(princ, un), False),
                   ("Linhas extras: " + resumo(extra, un), False)]
        for m in sorted({p["mercado"] for p in bq}):
            linhas.append((f"  {m}: " + resumo([p for p in bq if p["mercado"] == m], un), False))
    try:
        av_tudo = bot.marcar_extras([p for p in json.loads((bot.RAIZ / "dados" / "planilha_aovivo.json").read_text(encoding="utf-8"))
                                     if p["detectada"][:10] >= ini])
    except Exception:
        av_tudo = []
    av = av_tudo
    linhas += [("", False), ("AO VIVO: " + resumo(av, un), True),
               (f"Pendentes: {sum(p['resultado'] == 'pendente' for p in av)}", False),
               ("Só linha principal: " + resumo([p for p in av if not p.get("extra")], un), False),
               (f"Só linhas extras ({sum(1 for p in av if p.get('extra'))}): " + resumo([p for p in av if p.get("extra")], un), False)]
    for t in sorted({p.get("tipo", "?") for p in av}):
        linhas.append((f"{t}: " + resumo([p for p in av if p.get("tipo") == t], un), False))
    linhas += [("", False), ("Comparação:", True), ("Pré-jogo: " + resumo(plan, un), False), ("Ao vivo: " + resumo(av, un), False)]
    for esp in ("Futebol", "Basquete"):
        linhas += [(f"{esp} pré-jogo: " + resumo([p for p in plan if p.get("esporte") == esp], un), False),
                   (f"{esp} ao vivo: " + resumo([p for p in av if p.get("esporte", "Futebol") == esp], un), False)]
    # tênis: planilhas próprias, fora da conta do teste de futebol/basquete
    tn = [p for arq in ("planilha_tenis.json",) for p in _ler(arq)]
    tv = [p for arq in ("planilha_tenis_aovivo.json",) for p in _ler(arq)]
    if tn or tv:
        linhas += [("", False), ("TÊNIS (à parte do teste):", True), ("Pré-jogo: " + resumo(tn, un), False), ("Ao vivo: " + resumo(tv, un), False)]
        for m, nome in (("h2h", "Vencedor"), ("totals", "Total de games"), ("spreads", "Handicap de games")):
            if any(p["mercado"] == m for p in tn):
                linhas.append((f"  {nome}: " + resumo([p for p in tn if p["mercado"] == m], un), False))
        if any(p.get("desajustada") for p in tn):
            linhas.append(("  Sem Pinnacle (desajustada): " + resumo([p for p in tn if p.get("desajustada")], un), False))
        for t in sorted({p.get("tipo", "?") for p in tv}):
            linhas.append((f"  {t}: " + resumo([p for p in tv if p.get("tipo") == t], un), False))
    try:
        c = json.loads(bot.CACHE.read_text(encoding="utf-8")).get("cota_restante")
        linhas.append((f"Cota The Odds API restante: {c}", False))
    except Exception:
        pass
    if dia_n >= dias:
        linhas += [("", False), (f"Teste de {dias} dias concluído: peça ao Claude para analisar e ajustar o bot.", True)]
    linhas.append((f"Obs.: {dias} dias é amostra pequena; sorte pesa muito. Olhe o ROI por mercado com cautela.", False))
    print("\n".join(t for t, _ in linhas))
    if "--enviar" in sys.argv:
        bot.enviar(cfg, linhas)
    if "--guardar" in sys.argv:  # fica no repositório para a análise final, 04/01/2027 (não vai ao Telegram)
        pasta = Path("dados/relatorios")
        pasta.mkdir(parents=True, exist_ok=True)
        # o cron do GitHub atrasa: rodada de madrugada (antes das 6h) fecha o dia anterior
        dia_rel = (datetime.now(bot.TZ_BR) - timedelta(hours=6)).date()
        (pasta / f"{dia_rel}.txt").write_text("\n".join(t for t, _ in linhas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
