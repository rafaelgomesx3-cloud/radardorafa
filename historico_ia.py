"""Histórico das sugestões da IA: guarda cada parecer (inclusive os refeitos) para medir a assertividade no dia 30.

dados/ia_historico.jsonl   um parecer por linha (só acrescenta; linha estragada é ignorada na leitura)
dados/ia_resultados.json   resultado das apostas com parecer que não ficaram na planilha

Uso:  python historico_ia.py              (mostra o relatório da IA)
      python historico_ia.py --recuperar  (remonta os pareceres antigos a partir do histórico do git)
"""
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import bot

HIST = bot.RAIZ / "dados" / "ia_historico.jsonl"
RESULT = bot.RAIZ / "dados" / "ia_resultados.json"
CAMPOS = ("evento_id", "sport_key", "esporte", "liga", "jogo", "casa_time", "fora_time", "inicio", "mercado", "selecao",
          "casa", "odd", "odd_justa", "prob", "ev", "stake")
FIM = ("ganhou", "perdeu", "anulada", "meia vitória", "meia derrota")


def _data(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _num(x):
    try:
        return float(str(x).replace("%", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def registro(a, an):
    """Monta a linha do histórico a partir da aposta e da análise dela."""
    p = an["parecer"]
    return {"em": an.get("analisado_em"), **{c: a.get(c) for c in CAMPOS},
            "prob_metodo": an.get("p_final"), "ev_ajustado": an.get("ev_ajustado"), "selo": an.get("selo"), "modelo": an.get("ia", ""),
            "veredito": p.get("veredito", ""), "confianca": p.get("confianca", ""), "prob_ia": p.get("prob_final"),
            "odd_minima": p.get("odd_minima"), "fato_contra": p.get("fato_contra") or "", "desfalques": p.get("desfalques") or {}, "desfalques_principais": p.get("desfalques_principais") or {}, "peso_elenco": p.get("peso_elenco") or {}, "barrou": bot.ia_segura({"analise": an}),
            "resumo": p.get("resumo") or "", "analise": p.get("analise") or "", "com_escalacao": bool(an.get("com_escalacao"))}


def _id(r):
    return (r["em"], r["jogo"], r["mercado"], r["selecao"])


def ler():
    out = {}
    if HIST.exists():
        for l in HIST.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(l)
                out[_id(r)] = r
            except (ValueError, KeyError, TypeError):
                continue
    return sorted(out.values(), key=lambda r: r["em"] or "")


def guardar(regs):
    """Acrescenta só o que ainda não está no arquivo."""
    vistos = {_id(r) for r in ler()}
    novos = {_id(r): r for r in regs if r.get("em") and _id(r) not in vistos}
    if novos:
        HIST.parent.mkdir(exist_ok=True)
        with HIST.open("a", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in novos.values())
    return len(novos)


def _chave(r):
    return (bot.chave_jogo(r), r["mercado"], r["selecao"])


def _chave_txt(r):
    return json.dumps(_chave(r), ensure_ascii=False)


def finais(regs):
    """O que vale na conta: o último parecer de cada aposta dado ANTES do jogo começar."""
    out = {}
    for r in sorted(regs, key=lambda r: r["em"]):
        if _data(r["em"]) < _data(r["inicio"]):
            out[_chave(r)] = r
    return list(out.values())


def _resultados():
    try:
        return json.loads(RESULT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def conferir(limite=60):
    """Preenche pela ESPN (grátis) o resultado das apostas com parecer que não estão na planilha."""
    import analista
    res, plan = _resultados(), {_chave(p) for p in bot.ler_planilha()}
    agora, n = datetime.now(timezone.utc), 0
    faltam = [r for r in finais(ler()) if _chave(r) not in plan and _chave_txt(r) not in res
              and agora - timedelta(days=4) < _data(r["inicio"]) < agora - timedelta(hours=2)]
    for r in faltam[:limite]:
        try:
            x = analista.resultado_espn(r)
        except Exception:
            x = None
        if x:
            res[_chave_txt(r)] = {"placar": x[0], "resultado": x[1]}
            n += 1
    if n:
        RESULT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return n


def sentido(r):
    """apostar | nao | espera (a IA só apostaria com odd maior do que a anotada)."""
    v = (r.get("veredito") or "").upper().replace("Ã", "A")
    if "NAO" in v:
        return "nao"
    m = re.search(r">=?\s*(\d+(?:[.,]\d+)?)", v)
    minima = _num(m.group(1)) if m else None
    return "espera" if minima and r["odd"] < minima else "apostar"


def com_resultado(regs, plan):
    """Junta cada parecer final com o resultado (planilha primeiro, depois a conferência própria)."""
    por, res, out = {_chave(p): p for p in plan}, _resultados(), []
    for r in finais(regs):
        p = por.get(_chave(r))
        x = p if p else res.get(_chave_txt(r)) or {}
        out.append({**r, "resultado": x.get("resultado", "pendente"), "clv": (p or {}).get("clv"), "na_planilha": bool(p)})
    return out


def _conta(rs):
    """Acerto e ROI com 1 unidade fixa em cada aposta (compara os grupos sem o peso do stake)."""
    f = [r for r in rs if r["resultado"] in FIM]
    if not f:
        return f"{len(rs)} parecer(es), nenhum conferido"
    g = sum(r["resultado"] in ("ganhou", "meia vitória") for r in f)
    pe = sum(r["resultado"] in ("perdeu", "meia derrota") for r in f)
    lu = sum(bot.lucro_un(r["odd"], r["resultado"]) for r in f)
    c = [r["clv"] for r in rs if r.get("clv") is not None]
    return (f"{g}V {pe}D | ROI {lu / len(f) * 100:+.0f}% (1 un fixa)" + (f" | CLV {sum(c) / len(c) * 100:+.1f}% em {len(c)}" if c else "")
            + (f" | {len(rs) - len(f)} sem resultado" if len(rs) > len(f) else ""))


def relatorio(plan):
    """Linhas (texto, negrito) da seção de assertividade da IA."""
    regs = ler()
    if not regs:
        return []
    rs = com_resultado(regs, plan)
    l = [("", False), ("ASSERTIVIDADE DA IA:", True),
         (f"{len(regs)} pareceres guardados, {len(rs)} apostas (vale o último parecer antes do jogo)", False)]
    for s, nome in (("apostar", "Disse APOSTAR"), ("nao", "Disse NÃO"), ("espera", "Só com odd maior")):
        g = [r for r in rs if sentido(r) == s]
        if g:
            l.append((f"{nome}: {_conta(g)}", False))
    for c, nome in (("alta", "alta"), ("media", "média"), ("baixa", "baixa")):
        g = [r for r in rs if r["confianca"] == c and sentido(r) == "apostar"]
        if g:
            l.append((f"  APOSTAR com confiança {nome}: {_conta(g)}", False))
    g = [r for r in rs if r["barrou"]]
    if g:
        l.append((f"Barradas por fato concreto: {_conta(g)}", False))
    for m in sorted({r["modelo"] for r in rs if r["modelo"]}):
        g = [r for r in rs if r["modelo"] == m and sentido(r) == "apostar"]
        if g:
            l.append((f"  APOSTAR, {m}: {_conta(g)}", False))
    # quem estimou melhor a chance: IA ou método? (Brier: erro médio ao quadrado, menor é melhor)
    b = []
    for r in rs:
        pi, pm = _num(r.get("prob_ia")), r.get("prob_metodo") or r.get("prob")
        pi = pi / 100 if pi and pi > 1 else pi
        if r["resultado"] in ("ganhou", "perdeu") and pi and 0 < pi < 1 and pm:
            y = r["resultado"] == "ganhou"
            b.append(((pi - y) ** 2, (pm - y) ** 2))
    if b:
        i, m = (sum(x[k] for x in b) / len(b) for k in (0, 1))
        l.append((f"Erro na chance estimada (menor é melhor): IA {i:.3f} x método {m:.3f} em {len(b)} apostas", False))
    if sum(r["resultado"] in FIM for r in rs) < 100:
        l.append(("Amostra ainda pequena, e linhas do mesmo jogo contam como apostas separadas: só indício.", False))
    return l


def recuperar():
    """Pareceres antigos: percorre as versões da busca e da planilha guardadas no git."""
    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, cwd=bot.RAIZ, check=True).stdout

    def versoes(arq):
        def uma(l):
            c, quando = l.split(" ", 1)
            try:
                return _data(quando).astimezone(timezone.utc).isoformat(), json.loads(git("show", f"{c}:{arq}").decode("utf-8"))
            except (ValueError, subprocess.CalledProcessError):
                return quando, None
        with ThreadPoolExecutor(6) as ex:
            return list(ex.map(uma, git("log", "--reverse", "--format=%H %cI", "--", arq).decode().splitlines()))
    regs, analises = {}, {}
    for _, d in versoes("dados/ultima_busca.json"):
        for a in (d or {}).get("apostas", []) if not (d or {}).get("demo") else []:
            an = a.get("analise") or {}
            if (an.get("parecer") or {}).get("veredito") and an.get("analisado_em"):
                r = {**registro(a, an), "recuperado": True}
                regs.setdefault(_id(r), r)
                analises.setdefault((_chave(r), r["veredito"]), r)
    for quando, d in versoes("dados/planilha.json"):
        for p in d or []:
            if not p.get("veredito_ia"):
                continue
            em = p.get("ia_em")
            if (em and (em, p["jogo"], p["mercado"], p["selecao"]) in regs) or (not em and (_chave(p), p["veredito_ia"]) in analises):
                continue
            r = {**registro(p, {"parecer": {"veredito": p["veredito_ia"], "confianca": p.get("ia_confianca", ""), "fato_contra": p.get("ia_fato", "")},
                                "ia": p.get("ia_modelo", ""), "analisado_em": em or quando, "ev_ajustado": p.get("ev_ajustado"), "selo": p.get("selo")}),
                 "recuperado": True}
            if not em:  # hora aproximada: a do primeiro registro com esse parecer
                r["hora_aproximada"] = True
                analises[(_chave(p), p["veredito_ia"])] = r
            regs.setdefault(_id(r), r)
    return guardar(sorted(regs.values(), key=lambda r: r["em"]))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--recuperar" in sys.argv:
        print(f"{recuperar()} parecer(es) recuperado(s), {conferir()} resultado(s) conferido(s)")
    print("\n".join(t for t, _ in relatorio(bot.ler_planilha())))
