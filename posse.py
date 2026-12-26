"""Posse efetiva no futebol ao vivo, TESTE SILENCIOSO: a posse dos últimos ~10 min virou chute no gol ou foi só bola no pé?

Cada aposta de futebol ao vivo (alertada, quase ou barrada) guarda os números do momento no campo "posse_efetiva". Nenhum alerta, critério
ou texto muda, e não há consulta nova: usa a posse e os chutes da ESPN que o monitor já lê. Desligar: "posse_sombra": false.
Resumo com os resultados: python posse.py. Conferir em 04/01/2027. Antes do jogo a medida não ganhou das odds (backtest de 26/12/2026)."""
import json
import re
from pathlib import Path

DADOS = Path(__file__).resolve().parent / "dados"
DOMINIO = 55  # % da posse na janela para dizer que um time teve a bola
CLASSES = {"efetiva": "posse efetiva (55%+ e chute no gol)", "esteril": "posse sem perigo (55%+ e nenhum chute no gol)", "dividida": "posse dividida", None: "sem dados da ESPN"}


def medir(hist, janela=10):
    """{minutos, posse, gol, chutes} (casa, fora) da janela. A ESPN só dá a posse acumulada; a da janela sai da diferença entre as duas leituras."""
    tem = [(m, s) for m, s in hist or [] if s.get("posse_c") is not None and s.get("posse_f") is not None]
    if len(tem) < 2 or tem[-1][0] != hist[-1][0]:
        return None
    m2, b = tem[-1]
    antes = next(((m, s) for m, s in reversed(tem[:-1]) if m2 - m >= janela), tem[0])
    m1, a = antes
    if m2 - m1 < janela / 2 or m2 - m1 > 2 * janela:
        return None
    pc = min(100.0, max(0.0, (b["posse_c"] * m2 - a["posse_c"] * m1) / (m2 - m1)))
    dif = lambda k: [None if None in (a.get(f"{k}_{x}"), b.get(f"{k}_{x}")) else max(0, b[f"{k}_{x}"] - a[f"{k}_{x}"]) for x in "cf"]
    return {"minutos": m2 - m1, "posse": [round(pc, 1), round(100 - pc, 1)], "gol": dif("gol"), "chutes": dif("chutes"), "posse_jogo": [b["posse_c"], b["posse_f"]]}


def classe(d):
    """(classe, lado que teve a bola: 0 casa, 1 fora, None)."""
    if not d or None in d["gol"]:
        return None, None
    i = 0 if d["posse"][0] >= d["posse"][1] else 1
    if d["posse"][i] < DOMINIO:
        return "dividida", None
    return ("efetiva" if d["gol"][i] >= 1 else "esteril"), i


def anotar(cfg, linha, hist):
    """Põe os números na aposta. Um erro aqui nunca pode derrubar o alerta."""
    if not cfg.get("posse_sombra", True):
        return linha
    try:
        linha["posse_efetiva"] = medir(hist, cfg.get("aovivo_momento_minutos", 10))
    except Exception as e:
        print(f"posse efetiva (sombra): {type(e).__name__} {e}", flush=True)
    return linha


def _grupo(p):
    if p["mercado"] == "h2h":
        return "Empate" if p["selecao"] == "Draw" else "Vitória do time"
    lado = "Over" if "Over" in p["selecao"] else "Under"
    return f"{lado} de {'escanteios' if p['mercado'].startswith('escanteios') else 'gols'}"


def _classe_aposta(p):
    c, i = classe(p["posse_efetiva"])
    if p["mercado"] == "h2h" and p["selecao"] != "Draw" and i is not None and p["selecao"] != p[("casa_time", "fora_time")[i]]:
        return "rival"  # a bola estava com o adversário do time apostado
    return c


def resumo(*planilhas):
    """Linhas do relatório: uma aposta por jogo, mercado e lado (a primeira vista), 1 unidade cada. planilhas = (nome, apostas)."""
    out = [("", False), ("POSSE EFETIVA AO VIVO (sombra, desde 26/12/2026; futebol, 1 un por aposta):", True)]
    achou = False
    for nome, ps in planilhas:
        vistas = {}
        for p in sorted((p for p in ps if "posse_efetiva" in p), key=lambda p: (p["detectada"], -p["ev"])):
            vistas.setdefault((p["evento_id"], p["mercado"], re.sub(r"\s*\d+(\.\d+)?$", "", p["selecao"])), p)
        grupos = {}
        for p in vistas.values():
            grupos.setdefault((_grupo(p), _classe_aposta(p)), []).append(p)
        for (g, c), xs in sorted(grupos.items(), key=lambda x: (x[0][0], str(x[0][1]))):
            achou = True
            fim = [p for p in xs if p["resultado"] in ("ganhou", "perdeu")]
            v = sum(p["resultado"] == "ganhou" for p in fim)
            un = sum(p["odd"] - 1 if p["resultado"] == "ganhou" else -1 for p in fim)
            out.append((f"  {nome}, {g}, {CLASSES.get(c, 'a bola era do adversário')}: {v}V {len(fim) - v}D, {un:+.2f} un, {len({p['evento_id'] for p in fim})} jogo(s), {len(xs) - len(fim)} sem green/red", False))
    return out if achou else out + [("  nenhuma aposta anotada ainda", False)]


def do_disco():
    ler = lambda n: json.loads((DADOS / n).read_text(encoding="utf-8")) if (DADOS / n).exists() else []
    return resumo(*((n, ler(f"planilha_{a}.json")) for n, a in (("Alertada", "aovivo"), ("Quase", "quase"), ("Barrada", "barradas"))))


if __name__ == "__main__":
    print("\n".join(t for t, _ in do_disco()))
