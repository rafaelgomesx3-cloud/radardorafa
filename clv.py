"""CLV quando a linha exata sumiu do fechamento e margem de erro por jogo. Só mede: não muda critério nem alerta.

Estimativa: parte da linha mais próxima que a Pinnacle ainda oferece no mesmo mercado e leva a chance justa até a linha apostada.
Basquete: pontos ~ normal (desvio medido nas linhas alternativas da Pinnacle em 21/12/2026).
Futebol: gols/escanteios ~ Poisson; handicap ~ diferença de duas Poisson (Skellam).
"""
import math
from statistics import NormalDist

N = NormalDist()


def _pois(lam, n):
    p, out = math.exp(-lam), []
    for k in range(n + 1):
        out.append(p)
        p *= lam / (k + 1)
    return out


def _q(dist, corte):
    """Chance justa equivalente de passar do corte (dist = {resultado: prob}); linha inteira devolve e ,25/,75 divide em duas."""
    cortes = [corte] if round(corte * 4) % 2 == 0 else [corte - 0.25, corte + 0.25]
    g = sum(p for c in cortes for x, p in dist.items() if x > c)
    r = sum(p for c in cortes for x, p in dist.items() if x < c)
    return g / (g + r) if g + r > 0 else None


def _acha(f, alvo, a, b):
    """Raiz de f(x) = alvo, f crescente."""
    for _ in range(24):
        m = (a + b) / 2
        a, b = (m, b) if f(m) < alvo else (a, m)
    return (a + b) / 2


def _soma(lam, n=40):
    return dict(enumerate(_pois(lam, n)))


def _dif(lc, lf, n=14):
    a, b, out = _pois(lc, n), _pois(lf, n), {}
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            out[i - j] = out.get(i - j, 0) + x * y
    return out


def total_poisson(l0, p0, linha):
    """P(Over linha) sabendo P(Over l0) = p0."""
    lam = _acha(lambda x: _q(_soma(x), l0), p0, 0.02, 25)
    return _q(_soma(lam), linha)


def handicap_poisson(l0, p0, linha, gols):
    """P(mandante cobre linha) sabendo P(cobre l0) = p0; gols = total esperado do jogo."""
    s = _acha(lambda x: _q(_dif((gols + x) / 2, (gols - x) / 2), -l0), p0, -gols + 0.05, gols - 0.05)
    return _q(_dif((gols + s) / 2, (gols - s) / 2), -linha)


def normal(l0, p0, linha, desvio, crescente=False):
    """Basquete: P(Over linha), ou P(mandante cobre linha) se crescente, a partir da linha l0."""
    d = (linha - l0) / desvio
    return N.cdf(N.inv_cdf(p0) + (d if crescente else -d))


# desvio padrão dos pontos por mercado (sport_key, período, é total de time?); medido nas escadas de linhas da Pinnacle.
# 1º tempo e quarto POR TIME só têm uma linha: valor deduzido pela proporção do total do jogo, por isso o limite menor.
DESVIO = {"basketball_nba": {"totals": 17.4, "spreads": 11.0, (0, True): 11.2, (1, False): 11.2, (1, True): 7.2, "q": 8.5, "q_time": 5.5},
          "basketball_euroleague": {"totals": 15.8, "spreads": 11.4, (0, True): 10.2, (1, False): 10.4, (1, True): 6.7, "q": 7.8, "q_time": 5.0}}
LIMITE_BASQ, LIMITE_BASQ_PARCIAL, LIMITE_FUT = 5.0, 3.0, 1.0  # além disso a estimativa não foi validada: fica sem CLV


def _over(lados, shin):
    return shin({"Over": lados["over"], "Under": lados["under"]})["Over"] if lados.get("over") and lados.get("under") else None


def estimar(p, pj, per_fech, num_final, casar, shin):
    """(chance justa da aposta p no fechamento, linha de referência) pela linha mais próxima, ou None se não dá para estimar."""
    m, sel = p["mercado"], p["selecao"]
    linha = num_final(sel)
    if linha is None or m in ("h2h", "h2h_1t", "btts"):
        return None
    basq = (p.get("sport_key") or "").startswith("basketball")
    lado_time = lambda nome: "home" if casar(nome, [p["casa_time"], p["fora_time"]]) == p["casa_time"] else "away"
    if m in ("spreads", "spreads_1t"):
        lado = lado_time(sel[: sel.rfind(" ")].strip())
        escada = {l: shin(v)["home"] for l, v in (pj.get(m) or {}).items() if len(v) == 2}
        alvo = linha if lado == "home" else -linha  # a chave da Pinnacle é o handicap do mandante
    else:
        lado = "over" if " Over " in f" {sel} " else "under" if " Under " in f" {sel} " else None
        if not lado:
            return None
        if m in ("totals", "escanteios"):
            per, side, bruto = 0, None, pj.get(m) or {}
        else:
            per = per_fech[m]
            side = lado_time(sel[: sel.find("Over" if lado == "over" else "Under")].strip()) if m.endswith("_time") else None
            bruto = pj["parciais"].get((per, side)) or {}
        escada = {l: q for l, v in bruto.items() if (q := _over(v, shin)) is not None}
        alvo = linha
    if not escada:
        return None
    l0 = min(escada, key=lambda l: (abs(l - alvo), abs(escada[l] - 0.5)))
    dist, p0 = abs(l0 - alvo), escada[l0]
    if not 0.02 < p0 < 0.98:
        return None
    if basq:
        d = DESVIO.get(p["sport_key"])
        if not d or m == "spreads_1t":
            return None
        if m in ("totals", "spreads"):
            dv, lim = d[m], LIMITE_BASQ
        elif per in (0, 1):
            dv, lim = d[(per, bool(side))], LIMITE_BASQ_PARCIAL if per and side else LIMITE_BASQ
        else:
            dv, lim = d["q_time" if side else "q"], LIMITE_BASQ_PARCIAL
        if dist > lim:
            return None
        q = normal(l0, p0, alvo, dv, m == "spreads")
    else:
        if dist > LIMITE_FUT:
            return None
        if m.startswith("spreads"):
            tot = pj["totals"] if m == "spreads" else (pj["parciais"].get((1, None)) or {})
            tot = {l: q for l, v in tot.items() if (q := _over(v, shin)) is not None}
            if not tot:
                return None
            lt = min(tot, key=lambda l: abs(tot[l] - 0.5))
            q = handicap_poisson(l0, p0, alvo, _acha(lambda x: _q(_soma(x), lt), tot[lt], 0.02, 25))
        else:
            q = total_poisson(l0, p0, alvo)
    if q is None:
        return None
    q = q if lado in ("home", "over") else 1 - q
    return (q, l0) if 0.01 < q < 0.99 else None


def _t95(v):
    """Valor crítico de 95% da t de Student com v graus de liberdade (aproximação boa para v >= 2)."""
    z = 1.959964
    return (z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2)
            + (3 * z**7 + 19 * z**5 + 17 * z**3 - 15 * z) / (384 * v**3))


def por_jogo(pares):
    """pares: [(jogo, clv)]. Apostas do mesmo jogo andam juntas, então cada jogo vale uma observação.
    Devolve (média entre jogos, margem de 95% ou None, número de jogos)."""
    g = {}
    for k, c in pares:
        g.setdefault(k, []).append(c)
    ms = [sum(v) / len(v) for v in g.values()]
    n = len(ms)
    if not n:
        return None, None, 0
    md = sum(ms) / n
    if n < 3:
        return md, None, n
    return md, _t95(n - 1) * (sum((x - md) ** 2 for x in ms) / (n - 1) / n) ** 0.5, n


def veredito(md, margem):
    return "poucos jogos" if margem is None else "vantagem" if md - margem > 0 else "contra" if md + margem < 0 else "inconclusivo"
