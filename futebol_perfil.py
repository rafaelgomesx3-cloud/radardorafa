"""Perfil de futebol da temporada (grátis): mando de campo, gols nos minutos finais, público e árbitro.

- Placar de cada jogo, mandante/visitante, minuto dos gols e público: scoreboard mensal da ESPN (todas as 20 ligas).
- Árbitro (faltas, cartões e gols por jogo): football-data.co.uk, que traz o árbitro nas ligas inglesas.
- Acréscimos: não há fonte grátis com o tempo de acréscimo por jogo; usamos os gols depois dos 75' (inclui acréscimos)
  como sinal de times que decidem no fim.
"""
import csv
import io
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import analista

ARQ = Path(__file__).resolve().parent / "dados" / "futebol_perfil.json"
_mem = {}


def _jogos(lg):
    """[(data, casa, fora, gc, gf, publico, [minutos gols casa], [minutos gols fora])] dos últimos ~7 meses."""
    agora = time.monotonic()
    if lg in _mem and agora - _mem[lg][0] < 12 * 3600:
        return _mem[lg][1]
    hoje = datetime.now(timezone.utc)
    ini = (hoje - timedelta(days=200)).replace(day=1)
    import base_stats
    if da_base := base_stats.perfil_fut(lg, ini):  # base própria, atualizada todo dia às ~6h: nenhuma consulta à ESPN (28/12/2026)
        _mem[lg] = (agora, da_base)
        return da_base
    try:
        disco = json.loads(ARQ.read_text(encoding="utf-8"))
    except Exception:
        disco = {}
    d = disco.get(lg)
    if d and datetime.fromisoformat(d["em"]) > datetime.now(timezone.utc) - timedelta(hours=12):
        _mem[lg] = (agora, d["jogos"])
        return d["jogos"]
    jogos, m = [], ini
    while m <= hoje:
        try:
            sb = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{lg}/scoreboard?dates={m:%Y%m}&limit=1000"))
            for e in sb.get("events", []):
                c = e["competitions"][0]
                if not c.get("status", {}).get("type", {}).get("completed"):
                    continue
                cs = {x["homeAway"]: x for x in c["competitors"]}
                ids = {cs["home"]["team"]["id"]: "c", cs["away"]["team"]["id"]: "f"}
                mins = {"c": [], "f": []}
                for det in c.get("details", []):
                    if det.get("scoringPlay") and not det.get("shootout"):
                        lado = ids.get((det.get("team") or {}).get("id"))
                        mm = re.match(r"(\d+)", (det.get("clock") or {}).get("displayValue") or "")
                        if lado and mm:
                            mins[lado].append(int(mm.group(1)))
                jogos.append((e["date"][:10], cs["home"]["team"]["displayName"], cs["away"]["team"]["displayName"],
                              int(cs["home"].get("score") or 0), int(cs["away"].get("score") or 0),
                              c.get("attendance") or 0, mins["c"], mins["f"]))
        except Exception:
            pass
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    if jogos:
        disco[lg] = {"em": hoje.isoformat(), "jogos": jogos}
        ARQ.parent.mkdir(exist_ok=True)
        ARQ.write_text(json.dumps(disco), encoding="utf-8")
    _mem[lg] = (agora, jogos)
    return jogos


def mando(lg, nome, lado):
    """Números do time NO MANDO do jogo de hoje (lado = 'casa'/'fora'): jogos, gols pró/contra por jogo,
    % dos gols (pró e contra) depois dos 75', público médio em casa."""
    jogos = _jogos(lg)
    times = {j[1] for j in jogos} | {j[2] for j in jogos}
    import contexto
    k = contexto.achar(nome, list(times)) or analista.casar(nome, list(times), 0.8)
    if not k:
        return None
    sel = [j for j in jogos if (j[1] if lado == "casa" else j[2]) == k]
    if len(sel) < 3:
        return None
    gp = sum(j[3] if lado == "casa" else j[4] for j in sel)
    gs = sum(j[4] if lado == "casa" else j[3] for j in sel)
    mp = [m for j in sel for m in (j[6] if lado == "casa" else j[7])]
    ms = [m for j in sel for m in (j[7] if lado == "casa" else j[6])]
    pub = [j[5] for j in jogos if j[1] == k and j[5]]
    # reação: jogos (neste mando) em que esteve perdendo -> quantos terminaram empatados ou virados
    atras, recup, viradas = 0, 0, 0
    for j in sel:
        meus, deles = (j[6], j[7]) if lado == "casa" else (j[7], j[6])
        seq = sorted([(m, 1) for m in meus] + [(m, -1) for m in deles])
        saldo, esteve = 0, False
        for _, v in seq:
            saldo += v
            esteve = esteve or saldo < 0
        if esteve:
            atras += 1
            fim = len(meus) - len(deles)
            recup += fim >= 0
            viradas += fim > 0
    todos = [j for j in jogos if k in (j[1], j[2])]
    return {"time": k, "jogos": len(sel), "pro": gp / len(sel), "contra": gs / len(sel),
            "tarde_pro": (sum(1 for m in mp if m >= 76) / len(mp)) if mp else None,
            "tarde_contra": (sum(1 for m in ms if m >= 76) / len(ms)) if ms else None,
            "publico": (sum(pub) / len(pub)) if pub else None,
            "atras": atras, "recuperou": recup, "viradas": viradas,
            # % de jogos (neste mando) com pelo menos 1 gol depois dos 70' (qualquer time) e com gol do próprio time
            "jogos_gol_70": sum(1 for j in sel if any(m >= 71 for m in j[6] + j[7])) / len(sel),
            "jogos_marcou_70": sum(1 for j in sel if any(m >= 71 for m in (j[6] if lado == "casa" else j[7]))) / len(sel),
            "geral_pro": sum((j[3] if j[1] == k else j[4]) for j in todos) / len(todos),
            "geral_contra": sum((j[4] if j[1] == k else j[3]) for j in todos) / len(todos)}


def reacao(lg, nome, lado):
    """(bom de reação?, texto): recupera pontos em >= 50% das vezes que sai atrás (mín. 4) neste mando."""
    m = mando(lg, nome, lado) if lg else None
    if not m or m["atras"] < 4:
        return False, ""
    return m["recuperou"] / m["atras"] >= 0.5, f"{m['time']} buscou {m['recuperou']} de {m['atras']} jogos em que saiu atrás ({'casa' if lado == 'casa' else 'fora'})"


# clubes tradicionais por país (pedido do usuário, 26/12/2026: "tem time que a camisa pesa"). Perdendo por 1 ou 2 no intervalo, com a mesma
# odd, marcam 65,8% x 63,2% esperados e sai mais gol; empatar ou virar, não (backtest/favorito_perdendo.py). Só apoia Over.
CAMISA = {("epl", "england", "efl", "fa_cup"): ["Manchester United", "Manchester City", "Liverpool", "Arsenal", "Chelsea", "Tottenham Hotspur", "Tottenham", "Man United", "Man Utd", "Man City"],
          ("spain",): ["Real Madrid", "Barcelona", "Atletico Madrid", "Atletico de Madrid"], ("germany",): ["Bayern Munich", "Bayern München", "Borussia Dortmund"],
          ("italy",): ["Juventus", "Milan", "Inter", "Internazionale", "Inter Milan", "Roma", "Napoli"], ("france",): ["Paris Saint-Germain", "Paris SG", "PSG", "Marseille", "Olympique Marseille", "Olympique de Marseille", "Lyon", "Olympique Lyonnais"],
          ("netherlands",): ["Ajax", "Ajax Amsterdam", "PSV", "PSV Eindhoven", "Feyenoord", "Feyenoord Rotterdam"], ("portugal",): ["Benfica", "Porto", "Sporting Lisbon", "Sporting CP"],
          ("turkey",): ["Galatasaray", "Fenerbahce", "Besiktas"], ("spl", "scotland"): ["Celtic", "Rangers", "Glasgow Rangers"], ("belgium",): ["Anderlecht", "Club Brugge"],
          ("greece",): ["Olympiacos", "Olympiakos", "Panathinaikos", "AEK Athens", "PAOK"]}

# Brasil, Argentina e México: incluídos a pedido do usuário (26/12/2026). Em 10.825 jogos o efeito NÃO apareceu (sai +1 gol: 75,7% x 75,4%
# esperados pela odd; backtest/camisa_americas.py): rever na análise de 04/01/2027.
CAMISA_AMERICAS = {("brazil", "conmebol"): ["Flamengo", "Flamengo RJ", "Corinthians", "Corinthians SP", "Palmeiras", "Palmeiras SP", "São Paulo", "Santos", "Santos SP", "Vasco", "Vasco da Gama",
                                            "Fluminense", "Fluminense RJ", "Botafogo", "Botafogo RJ", "Grêmio", "Internacional", "Internacional RS", "Cruzeiro", "Cruzeiro MG",
                                            "Atlético Mineiro", "Atlético MG"],
                   ("argentina", "conmebol"): ["Boca Juniors", "CA Boca Juniors", "River Plate", "CA River Plate", "Racing Club", "Racing Club Avellaneda", "Independiente", "CA Independiente",
                                               "Independiente Avellaneda", "San Lorenzo", "San Lorenzo de Almagro", "CA San Lorenzo"],
                   ("mexico",): ["América", "Club América", "América Mexico", "Guadalajara", "Guadalajara Chivas", "Chivas Guadalajara", "Chivas", "CD Guadalajara", "Cruz Azul", "Pumas",
                                 "Pumas UNAM", "UNAM Pumas", "UNAM"]}


def camisa(sport_key, nome):
    """O time é um clube tradicional? Procura só no país da liga (nas copas da UEFA, em todos): o Inter de Milão não é o Inter Miami."""
    import unicodedata
    sk = sport_key or ""
    limpo = lambda n: " ".join(t for t in unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower().replace(".", "").replace("-", " ").split()
                               if t not in ("fc", "ac", "as", "cf", "sk", "sc", "ssc", "afc", "rsc", "jk"))  # nome inteiro igual: Cercle não é Club Brugge
    return limpo(nome) in {limpo(n) for chaves, ns in (CAMISA if "uefa" in sk else {**CAMISA, **CAMISA_AMERICAS}).items() if "uefa" in sk or any(c in sk for c in chaves) for n in ns}


def metodo_btts(lg, casa, fora, h2h, nec):
    """Método Ambas Marcam.
    Passo 1 (obrigatório): mandante marcou em casa em mais da metade dos últimos 10 jogos em casa (mín. 5 jogos);
    visitante ofensivo fora (>= 1,2 gol/jogo) e que sofre na mesma proporção que faz (sofridos/feitos entre 0,7 e 1,4).
    + pelo menos um reforço: visitante é o melhor time (favorito na Pinnacle) | os dois precisam do resultado |
    algum time já classificado/eliminado (sem objetivo, elenco rodado e postura exposta)."""
    if not lg:
        return None
    jogos = _jogos(lg)
    import contexto
    times = list({j[1] for j in jogos} | {j[2] for j in jogos})
    kc = contexto.achar(casa, times) or analista.casar(casa, times, 0.8)
    kf = contexto.achar(fora, times) or analista.casar(fora, times, 0.8)
    if not kc or not kf:
        return None
    em_casa = sorted([j for j in jogos if j[1] == kc], key=lambda j: j[0])[-10:]
    fora_j = [j for j in jogos if j[2] == kf]
    if len(em_casa) < 5 or len(fora_j) < 4:
        return None
    marcou = sum(1 for j in em_casa if j[3] > 0)
    pro_f = sum(j[4] for j in fora_j) / len(fora_j)
    con_f = sum(j[3] for j in fora_j) / len(fora_j)
    p1_casa = marcou > len(em_casa) / 2
    p1_fora = pro_f >= 1.2 and pro_f > 0 and 0.7 <= con_f / pro_f <= 1.4
    reforcos = []
    if h2h.get("away") and h2h.get("home") and h2h["away"] < h2h["home"]:
        reforcos.append("visitante é o melhor time")
    if nec[0] and nec[1] and nec[0].get("precisa") and nec[1].get("precisa"):
        reforcos.append("os dois precisam do resultado")
    if any(n and n.get("sem_objetivo") for n in nec):
        reforcos.append("time sem objetivo (classificado/eliminado): postura mais exposta")
    txt = (f"{kc} marcou em {marcou} dos últimos {len(em_casa)} jogos em casa; {kf} fora: {pro_f:.2f} gols feitos x "
           f"{con_f:.2f} sofridos por jogo" + (f"; {'; '.join(reforcos)}" if reforcos else "; sem reforço de contexto"))
    return {"ok": bool(p1_casa and p1_fora and reforcos), "txt": txt}


def media_liga(lg):
    jogos = _jogos(lg)
    if not jogos:
        return None
    return {"casa": sum(j[3] for j in jogos) / len(jogos), "fora": sum(j[4] for j in jogos) / len(jogos),
            "tarde": (sum(1 for j in jogos for m in j[6] + j[7] if m >= 76) / max(1, sum(len(j[6]) + len(j[7]) for j in jogos))),
            "jogos_gol_70": sum(1 for j in jogos if any(m >= 71 for m in j[6] + j[7])) / len(jogos)}


def mando_txt(lg, nome, lado):
    m = mando(lg, nome, lado)
    if not m:
        return None
    t = (f"{m['time']} {'em casa' if lado == 'casa' else 'fora de casa'} ({m['jogos']} jogos): {m['pro']:.2f} gols feitos e "
         f"{m['contra']:.2f} sofridos por jogo (no geral {m['geral_pro']:.2f} x {m['geral_contra']:.2f})")
    if m["atras"]:
        t += f" | saiu atrás {m['atras']}x: buscou {m['recuperou']} (virou {m['viradas']})"
    t += f" | gol depois dos 70' em {m['jogos_gol_70']:.0%} dos jogos (marcou em {m['jogos_marcou_70']:.0%})"
    if m["tarde_pro"] is not None:
        t += f" | {m['tarde_pro']:.0%} dos gols feitos e {(m['tarde_contra'] or 0):.0%} dos sofridos depois dos 75' (com acréscimos)"
    if lado == "casa" and m["publico"]:
        t += f" | público médio em casa {m['publico']:,.0f}".replace(",", ".")
    return t


# ---------------------------------------------------------------- árbitro (football-data.co.uk: ligas inglesas)
_arb = {}


def arbitro_txt(fd, nome):
    """Perfil do árbitro na temporada: faltas, cartões e gols por jogo (football-data), comparado à média da liga."""
    if not fd or not nome:
        return None
    if fd not in _arb:
        hoje = datetime.now(timezone.utc)
        ano = hoje.year if hoje.month >= 7 else hoje.year - 1
        url = f"https://www.football-data.co.uk/mmz4281/{str(ano)[2:]}{str(ano + 1)[2:]}/{fd}.csv"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                linhas = list(csv.DictReader(io.StringIO(r.read().decode("utf-8-sig", "ignore"))))
        except Exception:
            linhas = []
        _arb[fd] = [x for x in linhas if x.get("Referee")]
    linhas = _arb[fd]
    if not linhas:
        return None
    sobren = nome.split()[-1].lower()
    dele = [x for x in linhas if x["Referee"].split()[-1].lower() == sobren]
    if len(dele) < 3:
        return None
    num = lambda xs, *cs: sum(float(x.get(c) or 0) for x in xs for c in cs) / len(xs)
    f, fl = num(dele, "HF", "AF"), num(linhas, "HF", "AF")
    c, cl = num(dele, "HY", "AY", "HR", "AR"), num(linhas, "HY", "AY", "HR", "AR")
    g, gl = num(dele, "FTHG", "FTAG"), num(linhas, "FTHG", "FTAG")
    estilo = "apita muito (jogo picado, mais paradas)" if f >= fl * 1.1 else "deixa o jogo correr" if f <= fl * 0.9 else "padrão"
    return (f"Árbitro {nome} ({len(dele)} jogos na temporada): {f:.1f} faltas, {c:.1f} cartões e {g:.2f} gols por jogo "
            f"(liga: {fl:.1f} / {cl:.1f} / {gl:.2f}) - {estilo}")


def arbitro_do_jogo(lg, evento_id):
    """Nome do árbitro principal pela ESPN (quando já divulgado)."""
    try:
        s = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/{lg}/summary?event={evento_id}"))
        for o in (s.get("gameInfo") or {}).get("officials", []) or []:
            pos = ((o.get("position") or {}).get("name") or o.get("position") or "").lower() if isinstance(o.get("position"), (dict, str)) else ""
            if "assist" in pos or "fourth" in pos or "var" in pos:
                continue
            return o.get("displayName") or o.get("fullName")
    except Exception:
        pass
    return None
