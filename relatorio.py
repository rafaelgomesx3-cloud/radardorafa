"""Relatório diário do teste (Telegram): resultado das apostas desde o início do teste, por mercado e por filtro."""
import json
import re
import sys
from datetime import datetime, timezone

import bot

GRUPO = {"h2h": "1x2", "totals": "Gols", "spreads": "Handicap", "escanteios": "Escanteios", "escanteios_time": "Escanteios",
         "chutes_gol": "Chutes ao gol", "chutes_gol_time": "Chutes ao gol", "finalizacoes": "Finalizações",
         "finalizacoes_time": "Finalizações"}


def resumo(linhas, un):
    fech = [p for p in linhas if p["resultado"] in ("ganhou", "perdeu", "anulada")]
    if not fech:
        return "sem apostas conferidas"
    g = sum(p["resultado"] == "ganhou" for p in fech)
    pe = sum(p["resultado"] == "perdeu" for p in fech)
    st, lu = sum(p["stake"] for p in fech), sum(p["lucro"] for p in fech)
    roi = lu / st * 100 if st else 0
    return f"{g}V {pe}D | {lu / un:+.2f} un (R$ {lu:+.2f}) | ROI {roi:+.1f}%"


def _ler(nome):
    try:
        return json.loads((bot.RAIZ / "dados" / nome).read_text(encoding="utf-8"))
    except Exception:
        return []


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = bot.carregar_config()
    un = cfg.get("unidade", 100)
    ini = cfg.get("teste_inicio", "2026-12-20")
    dias = int(cfg.get("teste_dias", 10))
    plan = [p for p in bot.ler_planilha() if p.get("detectada", p["inicio"])[:10] >= ini]
    hoje = datetime.now(bot.TZ_BR).date()
    dia_n = (hoje - datetime.fromisoformat(ini).date()).days + 1
    linhas = [(f"Radar do Rafa - relatório do teste, dia {dia_n} de {dias}", True), ("", False),
              ("PRÉ-JOGO: " + resumo(plan, un), True),
              (f"Pendentes: {sum(p['resultado'] == 'pendente' for p in plan)} | sem resultado: {sum(p['resultado'] == 'sem placar' for p in plan)}", False),
              ("", False), ("Por mercado:", True)]
    for gname in sorted({GRUPO.get(p["mercado"], p["mercado"]) for p in plan}):
        linhas.append((f"{gname}: " + resumo([p for p in plan if GRUPO.get(p["mercado"], p["mercado"]) == gname], un), False))
    linhas += [("", False), ("Por filtro:", True),
               ("Gemini disse APOSTAR: " + resumo([p for p in plan if p.get("veredito_ia", "").upper().startswith("APOSTAR")], un), False),
               ("Gemini disse NÃO: " + resumo([p for p in plan if "NAO" in p.get("veredito_ia", "").upper().replace("Ã", "A")], un), False),
               ("Sem parecer da IA: " + resumo([p for p in plan if not p.get("veredito_ia")], un), False),
               ("Odds desajustadas: " + resumo([p for p in plan if p.get("desajustada")], un), False),
               ("API própria (Pinnacle+Kambi): " + resumo([p for p in plan if p.get("origem") == "coletor"], un), False),
               ("The Odds API: " + resumo([p for p in plan if p.get("origem", "odds_api") == "odds_api"], un), False)]
    # basquete pré-jogo: volume e se as linhas extras (mesma aposta em outra linha) somam lucro ou só risco
    bq = [p for p in plan if p.get("esporte") == "Basquete"]
    if bq:
        pos = {}
        for p in bq:  # posição = jogo + mercado + seleção sem o número da linha (Over 108.5 e Over 110.5 = mesma posição)
            k = (p["jogo"], p["mercado"], re.sub(r"\s*[+-]?\d+(\.\d+)?$", "", p["selecao"]))
            pos.setdefault(k, []).append(p)
        princ = [max(ps, key=lambda x: x.get("ev", 0)) for ps in pos.values()]
        extra = [p for p in bq if not any(p is q for q in princ)]
        nd = len({bot.dia_br(p) for p in bq}) or 1
        linhas += [("", False), ("Basquete pré-jogo (volume):", True),
                   (f"{len(bq)} apostas em {len({p['jogo'] for p in bq})} jogos ({len(bq) / nd:.0f}/dia) | {len(pos)} posições", False),
                   ("Linha principal (maior EV): " + resumo(princ, un), False),
                   ("Linhas extras: " + resumo(extra, un), False)]
        for m in sorted({p["mercado"] for p in bq}):
            linhas.append((f"  {m}: " + resumo([p for p in bq if p["mercado"] == m], un), False))
    try:
        av = [p for p in json.loads((bot.RAIZ / "dados" / "planilha_aovivo.json").read_text(encoding="utf-8"))
              if p["detectada"][:10] >= ini]
    except Exception:
        av = []
    linhas += [("", False), ("AO VIVO: " + resumo(av, un), True),
               (f"Pendentes: {sum(p['resultado'] == 'pendente' for p in av)}", False)]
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
        linhas += [("", False), ("Teste de 10 dias concluído: peça ao Claude para analisar e ajustar o bot.", True)]
    linhas.append(("Obs.: 10 dias é amostra pequena; sorte pesa muito. Olhe o ROI por mercado com cautela.", False))
    print("\n".join(t for t, _ in linhas))
    if "--enviar" in sys.argv:
        bot.enviar(cfg, linhas)


if __name__ == "__main__":
    main()
