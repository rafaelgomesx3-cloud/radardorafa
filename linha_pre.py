"""Vantagem esperada do mandante antes do jogo na EuroLeague (a da NBA vem da ESPN: projecao.linha_pre). Pedido do usuário, 26/12/2026.

1º) handicap da Pinnacle, guardado nas buscas do pré-jogo, que já o leem (nenhuma consulta nova): dados/linha_pre.json, por evento da Unibet;
2º) sem ele, a força dos times: resultados da temporada (nba_perfil), com o mando. Medida em 656 jogos de 2024/25 e 2025/26 (backtest/handicap_el.py).
Sem nenhum dos dois, o monitor segue na conta antiga."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import nba_perfil

ARQ = Path(__file__).resolve().parent / "dados" / "linha_pre.json"
PINNACLE, FORCA = "handicap pré-jogo", "força dos times"
ENCOLHE, MANDO, JOGOS_MANDO, MIN_JOGOS, MIN_TIME = 7, 4.0, 40, 30, 4
_forca = {}  # (nº de jogos, último dia) -> (mando, {time: força})


def _ler():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar(evento, inicio, spreads):
    """A linha mais equilibrada da Pinnacle, antes do jogo. spreads = {pontos do mandante: {home, away}}. Um erro aqui nunca derruba a busca."""
    try:
        agora = datetime.now(timezone.utc)
        ok = [(abs(o["home"] - o["away"]), l) for l, o in (spreads or {}).items() if o.get("home") and o.get("away")]
        if not ok or inicio <= agora:
            return
        d = {k: v for k, v in _ler().items() if datetime.fromisoformat(v["inicio"]) > agora - timedelta(days=2)}
        d[str(evento)] = {"linha": -min(ok)[1], "inicio": inicio.isoformat(), "lida": agora.isoformat(timespec="seconds")}
        ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:
        print(f"linha pré-jogo: {type(e).__name__} {e}", flush=True)


def pinnacle(evento):
    """Vantagem do mandante no handicap da Pinnacle guardado antes do jogo, ou None. Na NBA vale quando a ESPN não é lida (fonte_nba.py)."""
    v = _ler().get(str(evento))
    return v["linha"] if v and abs(v.get("linha", 99)) <= 25 else None


def calcular(jogos):
    """(mando, {time: (força, jogos)}): diferença do placar = mando + força da casa - força de fora, puxada para zero com poucos jogos."""
    difs = [(j[1], j[2], sum(j[3]) - sum(j[4])) for j in jogos]
    mando = (sum(d for *_, d in difs) + MANDO * JOGOS_MANDO) / (len(difs) + JOGOS_MANDO)
    lados = {}
    for c, f, d in difs:
        lados.setdefault(c, []).append((f, d - mando))
        lados.setdefault(f, []).append((c, mando - d))
    r = dict.fromkeys(lados, 0.0)
    for _ in range(200):
        maior = 0.0
        for t, js in lados.items():
            novo = sum(d + r[adv] for adv, d in js) / (len(js) + ENCOLHE)
            maior, r[t] = max(maior, abs(novo - r[t])), novo
        if maior < 1e-6:
            break
    return mando, {t: (r[t], len(lados[t])) for t in r}


def forca(casa, fora, liga="euroleague"):
    jogos = nba_perfil._jogos(liga)
    if len(jogos) < MIN_JOGOS:
        return None
    chave = (len(jogos), max(j[0] for j in jogos))
    if chave not in _forca:
        _forca.clear()
        _forca[chave] = calcular(jogos)
    mando, r = _forca[chave]
    a, b = (r.get(nba_perfil._time(t, liga)[1]) for t in (casa, fora))
    if not a or not b or a is b or min(a[1], b[1]) < MIN_TIME:
        return None
    return mando + a[0] - b[0]


def euroleague(evento, casa, fora):
    """(vantagem esperada do mandante, de onde veio) ou (None, None)."""
    try:
        x = _ler().get(str(evento))
        if x and abs(float(x["linha"])) <= 25:
            return float(x["linha"]), PINNACLE
        v = forca(casa, fora)
        return (None, None) if v is None else (round(v, 1), FORCA)
    except Exception as e:
        print(f"linha pré-jogo: {type(e).__name__} {e}", flush=True)
        return None, None
