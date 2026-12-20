"""Perfil da temporada da NBA por quarto e por tempo, separado em casa/fora (placares por quarto da ESPN, grátis).

expectativa(casa, fora, periodo, lado) -> pontos esperados do time (ou do jogo) no período, cruzando o que o time
marca naquele quarto (em casa ou fora) com o que o adversário sofre no mesmo quarto, encolhido para a média da liga.
"""
import json
import statistics
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import analista

ARQ = Path(__file__).resolve().parent / "dados" / "nba_perfil.json"
QUARTOS = {"q1": [0], "q2": [1], "q3": [2], "q4": [3], "1t": [0, 1], "2t": [2, 3], "jogo": [0, 1, 2, 3]}
DP = {  # desvio-padrão típico (pontos) por período: time sozinho / jogo inteiro
    "q1": (6.5, 9.0), "q2": (6.5, 9.0), "q3": (6.5, 9.0), "q4": (7.0, 9.5),
    "1t": (9.0, 12.5), "2t": (9.0, 12.5), "jogo": (11.5, 17.0)}
ENCOLHE = 0.35  # puxa o perfil 35% para a média da liga (amostra pequena engana)
_mem = {}


def _jogos():
    """[(data, casa, fora, [q1..q4 casa], [q1..q4 fora])] da temporada regular (cache de 12 h em disco)."""
    if _mem.get("t") and time.monotonic() - _mem["t"] < 12 * 3600:
        return _mem["jogos"]
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
        if datetime.fromisoformat(d["em"]) > datetime.now(timezone.utc) - timedelta(hours=12):
            _mem.update(t=time.monotonic(), jogos=d["jogos"])
            return d["jogos"]
    except Exception:
        pass
    hoje = datetime.now(timezone.utc)
    ini = datetime(hoje.year if hoje.month >= 10 else hoje.year - 1, 10, 1, tzinfo=timezone.utc)
    jogos, m = [], ini
    while m <= hoje:
        try:
            sb = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={m:%Y%m}&limit=1000"))
            for e in sb.get("events", []):
                if (e.get("season") or {}).get("type") != 2 or not e["status"]["type"].get("completed"):
                    continue
                cs = {c["homeAway"]: c for c in e["competitions"][0]["competitors"]}
                lq = {k: [float(x.get("value") or 0) for x in c.get("linescores", [])][:4] for k, c in cs.items()}
                if len(lq.get("home", [])) == 4 and len(lq.get("away", [])) == 4:
                    jogos.append((e["date"][:10], cs["home"]["team"]["displayName"], cs["away"]["team"]["displayName"], lq["home"], lq["away"]))
        except Exception:
            pass
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    if jogos:
        ARQ.parent.mkdir(exist_ok=True)
        ARQ.write_text(json.dumps({"em": hoje.isoformat(), "jogos": jogos}), encoding="utf-8")
    _mem.update(t=time.monotonic(), jogos=jogos)
    return jogos


def _stats():
    if "st" in _mem and _mem.get("st_t") == _mem.get("t"):
        return _mem["st"]
    jogos = _jogos()
    times = {}
    for _, c, f, qc, qf in jogos:
        for nome, lado, feitos, sofridos in ((c, "casa", qc, qf), (f, "fora", qf, qc)):
            t = times.setdefault(nome, {"casa": [], "fora": []})
            t[lado].append((feitos, sofridos))
    liga = [statistics.mean([j[3][i] for j in jogos] + [j[4][i] for j in jogos]) if jogos else 28.0 for i in range(4)]
    _mem.update(st=(times, liga), st_t=_mem.get("t"))
    return times, liga


def _media(lst, i, idx):
    v = [g[idx][i] for g in lst]
    return statistics.mean(v) if v else None


def _time(nome):
    times, _ = _stats()
    k = analista.casar(nome, list(times), 0.7)
    return times.get(k), k


def perfil_txt(nome, lado):
    """Texto: quanto o time marca/sofre por quarto (no mando do jogo de hoje), melhor quarto e 1º x 2º tempo."""
    t, k = _time(nome)
    if not t:
        return None
    _, liga = _stats()
    g = t[lado]
    if len(g) < 4:
        g = t["casa"] + t["fora"]
    if len(g) < 4:
        return None
    feitos = [_media(g, i, 0) for i in range(4)]
    sofridos = [_media(g, i, 1) for i in range(4)]
    saldo = [f - s for f, s in zip(feitos, sofridos)]
    melhor = max(range(4), key=lambda i: saldo[i])
    pior = min(range(4), key=lambda i: saldo[i])
    q = lambda xs: " ".join(f"Q{i + 1} {x:.1f}" for i, x in enumerate(xs))
    return (f"{k} ({'em casa' if lado == 'casa' else 'fora'}, {len(g)} jogos): marca {q(feitos)} | sofre {q(sofridos)} | "
            f"melhor quarto Q{melhor + 1} ({saldo[melhor]:+.1f} de saldo), pior Q{pior + 1} ({saldo[pior]:+.1f}) | "
            f"1º tempo {feitos[0] + feitos[1]:.1f} x 2º tempo {feitos[2] + feitos[3]:.1f} pts (liga: {liga[0] + liga[1]:.1f} x {liga[2] + liga[3]:.1f})")


def esperado_time(nome, adversario, lado, periodo, fracao_q=None):
    """Pontos esperados de `nome` no período. lado = 'casa'/'fora' de `nome`."""
    t, _ = _time(nome)
    o, _ = _time(adversario)
    if not t or not o:
        return None
    _, liga = _stats()
    lt = t[lado] if len(t[lado]) >= 4 else t["casa"] + t["fora"]
    lado_o = "fora" if lado == "casa" else "casa"
    lo = o[lado_o] if len(o[lado_o]) >= 4 else o["casa"] + o["fora"]
    if len(lt) < 4 or len(lo) < 4:
        return None
    tot = 0.0
    for i in QUARTOS[periodo]:
        ataque = _media(lt, i, 0) - liga[i]
        defesa = _media(lo, i, 1) - liga[i]
        tot += liga[i] + (1 - ENCOLHE) * (ataque + defesa)
    return tot


def prob_over(casa, fora, periodo, linha, lado_t=None):
    """P(Over linha) para o jogo (lado_t=None) ou para um time ('home'/'away'), por normal com desvio típico."""
    if lado_t == "home":
        mu, dp = esperado_time(casa, fora, "casa", periodo), DP[periodo][0]
    elif lado_t == "away":
        mu, dp = esperado_time(fora, casa, "fora", periodo), DP[periodo][0]
    else:
        a, b = esperado_time(casa, fora, "casa", periodo), esperado_time(fora, casa, "fora", periodo)
        mu, dp = (None if a is None or b is None else a + b), DP[periodo][1]
    if mu is None:
        return None, None
    return 1 - statistics.NormalDist(mu, dp).cdf(linha), mu


def q4_info(nome, lado):
    """4º quarto no mando de hoje: saldo médio no Q4, % de Q4 vencidos, % de jogos virados/encostados no Q4
    (estava perdendo depois do Q3 e venceu)."""
    t, k = _time(nome)
    if not t:
        return None
    g = t[lado] if len(t[lado]) >= 6 else None
    if not g:
        return None
    saldo = [f[3] - s[3] for f, s in g]
    atras = [(f, s) for f, s in g if sum(f[:3]) < sum(s[:3])]
    viradas = [1 for f, s in atras if sum(f) > sum(s)]
    perto = [(f, s) for f, s in g if abs(sum(f[:3]) - sum(s[:3])) <= 5]  # clutch: chegou ao Q4 com até 5 de diferença
    return {"clutch_j": len(perto), "clutch_v": sum(1 for f, s in perto if sum(f) > sum(s)),
            "time": k, "jogos": len(g), "saldo_q4": statistics.mean(saldo),
            "pct_q4": sum(1 for x in saldo if x > 0) / len(g),
            "atras_q3": len(atras), "viradas": len(viradas)}
