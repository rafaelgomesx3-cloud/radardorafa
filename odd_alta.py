"""Odd alta só com contexto (pedido do usuário, 25/12/2026): a meta é acertar perto de 3 em cada 4 apostas, então o radar aposta
abaixo de odd_teto (2,30). De odd_teto para cima só entra quando o contexto justifica o risco x retorno (motivo abaixo).
As outras ficam anotadas em silêncio, com resultado: ao vivo em planilha_quase.json (FILTRO), pré-jogo em odds_altas_pre.json."""
import json
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "dados" / "odds_altas_pre.json"
FILTRO = "odd alta sem contexto"
# alertas ao vivo que já nascem de um cenário do jogo, conferido antes de sair
CENARIOS = {"Trocação": "os dois times atacando", "Jogo aberto": "jogo aberto e quem perde pressiona", "Gol tardio": "times de gol no fim e jogo vivo",
            "Intervalo": "1º tempo lido no intervalo", "Over à frente": "jogo bom para gols, com aposta reduzida",
            "Escanteios do time": "critérios dos cantos batidos: placar, força, quem ataca e 8% de valor", "Favorito perdendo": "favorito perde e pressiona", "Super favorito perdendo": "super favorito perde e pressiona",
            "Remontada": "perdia por 15 ou mais e encostou com uma corrida de pontos",
            "Q4 forte": "time forte no 4º quarto, perdendo por pouco", "Canto limite": "acréscimo do canto limite"}
chave = lambda p: (p.get("evento_id"), p["mercado"], p["selecao"])


def alta(cfg, p):
    return p["odd"] >= cfg.get("odd_teto", 2.3)


def _pre(cfg, p):
    if p["mercado"] == "btts":
        return "cenário do ambas marcam confirmado"  # só entra pelo método, que já exige o cenário
    parecer = (p.get("analise") or {}).get("parecer") or {}
    v = unicodedata.normalize("NFKD", str(parecer.get("veredito") or "")).encode("ascii", "ignore").decode().upper().strip()
    if not v.startswith("APOSTAR") or parecer.get("confianca") not in ("alta", "media"):
        return None
    if ">=" in v:
        try:
            if p["odd"] < float(v.split(">=")[1].strip().split()[0].replace(",", ".")):
                return None
        except (IndexError, ValueError):
            return None
    ev = p["ev_min_metodos"] if p.get("ev_min_metodos") is not None else p["ev"]
    if ev < cfg.get("odd_alta_ev_pre", 0.04):
        return None
    return f"IA a favor (confiança {parecer['confianca'].replace('media', 'média')}) e EV de {ev:.1%} em todas as contas"


def _futebol(cfg, p):
    x = p.get("pressao") or {}
    ch, gl, ca = (x.get(k) or 0 for k in ("chutes", "gol", "cantos"))
    if "Over" not in p["selecao"]:
        return None
    if p["mercado"] in ("totals", "gols_1t") and gl >= cfg.get("odd_alta_no_gol", 2):
        return f"pressão forte: {gl:g} chutes no gol nos últimos minutos"
    if p["mercado"] == "escanteios" and ch >= 4 and ca >= 2:
        return f"pressão forte: {ch:g} chutes e {ca:g} escanteios nos últimos minutos"
    return None


def _basquete(cfg, p):
    """Projeção bem a favor com metade do jogo já vista: antes disso ela erra demais."""
    f = p["folga"] if p.get("folga") is not None else p.get("folga_placar")
    if f is None or (p.get("quartos") or 0) < cfg.get("odd_alta_quartos", 2) or f < cfg.get("odd_alta_folga", 3):
        return None
    return f"projeção {f:.0f} pts a favor depois do intervalo"


def motivo(cfg, p):
    """O contexto que justifica a odd alta da aposta p, ou None. Ao vivo = tem "tipo"."""
    if "tipo" not in p:
        return _pre(cfg, p)
    return CENARIOS.get(p["tipo"]) or (_futebol if p["esporte"] == "Futebol" else _basquete)(cfg, p)


def barrada(cfg, p):
    return alta(cfg, p) and not motivo(cfg, p)


def separar(cfg, al):
    """Última conferência antes do envio (a odd pode ter subido na releitura). [(aposta, mensagem)] -> (saem, ficam só anotadas)."""
    grupo = lambda p: (p["evento_id"], p["mercado"], p["selecao"].rsplit(" ", 1)[0])
    fora = [x for x in al if barrada(cfg, x[0])]
    sai = [x for x in al if not barrada(cfg, x[0])]
    sem = {grupo(p) for p, m in fora if m} - {grupo(p) for p, m in sai if m}
    fora += [x for x in sai if not x[1] and grupo(x[0]) in sem]  # linha extra não vai sozinha: ela não tem mensagem
    out = []
    for p, m in sai:
        if not m and grupo(p) in sem:
            continue
        if alta(cfg, p):
            p = p if p.get("odd_alta") else dict(p, odd_alta=motivo(cfg, p))
            m = list(m) + [(f"🎲 Odd alta com contexto: {p['odd_alta']}", False)] if m else m
        out.append((p, m))
    return out, fora


def _ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def filtrar_pre(apostas, cfg, plan, anotar=True):
    """Tira do pré-jogo de futebol e basquete a odd alta sem contexto. A que já está na planilha continua: pode ter sido apostada."""
    ja, sai, fora = {chave(p) for p in plan}, [], []
    for a in apostas:
        if a.get("esporte") not in ("Futebol", "Basquete") or not alta(cfg, a) or chave(a) in ja:
            sai.append(a)
        elif m := motivo(cfg, a):
            sai.append(dict(a, odd_alta=m))
        else:
            fora.append(a)
    if fora and anotar:
        d = _ler()
        vistas = {chave(p) for p in d}
        campos = ("evento_id", "sport_key", "esporte", "liga", "jogo", "casa_time", "fora_time", "inicio", "mercado", "selecao", "casa", "odd", "odd_justa", "ev", "ev_min_metodos")
        novas = {chave(a): {**{k: a.get(k) for k in campos}, "stake": cfg.get("unidade", 100), "detectada": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "veredito_ia": ((a.get("analise") or {}).get("parecer") or {}).get("veredito", ""), "placar": "", "resultado": "pendente", "lucro": 0, "lucro_unidade": 0}
                 for a in fora if a.get("evento_id") and chave(a) not in vistas}
        if novas:
            ARQ.parent.mkdir(exist_ok=True)
            ARQ.write_text(json.dumps(d + list(novas.values()), ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Odd alta sem contexto: {len(fora)} aposta(s) fora, {len(novas)} anotada(s) agora")
    return sai


def liquidar(agora=None):
    import varredura
    d = _ler()
    n = varredura.dar_resultado(d, agora or datetime.now(timezone.utc))
    if n:
        ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return n


def resumo(pre, vivo, quase):
    """Linhas do relatório: o corte ajudou? Compara o que entrou com o que ficou de fora."""
    import relatorio
    ja = {chave(p) for p in pre + vivo}
    unicas = list({chave(p): p for p in reversed(quase) if p.get("filtro") == FILTRO}.values())
    out = [("", False), ("ODD ALTA (2,30 ou mais), desde 25/12:", True)]
    for rot, q in (("entrou com contexto, pré-jogo", [p for p in pre if p.get("odd_alta")]), ("entrou com contexto, ao vivo", [p for p in vivo if p.get("odd_alta")]),
                   ("fora, pré-jogo", [p for p in _ler() if chave(p) not in ja]), ("fora, ao vivo", [p for p in unicas if chave(p) not in ja])):
        v, d = sum(p["resultado"] == "ganhou" for p in q), sum(p["resultado"] == "perdeu" for p in q)
        out.append((f"  {rot} ({len(q)}): " + (f"acerto {v / (v + d):.0%} | " if v + d else "") + relatorio.resumo(q, 100), False))
    return out
