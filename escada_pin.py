"""Linha torta da Pinnacle no pré-jogo do futebol (ok do usuário, 02/01/2027: "pode programar, testar e publicar").
Visto em Al-Faisaly x Al Riyadh: -1.5 a 3,60/1,30 junto de -0.5 a 2,43 e -0.75 a 2,89, que pedem ~5,2 de odd justa. O alerta dizia +14% de valor; era -14%.
Cada linha de handicap e de gols é comparada com o que as OUTRAS linhas dela preveem (Poisson, clv.py): vale a mediana. Passou da folga, a linha sai da
referência, uma por vez, da pior para a menos ruim. Com menos de OUTRAS linhas para comparar, nada é tirado. Nenhuma consulta a mais."""
from statistics import median

import clv

OUTRAS = 2
FOLGA = .035        # diferença de chance; ver backtest/escada_pin.py


def _chances(linhas, a, b, justa):
    return {l: justa({a: d[a], b: d[b]})[a] for l, d in linhas.items() if d.get(a) and d.get(b)}


def _tortas(ps, ajustar, corte, folga, fixas=()):
    """{linha que contradiz as outras: chance que as que ficaram preveem para ela}. ajustar(linha, chance) = a distribuição que aquela linha sozinha pede, calculada uma vez só.
    fixas = só servem de comparação (o 1x2 no lugar do handicap de meio gol)."""
    if len(ps) <= OUTRAS:
        return {}
    dist, fora = {m: ajustar(m, q) for m, q in ps.items()}, {}
    preve = {(m, l): clv._q(dist[m], corte(l)) for m in ps for l in ps if m != l and l not in fixas}
    while True:
        dif = {}
        for l in ps:
            outras = [x for m in ps if m != l and m not in fora and (x := preve.get((m, l))) is not None]
            if l not in fixas and l not in fora and len(outras) >= OUTRAS:
                dif[l] = abs(median(outras) - ps[l])
        pior = max(dif, key=dif.get, default=None)
        if pior is None or dif[pior] <= folga:
            return {l: median(x for m in ps if m not in fora and (x := preve.get((m, l))) is not None) for l in fora}
        fora[pior] = None


def _soma_de(l, p):
    return clv._soma(clv._acha(lambda x: clv._q(clv._soma(x), l), p, .02, 25))


def _dif_de(l, p, gols):
    d = lambda s: clv._dif((gols + s) / 2, (gols - s) / 2)
    return d(clv._acha(lambda s: clv._q(d(s), -l), p, -gols + .05, gols - .05))


def tortas(pj, justa, folga=FOLGA):
    """{"totals": {linha: chance prevista do Over}, "spreads": {linha: a do mandante}} das que contradizem as vizinhas no jogo pj (formato de coletor.pinnacle)."""
    tot = _chances(pj.get("totals") or {}, "over", "under", justa)
    fora = {"totals": _tortas(tot, _soma_de, lambda l: l, folga), "spreads": {}}
    bons = {l: p for l, p in tot.items() if l not in fora["totals"]}
    gols = 2.6
    if bons:
        l0 = min(bons, key=lambda l: abs(bons[l] - .5))
        gols = clv._acha(lambda x: clv._q(clv._soma(x), l0), bons[l0], .02, 25)
    hcp, fixas = _chances(pj.get("spreads") or {}, "home", "away", justa), []
    h = {k: v for k, v in (pj.get("h2h") or {}).items() if v}
    if len(h) == 3:
        p = justa(h)
        for l, q in ((-.5, p["home"]), (.5, 1 - p["away"])):
            if l not in hcp:
                hcp[l] = q
                fixas.append(l)
    fora["spreads"] = _tortas(hcp, lambda l, p: _dif_de(l, p, gols), lambda l: -l, folga, fixas)
    return fora


def limpar(pj, justa, folga=FOLGA):
    """(o jogo sem as linhas tortas, {mercado: linhas tiradas}). Não muda o pj recebido: a cópia dele serve a outras contas.
    "_prevista" guarda a chance que as outras linhas dão às tiradas: serve só para a devolução das linhas de quarto e inteiras vizinhas (coletor._fator_ev). Sem isso
    o corte do Al-Faisaly -1.5 levava junto o Al Riyadh +0.75, que tinha valor de verdade (ok do usuário, 02/01/2027: "faça hj")."""
    fora = {m: ls for m, ls in tortas(pj, justa, folga).items() if ls}
    return ({**pj, **{m: {l: d for l, d in pj[m].items() if l not in ls} for m, ls in fora.items()}, "_prevista": fora} if fora else pj), {m: list(ls) for m, ls in fora.items()}
