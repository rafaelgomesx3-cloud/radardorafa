"""Tênis (ATP, WTA e Challenger): pré-jogo e ao vivo, planilhas próprias (fora do teste de 10 dias do futebol/basquete).

Modelo adaptado de gmalbert/tennis-predictions (GPL-3.0, só a lógica; código próprio, sem dependências):
- Elo por superfície (metade geral, metade da superfície), K decrescente pelo nº de jogos, peso pelo nível do torneio;
- saque x devolução: pontos de saque ganhos do sacador contra pontos de devolução ganhos do adversário,
  ajustados pela força dos adversários e puxados para a média do nível quando a amostra é pequena;
- motor de placar exato (game, tie-break, set, melhor de 3/5) -> vitória, total de games, handicap de games, placar em sets;
- fadiga (minutos e sets nos últimos 7/14 dias), forma (5/10 jogos), confronto direto (peso secundário), estilo de jogo.
Mercado manda: com Pinnacle, prob = 75% Pinnacle (Shin) + 25% modelo; sem Pinnacle só "desajustada" (EV alto e amostra boa).
Dados: TennisMyLife (stats.tennismylife.org/data, arquivos CSV). Odds: Pinnacle (preço justo) e Kambi/Unibet (onde apostar).
Resultados: TennisMyLife (torneios em andamento) e ESPN.

Uso: python tenis.py --pre [--alertar]      busca pré-jogo
     python tenis.py --liquidar              confere resultados
     python tenis.py --jogador "Nome"        mostra o perfil do jogador (teste)
     python tenis.py --aovivo MIN            monitor ao vivo sozinho (o aovivo.py chama checar_aovivo)
"""
import csv
import io
import json
import math
import re
import sys
import time
import unicodedata
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import agenda
import bot
import coletor
import espn

RAIZ = bot.RAIZ
DADOS = RAIZ / "dados"
PLAN = DADOS / "planilha_tenis.json"
PLAN_AV = DADOS / "planilha_tenis_aovivo.json"
PRE = DADOS / "tenis_pre.json"          # preço justo pré-jogo (o ao vivo calibra o modelo por ele)
AVISADOS = DADOS / "tenis_avisados.json"
CACHE = RAIZ / ".cache_tenis"            # CSVs do TennisMyLife (não vão para o repositório)
TML = "https://stats.tennismylife.org/data/"
UA = {"User-Agent": "Mozilla/5.0 (radar pessoal; uso não comercial)"}
TZ_BR = timezone(timedelta(hours=-3))

NIVEL_K = {"G": 1.1, "M": 1.0, "F": 1.0, "A": 1.0, "P": 1.0, "PM": 1.0, "I": 0.95, "D": 0.8, "C": 0.9, "O": 0.85}
PRIOR = {"atp": (0.635, 0.365), "wta": (0.565, 0.435), "chall": (0.62, 0.38)}  # pontos de saque/devolução médios
ROUND_DIA = {"Q1": -3, "Q2": -2, "Q3": -1, "R128": 1, "R64": 2, "R32": 3, "R16": 4, "QF": 5, "SF": 6, "F": 7, "RR": 3, "BR": 6}


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", s.replace("-", " ")).split()


def chave(nome):
    t = _norm(nome)
    return " ".join(t)


# ------------------------------------------------------------------ dados (TennisMyLife)
def _baixar(nome, horas=10):
    CACHE.mkdir(exist_ok=True)
    arq = CACHE / nome
    if arq.exists() and time.time() - arq.stat().st_mtime < horas * 3600:
        return arq.read_text(encoding="utf-8", errors="replace")
    try:
        with urllib.request.urlopen(urllib.request.Request(TML + nome, headers=UA), timeout=60) as r:
            txt = r.read().decode("utf-8", errors="replace")
        arq.write_text(txt, encoding="utf-8")
        return txt
    except Exception as e:
        print(f"tenis: sem {nome} ({e})", flush=True)
        return arq.read_text(encoding="utf-8", errors="replace") if arq.exists() else ""


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def jogos_historicos():
    """Partidas dos 2 últimos anos + torneios em andamento, em ordem cronológica (data aproximada pela rodada)."""
    ano = datetime.now(timezone.utc).year
    arqs = []
    for y in (ano - 1, ano):
        arqs += [(f"{y}.csv", "atp"), (f"{y}_challenger.csv", "chall"), (f"{y}_wta.csv", "wta")]
    arqs += [("ongoing_tourneys.csv", "atp"), ("challenger_ongoing_tourneys.csv", "chall"), ("wta_ongoing_tourneys.csv", "wta")]
    vistos, out = set(), []
    for nome, circ in arqs:
        txt = _baixar(nome)
        for r in csv.DictReader(io.StringIO(txt)):
            sc = r.get("score") or ""
            if not r.get("winner_name") or not r.get("loser_name") or "W/O" in sc.upper() or not sc.strip():
                continue
            k = (r.get("tourney_id"), r.get("match_num"), r.get("winner_id"), r.get("loser_id"))
            if k in vistos:
                continue
            vistos.add(k)
            try:
                d0 = datetime.strptime(r["tourney_date"][:8], "%Y%m%d")
            except (KeyError, ValueError):
                continue
            rd = r.get("round", "")
            dias = ROUND_DIA.get(rd, 3) * (2 if r.get("tourney_level") == "G" and rd not in ("Q1", "Q2", "Q3") else 1)
            sup = {"Carpet": "Hard"}.get(r.get("surface"), r.get("surface") or "Hard")
            out.append({"data": d0 + timedelta(days=dias), "ordem": (ROUND_DIA.get(rd, 3), _int(r.get("match_num")) or 0),
                        "circ": circ, "torneio": r.get("tourney_name", ""), "nivel": r.get("tourney_level", ""),
                        "sup": sup, "indoor": r.get("indoor") == "I", "rodada": rd, "bo": _int(r.get("best_of")) or 3,
                        "v": r["winner_name"], "p": r["loser_name"], "v_rank": _int(r.get("winner_rank")), "p_rank": _int(r.get("loser_rank")),
                        "placar": sc, "min": _int(r.get("minutes")), "ret": "RET" in sc.upper() or "DEF" in sc.upper(),
                        "v_st": [_int(r.get("w_" + c)) for c in ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced")],
                        "p_st": [_int(r.get("l_" + c)) for c in ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced")]})
    out.sort(key=lambda m: (m["data"], m["ordem"]))
    return out


def _sets(placar):
    """[(games vencedor, games perdedor, tiebreak?)] a partir de '7-6(4) 3-6 6-2'."""
    return [(int(a), int(b), "(" in t or (int(a) == 7 and int(b) == 6) or (int(a) == 6 and int(b) == 7))
            for t in placar.split() for a, b in [re.match(r"(\d+)-(\d+)", t).groups()] if re.match(r"(\d+)-(\d+)", t)]


class Base:
    """Elo por superfície e perfil de cada jogador (calculado uma vez por execução)."""

    def __init__(self, jogos=None):
        self.jogos = jogos if jogos is not None else jogos_historicos()
        self.elo = defaultdict(lambda: {"Geral": None, "Hard": None, "Clay": None, "Grass": None})
        self.n = defaultdict(lambda: defaultdict(int))
        self.hist = defaultdict(list)  # jogador -> partidas (do ponto de vista dele)
        self.nome = {}
        self._calcular()

    @staticmethod
    def _inicial(rank):
        return 1500.0 if not rank else max(1300.0, 1820.0 - 75.0 * math.log(max(rank, 1)))

    def _calcular(self):
        for m in self.jogos:
            v, p = chave(m["v"]), chave(m["p"])
            self.nome[v], self.nome[p] = m["v"], m["p"]
            for sup in ("Geral", m["sup"]):
                ev = self.elo[v][sup] if self.elo[v][sup] is not None else (self.elo[v]["Geral"] or self._inicial(m["v_rank"]))
                ep = self.elo[p][sup] if self.elo[p][sup] is not None else (self.elo[p]["Geral"] or self._inicial(m["p_rank"]))
                esp = 1 / (1 + 10 ** ((ep - ev) / 400))
                f = NIVEL_K.get(m["nivel"], 0.85) * (0.5 if m["ret"] else 1.0)
                self.elo[v][sup] = ev + 250 / (self.n[v][sup] + 5) ** 0.4 * f * (1 - esp)
                self.elo[p][sup] = ep - 250 / (self.n[p][sup] + 5) ** 0.4 * f * (1 - esp)
                self.n[v][sup] += 1
                self.n[p][sup] += 1
            ev_g, ep_g = self.elo[v]["Geral"], self.elo[p]["Geral"]
            for eu, ele, ganhou, st, st_op, rank_op, elo_op in ((v, p, True, m["v_st"], m["p_st"], m["p_rank"], ep_g),
                                                                (p, v, False, m["p_st"], m["v_st"], m["v_rank"], ev_g)):
                self.hist[eu].append({**{k: m[k] for k in ("data", "circ", "torneio", "nivel", "sup", "indoor", "rodada", "bo", "placar", "min", "ret")},
                                      "op": ele, "ganhou": ganhou, "st": st, "st_op": st_op, "elo_op": elo_op, "rank_op": rank_op})

    def achar(self, nome):
        """Casa o nome da casa de apostas com o do banco (nome completo, ou sobrenome + inicial)."""
        k = chave(nome)
        if k in self.hist:
            return k
        t = k.split()
        if not t:
            return None
        def bate(c):  # mesmo sobrenome e 1º nome igual (ou abreviado: "J" / "Jan" de "Jannik")
            u = c.split()
            if u[-1] != t[-1] and not (len(t) > 2 and " ".join(u[-2:]) == " ".join(t[-2:])):
                return False
            a, b = u[0], t[0]
            return a == b or (len(b) == 1 and a[0] == b) or (len(a) == 1 and b[0] == a) or (min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)))
        cand = [c for c in self.hist if bate(c)]
        if len(cand) == 1:
            return cand[0]
        cand = [c for c in self.hist if len(t) >= 2 and set(t) == set(c.split())]  # nome invertido ("Sinner Jannik")
        return cand[0] if len(cand) == 1 else None

    def elo_sup(self, j, sup):
        e = self.elo[j]
        g = e["Geral"] or 1500.0
        s = e.get(sup)
        if s is None:
            return g
        w = min(1.0, self.n[j][sup] / 20) * 0.5  # superfície pesa até 50% (com 20+ jogos nela)
        return (1 - w) * g + w * s

    def perfil(self, j, sup, agora=None):
        """Saque, devolução, hold/break, fadiga, forma, estilo (últimos 12 meses; superfície pesa o dobro)."""
        agora = agora or datetime.now(timezone.utc).replace(tzinfo=None)
        hs = [h for h in self.hist.get(j, []) if (agora - h["data"]).days <= 365 and h["data"] <= agora + timedelta(days=1)]
        circ = (hs[-1]["circ"] if hs else "atp")
        pr_s, pr_r = PRIOR.get(circ, PRIOR["atp"])
        tot = defaultdict(float)
        for h in hs:
            st, so = h["st"], h["st_op"]
            if not st[2] or not so[2] or None in (st[4], st[5], so[4], so[5]):
                continue
            w = (2.0 if h["sup"] == sup else 1.0) * (1.0 if (agora - h["data"]).days <= 180 else 0.6)
            aj = ((h["elo_op"] or 1600) - 1600) / 100 * 0.01  # adversário forte: vale mais ganhar ponto
            tot["svpt"] += w * st[2]
            tot["sw"] += w * (st[4] + st[5] + aj * st[2])
            tot["rpt"] += w * so[2]
            tot["rw"] += w * (so[2] - so[4] - so[5] + aj * so[2])
            tot["1in"] += w * (st[3] or 0)
            tot["1w"] += w * st[4]
            tot["2w"] += w * st[5]
            tot["ace"] += w * (st[0] or 0)
            tot["df"] += w * (st[1] or 0)
            tot["sg"] += w * (st[6] or 0)
            tot["bpf"] += w * (st[8] or 0)
            tot["bps"] += w * (st[7] or 0)
            tot["sg_op"] += w * (so[6] or 0)
            tot["bpf_op"] += w * (so[8] or 0)
            tot["bps_op"] += w * (so[7] or 0)
            tot["pts_reais"] += st[2]
        n_pts = tot["pts_reais"]
        peso = n_pts / (n_pts + 300)
        spw = peso * (tot["sw"] / tot["svpt"]) + (1 - peso) * pr_s if tot["svpt"] else pr_s
        rpw = peso * (tot["rw"] / tot["rpt"]) + (1 - peso) * pr_r if tot["rpt"] else pr_r
        div = lambda a, b: a / b if b else None
        p = {"jogador": self.nome.get(j, j), "circ": circ, "spw": min(.85, max(.4, spw)), "rpw": min(.6, max(.15, rpw)),
             "amostra_pts": int(n_pts), "jogos_12m": len(hs),
             "primeiro_saque": div(tot["1in"], tot["svpt"]), "pts_1o": div(tot["1w"], tot["1in"]),
             "pts_2o": div(tot["2w"], tot["svpt"] - tot["1in"]), "ace": div(tot["ace"], tot["svpt"]), "df": div(tot["df"], tot["svpt"]),
             "hold": div(tot["sg"] - (tot["bpf"] - tot["bps"]), tot["sg"]), "break": div(tot["bpf_op"] - tot["bps_op"], tot["sg_op"]),
             "bp_salvos": div(tot["bps"], tot["bpf"]), "bp_convertidos": div(tot["bpf_op"] - tot["bps_op"], tot["bpf_op"]),
             "elo": round(self.elo_sup(j, sup)), "elo_geral": round(self.elo[j]["Geral"] or 1500), "jogos_sup": self.n[j][sup]}
        # fadiga
        f7 = [h for h in hs if 0 <= (agora - h["data"]).days <= 7]
        f14 = [h for h in hs if 0 <= (agora - h["data"]).days <= 14]
        est = lambda h: h["min"] or 38 * len(_sets(h["placar"]))
        p["min_7d"], p["min_14d"] = sum(est(h) for h in f7), sum(est(h) for h in f14)
        p["jogos_7d"], p["sets_7d"] = len(f7), sum(len(_sets(h["placar"])) for h in f7)
        p["tiebreaks_7d"] = sum(t for h in f7 for *_, t in _sets(h["placar"]))
        p["fadiga"] = max(0.0, min(1.0, (p["min_7d"] - 180) / 300))
        # forma
        u5, u10 = hs[-5:], hs[-10:]
        p["forma5"] = f"{sum(h['ganhou'] for h in u5)}-{sum(not h['ganhou'] for h in u5)}"
        p["forma10"] = f"{sum(h['ganhou'] for h in u10)}-{sum(not h['ganhou'] for h in u10)}"
        p["elo_adv5"] = round(sum(h["elo_op"] or 1500 for h in u5) / len(u5)) if u5 else None
        w5, w10 = (sum(h["ganhou"] for h in u5) / len(u5) if u5 else 0), (sum(h["ganhou"] for h in u10) / len(u10) if u10 else 0)
        p["tendencia"] = "subindo" if w5 - w10 >= 0.15 else "caindo" if w10 - w5 >= 0.15 else "estável"
        hsup = [h for h in self.hist.get(j, []) if h["sup"] == sup and (agora - h["data"]).days <= 730]
        p["vit_sup_24m"] = f"{sum(h['ganhou'] for h in hsup)}-{sum(not h['ganhou'] for h in hsup)}"
        p["estilo"] = estilo(p)
        return p

    def h2h(self, a, b, sup):
        hs = [h for h in self.hist.get(a, []) if h["op"] == b]
        s = [h for h in hs if h["sup"] == sup]
        return {"geral": f"{sum(h['ganhou'] for h in hs)}-{sum(not h['ganhou'] for h in hs)}",
                "superficie": f"{sum(h['ganhou'] for h in s)}-{sum(not h['ganhou'] for h in s)}",
                "ultimo": (hs[-1]["data"].strftime("%m/%Y") + (" V" if hs[-1]["ganhou"] else " D")) if hs else ""}


def estilo(p):
    """Estilo aproximado pelos números (ace, pontos com 1º saque, devolução)."""
    wta = p["circ"] == "wta"
    ace, w1, rpw = p.get("ace") or 0, p.get("pts_1o") or 0, p["rpw"]
    if ace >= (0.07 if wta else 0.12) and w1 >= (0.70 if wta else 0.76):
        return "Sacador"
    if rpw >= (0.47 if wta else 0.41) and ace < (0.03 if wta else 0.06):
        return "Contra-atacador"
    if p["spw"] >= (0.60 if wta else 0.67) and rpw >= (0.45 if wta else 0.39):
        return "Completo"
    return "Fundo agressivo"


# ------------------------------------------------------------------ motor de placar exato
def p_game(p, a=0, b=0):
    """Chance do sacador vencer o game a partir de a x b pontos (0,1,2,3 = 0,15,30,40; empate em 40 = deuce)."""
    q = 1 - p
    deuce = p * p / (p * p + q * q)
    @lru_cache(None)
    def f(x, y):
        if x >= 4 and x - y >= 2:
            return 1.0
        if y >= 4 and y - x >= 2:
            return 0.0
        if x >= 3 and y >= 3:
            return deuce if x == y else (p + q * deuce if x > y else p * deuce)
        return p * f(x + 1, y) + q * f(x, y + 1)
    return f(a, b)


def tb_primeiro(saca_agora, k):
    """Quem sacou o 1º ponto do tie-break, sabendo quem saca o ponto k (0 = 1º ponto)."""
    return saca_agora if ((k + 1) // 2) % 2 == 0 else not saca_agora


def p_tiebreak(pa, pb, a=0, b=0, alvo=7, a_saca_primeiro=True):
    """Chance de A vencer o tie-break (pa/pb = pontos de saque ganhos de A/B). a x b pontos já jogados."""
    def saca_a(k):  # ponto k (0 = 1º): saque alterna 1, 2, 2, 2...
        primeiro = ((k + 1) // 2) % 2 == 0
        return primeiro if a_saca_primeiro else not primeiro
    @lru_cache(None)
    def f(x, y):
        if x >= alvo and x - y >= 2:
            return 1.0
        if y >= alvo and y - x >= 2:
            return 0.0
        k = x + y
        if x >= alvo - 1 and y >= alvo - 1 and x == y and k % 2 == 0:
            s1, s2 = saca_a(k), saca_a(k + 1)
            g = lambda s: pa if s else 1 - pb
            ga, gb = g(s1) * g(s2), (1 - g(s1)) * (1 - g(s2))
            return ga / (ga + gb) if ga + gb else 0.5
        w = pa if saca_a(k) else 1 - pb
        return w * f(x + 1, y) + (1 - w) * f(x, y + 1)
    return f(a, b)


@lru_cache(maxsize=20000)
def dist_set(pa, pb, ga=0, gb=0, a_saca=True, ponto=None, super_tb=False):
    """Distribuição do placar final do set {(ga, gb): prob}. a_saca = A saca o game atual.
    ponto = (pontos A, pontos B) no game/tie-break atual. super_tb = set decidido em match tie-break de 10."""
    ha, hb = p_game(pa), p_game(pb)
    out = defaultdict(float)
    if super_tb:
        x, y = ponto or (0, 0)
        w = p_tiebreak(pa, pb, x, y, 10, tb_primeiro(a_saca, x + y))
        out[(1, 0)] += w
        out[(0, 1)] += 1 - w
        return dict(out)

    def rec(x, y, saca_a, pr, pt):
        if pr < 1e-9:
            return
        if (x >= 6 and x - y >= 2) or x == 7:
            out[(x, y)] += pr
            return
        if (y >= 6 and y - x >= 2) or y == 7:
            out[(x, y)] += pr
            return
        if x == 6 and y == 6:
            w = p_tiebreak(pa, pb, pt[0], pt[1], 7, tb_primeiro(saca_a, sum(pt))) if pt else p_tiebreak(pa, pb, 0, 0, 7, saca_a)
            out[(7, 6)] += pr * w
            out[(6, 7)] += pr * (1 - w)
            return
        if saca_a:
            w = p_game(pa, *pt) if pt else ha
        else:
            w = 1 - (p_game(pb, pt[1], pt[0]) if pt else hb)
        rec(x + 1, y, not saca_a, pr * w, None)
        rec(x, y + 1, not saca_a, pr * (1 - w), None)
    rec(ga, gb, a_saca, 1.0, ponto)
    return dict(out)


def dist_partida(pa, pb, bo=3, sa=0, sb=0, ga=0, gb=0, a_saca=True, ponto=None, games_feitos=(0, 0), super_tb=False):
    """Distribuição final {(sets A, sets B, games A, games B): prob} a partir de qualquer placar.
    super_tb = o set decisivo é um match tie-break (formato de alguns torneios menores)."""
    alvo = bo // 2 + 1
    out = defaultdict(float)

    def rec(sa, sb, a_saca, tga, tgb, pr, ga=0, gb=0, ponto=None):
        if pr < 1e-9:
            return
        if sa == alvo or sb == alvo:
            out[(sa, sb, tga, tgb)] += pr
            return
        decisivo_stb = super_tb and sa == sb == alvo - 1
        for (x, y), q in dist_set(pa, pb, ga, gb, a_saca, ponto, decisivo_stb).items():
            # quem recebeu o último game saca o 1º do set seguinte (tie-break conta como 1 game: saca quem recebeu primeiro nele)
            k = (x + y) - (ga + gb) if not decisivo_stb else 1
            prox = a_saca if k % 2 == 0 else not a_saca
            rec(sa + (x > y), sb + (y > x), prox, tga + x, tgb + y, pr * q)
    rec(sa, sb, a_saca, games_feitos[0], games_feitos[1], 1.0, ga, gb, ponto)
    return dict(out)


def resumo_dist(d):
    """Vitória de A, total de games e saldo de games a partir da distribuição."""
    vit = sum(q for (sa, sb, *_), q in d.items() if sa > sb)
    tot, sal, sets = defaultdict(float), defaultdict(float), defaultdict(float)
    for (sa, sb, ga, gb), q in d.items():
        tot[ga + gb] += q
        sal[ga - gb] += q
        sets[f"{sa}-{sb}"] += q
    return {"vit": vit, "total": dict(tot), "saldo": dict(sal), "sets": dict(sets),
            "media_games": sum(k * q for k, q in tot.items())}


def calibrar(pa, pb, bo, alvo_vit=None, alvo_total=None):
    """Ajusta o saque dos dois para bater com o mercado: d = vantagem (vitória), s = nível de saque comum (total de games)."""
    d = s = 0.0
    for _ in range(3):
        if alvo_vit is not None:
            lo, hi = -0.2, 0.2
            for _ in range(30):
                m = (lo + hi) / 2
                v = resumo_dist(dist_partida(_cl(pa + m + s), _cl(pb - m + s), bo))["vit"]
                lo, hi = (m, hi) if v < alvo_vit else (lo, m)
            d = (lo + hi) / 2
        if alvo_total is None:
            break
        linha, p_over = alvo_total
        lo, hi = -0.12, 0.12
        for _ in range(25):
            m = (lo + hi) / 2
            r = resumo_dist(dist_partida(_cl(pa + d + m), _cl(pb - d + m), bo))
            po = sum(q for k, q in r["total"].items() if k > linha)
            lo, hi = (m, hi) if po < p_over else (lo, m)
        s = (lo + hi) / 2
    return _cl(pa + d + s), _cl(pb - d + s)


def _cl(x):
    return min(0.92, max(0.30, x))


def p_saque(pa_perf, pb_perf, circ):
    """Ponto de saque de A contra B: metade saque de A, metade (1 - devolução de B); fadiga tira até 1,8 p.p."""
    pr_s, pr_r = PRIOR.get(circ, PRIOR["atp"])
    pa = 0.5 * pa_perf["spw"] + 0.5 * (1 - pb_perf["rpw"]) - 0.018 * pa_perf["fadiga"]
    pb = 0.5 * pb_perf["spw"] + 0.5 * (1 - pa_perf["rpw"]) - 0.018 * pb_perf["fadiga"]
    return _cl(pa), _cl(pb)


# ------------------------------------------------------------------ análise de uma partida
def superficie(texto):
    t = (texto or "").lower()
    if any(x in t for x in ("clay", "saibro", "terre", "roland", "rome", "madrid", "monte", "barcelona", "buenos", "rio de")):
        return "Clay"
    if any(x in t for x in ("grass", "grama", "wimbledon", "halle", "queen", "s-hertogenbosch", "eastbourne", "mallorca", "stuttgart")):
        return "Grass"
    return "Hard"


def analisar(base, casa, fora, torneio, bo=3, agora=None):
    """Modelo completo para A (casa) x B (fora). None se algum jogador não estiver no banco."""
    a, b = base.achar(casa), base.achar(fora)
    if not a or not b:
        return None
    sup = superficie(torneio)
    pa_, pb_ = base.perfil(a, sup, agora), base.perfil(b, sup, agora)
    circ = "wta" if "wta" in (pa_["circ"], pb_["circ"]) or "women" in torneio.lower() else pa_["circ"]
    ps_a, ps_b = p_saque(pa_, pb_, circ)
    r_pt = resumo_dist(dist_partida(ps_a, ps_b, bo))
    elo_a = 1 / (1 + 10 ** (0.8 * (pb_["elo"] - pa_["elo"]) / 400))  # 0,8: backtest jun-dez/2026 (Elo cru exagera a confiança)
    modelo = 0.5 * elo_a + 0.5 * r_pt["vit"]
    return {"a": pa_, "b": pb_, "sup": sup, "circ": circ, "bo": bo, "ps": (ps_a, ps_b), "p_elo": elo_a, "p_pontos": r_pt["vit"],
            "p_modelo": modelo, "media_games": r_pt["media_games"], "h2h": base.h2h(a, b, sup),
            "amostra_ok": min(pa_["amostra_pts"], pb_["amostra_pts"]) >= 400}


# Torneios cobertos (pedido do usuário, 27/12/2026): Grand Slams, ATP 1000, WTA 1000, ATP Finals e WTA Finals; só a chave principal de simples.
SLAMS = r"\b(australian open|french open|roland garros|wimbledon|us open)\b"
DOS_DOIS = r"indian wells|miami|madrid|rome|italian open|internazionali|canad(a|ian)|toronto|montreal|national bank open|cincinnati"
MIL = {"atp": rf"\b({DOS_DOIS}|monte ?carlo|shanghai|paris)\b", "wta": rf"\b({DOS_DOIS}|doha|qatar|dubai|beijing|china open|wuhan)\b"}
FORA = r"\b(itf|utr|exhibition|juniors?|boys|girls|doubles|legends|challenger|125|qual\w*|next gen|wheelchair|bets|special\w*)\b"


def coberto(torneio):
    """Torneio da lista do usuário? Serve para os nomes da Unibet ("Grand Slam · US Open Women") e da Pinnacle ("WTA Australian Open")."""
    t = unicodedata.normalize("NFKD", torneio).encode("ascii", "ignore").decode().lower().replace("-", " ").replace("roland garros", "french open")
    if re.search(FORA, t):
        return False
    if re.search(SLAMS, t):
        return True
    circ = "wta" if re.search(r"\b(wta|women\w*)\b", t) else "atp" if re.search(r"\batp\b", t) else None
    return bool(circ and (re.search(MIL[circ], t) or re.search(r"\b(atp|wta|tour) finals\b", t)))


def fora_do_banco(torneio):
    """Torneio que o radar não acompanha."""
    return not coberto(torneio)


def faixa(p):
    """Faixas do prompt de análise (probabilidade de acerto)."""
    return ("🟢 Elite" if p >= .70 else "🟢 Forte" if p >= .65 else "🟡 Boa" if p >= .60 else "🟠 Marginal" if p >= .55 else "⚪ Abaixo de 55% (valor pelo preço)")


# ------------------------------------------------------------------ odds
def pinnacle_tenis():
    """Jogos de tênis da Pinnacle (moneyline + handicap e total de games), por liga com jogos."""
    jogos = []
    try:
        ligas = coletor._json(f"{coletor.PIN}/sports/33/leagues?all=false")
    except Exception as e:
        print(f"tenis pinnacle: {e}", flush=True)
        return jogos
    for lg in ligas:
        if not lg.get("matchupCount") or not coberto(lg.get("name", "")):
            continue
        try:
            for j in coletor.pinnacle(lg["id"]).values():
                jogos.append({**j, "liga": lg["name"]})
        except Exception as e:
            print(f"tenis pinnacle {lg.get('name')}: {e}", flush=True)
    return jogos


def kambi_tenis(ao_vivo=False):
    try:
        d = coletor._json(f"{coletor.KAMBI}/listView/tennis.json?lang=en_GB&market=GB&useCombined=true")
    except Exception as e:
        print(f"tenis kambi: {e}", flush=True)
        coletor.RITMO["falha"] = True
        return []
    if ao_vivo:
        agenda.anotar_tenis([(e["event"].get("state"), e["event"]["start"]) for e in d.get("events", []) if " / " not in e["event"].get("name", "") and e["event"].get("homeName")
                             and not fora_do_banco(" · ".join(p.get("englishName", "") for p in e["event"].get("path", [])[1:]))])
    out = []
    for e in d.get("events", []):
        ev = e["event"]
        if (ev.get("state") == "STARTED") != ao_vivo or " / " in ev.get("name", "") or not ev.get("homeName") or not ev.get("awayName"):  # duplas e apostas de campeão fora
            continue
        path = [p.get("englishName", "") for p in ev.get("path", [])]
        ev["torneio"] = " · ".join(path[1:])
        ev["_live"] = e.get("liveData")
        ev["_bo"] = [b for b in e.get("betOffers", [])]
        out.append(ev)
    return out


def kambi_mercados(ev):
    """{h2h: {casa: odd, fora: odd}, totals: {linha: {Over, Under}}, spreads: {linha casa: {home, away}}} (games)."""
    d = coletor._json(f"{coletor.KAMBI}/betoffer/event/{ev['id']}.json?lang=en_GB&market=GB")
    casa, fora = ev["homeName"], ev["awayName"]
    out = {"h2h": {}, "totals": {}, "spreads": {}}
    for b in d.get("betOffers", []):
        rot = b.get("criterion", {}).get("englishLabel") or b.get("criterion", {}).get("label", "")
        if b.get("suspended"):
            continue
        res = [o for o in b.get("outcomes", []) if o.get("status", "OPEN") == "OPEN" and o.get("odds")]
        if rot == "Match Odds":
            m = {"OT_ONE": casa, "OT_TWO": fora}
            out["h2h"] = {m[o["type"]]: o["odds"] / 1000 for o in res if o.get("type") in m}
        elif rot in ("Total Games", "Total Games - Match", "Total games"):
            for o in res:
                if o.get("type") in ("OT_OVER", "OT_UNDER") and o.get("line") is not None:
                    out["totals"].setdefault(o["line"] / 1000, {})["Over" if o["type"] == "OT_OVER" else "Under"] = o["odds"] / 1000
        elif "handicap" in rot.lower() and "game" in rot.lower() and "set" not in rot.lower():
            um = next((o for o in res if o.get("type") == "OT_ONE" and o.get("line") is not None), None)
            dois = next((o for o in res if o.get("type") == "OT_TWO"), None)
            if um and dois:
                out["spreads"][um["line"] / 1000] = {"home": um["odds"] / 1000, "away": dois["odds"] / 1000}
    return out


def _shin2(x, y):
    """Probabilidades sem margem (Shin) de um mercado de 2 lados -> [p1, p2]."""
    r = coletor._shin({"a": x, "b": y})
    return [r["a"], r["b"]]


def _mesmo(a, b):
    ta, tb = _norm(a), _norm(b)
    if not (ta and tb and ta[-1] == tb[-1]):
        return False
    x, y = ta[0], tb[0]
    return x == y or (min(len(x), len(y)) == 1 and x[0] == y[0]) or (min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x)))


def casar_pinnacle(pin, casa, fora, inicio):
    t0 = datetime.fromisoformat(inicio.replace("Z", "+00:00"))
    for j in pin:
        try:
            dt = abs((datetime.fromisoformat(j["inicio"].replace("Z", "+00:00")) - t0).total_seconds())
        except Exception:
            continue
        if dt > 6 * 3600:
            continue
        if _mesmo(j["casa"], casa) and _mesmo(j["fora"], fora):
            return j, False
        if _mesmo(j["casa"], fora) and _mesmo(j["fora"], casa):
            return j, True
    return None, False


# ------------------------------------------------------------------ pré-jogo
def _ler(arq, padrao):
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except Exception:
        return padrao


def _salvar(arq, dados):
    arq.parent.mkdir(exist_ok=True)
    arq.write_text(json.dumps(dados, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def _stake(cfg, ev, odd, teto):
    return round(cfg["banca"] * min(ev / (odd - 1) * cfg["fracao_kelly"], teto), 2)


def buscar_pre(cfg, base=None, so_hoje=True):
    """Value bets de tênis: Kambi contra preço justo (Pinnacle + modelo). Uma linha por posição (a de maior EV)."""
    hoje = datetime.now(TZ_BR).date()
    limite = hoje + timedelta(days=0 if datetime.now(TZ_BR).hour < 18 else 1)
    evs = [ev for ev in kambi_tenis() if not fora_do_banco(ev["torneio"])
           and not (so_hoje and datetime.fromisoformat(ev["start"].replace("Z", "+00:00")).astimezone(TZ_BR).date() > limite)]
    if not evs:  # fora de temporada: sem jogo que o banco avalie, a Pinnacle (~20 consultas) não é lida
        print("tenis: nenhum jogo para avaliar na Unibet", flush=True)
        _salvar(PRE, {k: v for k, v in _ler(PRE, {}).items() if v["inicio"] >= (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()})
        return []
    base = base or Base()
    pin = pinnacle_tenis()
    print(f"tenis: {len(base.hist)} jogadores no banco, {len(pin)} jogos na Pinnacle", flush=True)
    ev_min, ev_des = cfg.get("tenis_ev_minimo", 0.04), cfg.get("tenis_ev_desajustada", 0.10)
    omin, omax = cfg.get("odd_minima", 1.5), cfg.get("odd_maxima", 3.5)
    teto = cfg.get("tenis_aposta_maxima_pct", 0.02)
    pre_cache, apostas = _ler(PRE, {}), []
    for ev in evs:
        inicio = ev["start"]
        casa, fora, torneio = ev["homeName"], ev["awayName"], ev["torneio"]
        bo = 5 if any(x in torneio.lower() for x in ("australian open", "roland", "french open", "wimbledon", "us open")) and "women" not in torneio.lower() and "wta" not in torneio.lower() else 3
        an = analisar(base, casa, fora, torneio, bo)
        if not an:
            continue
        pj, inv = casar_pinnacle(pin, casa, fora, inicio)
        try:
            km = kambi_mercados(ev)
        except Exception as e:
            print(f"tenis kambi {casa} x {fora}: {e}", flush=True)
            continue
        if not km["h2h"]:
            continue
        # preço justo da vitória
        p_pin = None
        if pj and pj.get("h2h", {}).get("home") and pj["h2h"].get("away"):
            sh = _shin2(*[pj["h2h"]["home"], pj["h2h"]["away"]])
            p_pin = sh[1] if inv else sh[0]
        p_kambi = _shin2(*[km["h2h"].get(casa, 0) or 99, km["h2h"].get(fora, 0) or 99])[0]
        if p_pin is not None:
            p_a, fonte = 0.75 * p_pin + 0.25 * an["p_modelo"], "Pinnacle"
        else:
            p_a, fonte = 0.5 * p_kambi + 0.5 * an["p_modelo"], "modelo"
        # total de games (linha principal da Pinnacle) para calibrar o motor de placar
        alvo_tot = None
        if pj and pj.get("totals"):
            ln = min(pj["totals"], key=lambda l: abs(pj["totals"][l].get("over", 9) - pj["totals"][l].get("under", 9)))
            o = pj["totals"][ln]
            if o.get("over") and o.get("under"):
                alvo_tot = (ln, _shin2(*[o["over"], o["under"]])[0])
        ps_a, ps_b = calibrar(*an["ps"], bo, p_a, alvo_tot)
        r = resumo_dist(dist_partida(ps_a, ps_b, bo))
        pre_cache[str(ev["id"])] = {"casa": casa, "fora": fora, "inicio": inicio, "p_a": p_a, "ps": [ps_a, ps_b], "bo": bo,
                                    "torneio": torneio, "fonte": fonte, "elo": [an["a"]["elo"], an["b"]["elo"]]}
        cands = []
        for lado, nome, p in (("home", casa, p_a), ("away", fora, 1 - p_a)):
            odd = km["h2h"].get(nome)
            if odd:
                cands.append(("h2h", nome, odd, p, p if fonte == "Pinnacle" else None))
        # games: só com a Pinnacle para calibrar (sozinho o motor de placar exagera o total de games)
        for ln, o in (km["totals"].items() if alvo_tot else []):
            p_over_m = sum(q for k, q in r["total"].items() if k > ln)
            p_over = p_over_m
            if pj and ln in pj.get("totals", {}) and pj["totals"][ln].get("over") and pj["totals"][ln].get("under"):
                p_over = 0.75 * _shin2(*[pj["totals"][ln]["over"], pj["totals"][ln]["under"]])[0] + 0.25 * p_over_m
            for lado, p in (("Over", p_over), ("Under", 1 - p_over)):
                if o.get(lado):
                    cands.append(("totals", f"{lado} {ln:g} games", o[lado], p, None))
        for ln, o in (km["spreads"].items() if pj and pj.get("spreads") else []):  # ln = handicap de games do mandante
            p_home_m = sum(q for k, q in r["saldo"].items() if k + ln > 0)
            p_home = p_home_m
            ps = (pj or {}).get("spreads", {})
            lp = -ln if inv else ln
            if lp in ps and ps[lp].get("home") and ps[lp].get("away"):
                sh = _shin2(*[ps[lp]["home"], ps[lp]["away"]])
                p_home = 0.75 * (sh[1] if inv else sh[0]) + 0.25 * p_home_m
            for lado, nome, p, l2 in (("home", casa, p_home, ln), ("away", fora, 1 - p_home, -ln)):
                if o.get(lado):
                    cands.append(("spreads", f"{nome} {l2:+g} games", o[lado], p, None))
        for merc, sel, odd, p, _ in cands:
            ev_ = p * odd - 1
            des = fonte != "Pinnacle"
            minimo = ev_des if des else ev_min
            if not (omin <= odd <= omax) or odd >= cfg.get("odd_teto", 2.3) or ev_ < minimo or ev_ > cfg.get("tenis_ev_maximo", 0.20):
                continue
            if des and not an["amostra_ok"]:
                continue
            if merc == "h2h":  # o modelo não pode discordar forte do lado (trava do mercado)
                pm = an["p_modelo"] if sel == casa else 1 - an["p_modelo"]
                if pm < p - 0.12:
                    continue
            apostas.append({"esporte": "Tênis", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": inicio,
                            "liga": torneio, "sport_key": "tennis", "evento_id": str(ev["id"]), "jogo": f"{casa} x {fora}",
                            "casa_time": casa, "fora_time": fora, "mercado": merc, "selecao": sel, "casa": "Unibet (Kambi)",
                            "odd": round(odd, 3), "odd_justa": round(1 / p, 3), "ev": round(ev_, 4), "prob": round(p, 4),
                            "stake": _stake(cfg, ev_, odd, teto), "stake_pct": round(_stake(cfg, ev_, odd, teto) / cfg["banca"], 4),
                            "fonte": fonte, "desajustada": des, "faixa": faixa(p), "superficie": an["sup"],
                            "modelo": {"elo": [an["a"]["elo"], an["b"]["elo"]], "p_elo": round(an["p_elo"], 3), "p_pontos": round(an["p_pontos"], 3),
                                       "saque": [round(an["a"]["spw"], 3), round(an["b"]["spw"], 3)], "devolucao": [round(an["a"]["rpw"], 3), round(an["b"]["rpw"], 3)],
                                       "hold": [an["a"]["hold"], an["b"]["hold"]], "estilo": [an["a"]["estilo"], an["b"]["estilo"]],
                                       "forma5": [an["a"]["forma5"], an["b"]["forma5"]], "min_7d": [an["a"]["min_7d"], an["b"]["min_7d"]],
                                       "h2h": an["h2h"], "media_games": round(r["media_games"], 1), "sets": {k: round(v, 3) for k, v in r["sets"].items()}},
                            "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0})
    _salvar(PRE, {k: v for k, v in pre_cache.items() if v["inicio"] >= (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()})
    return resolver(apostas, cfg.get("tenis_max_por_jogo", 2))


def resolver(apostas, max_jogo=2):
    """Uma linha por posição (mesmo jogo + mercado + lado: fica a de maior EV) e sem lados opostos no mesmo jogo."""
    melhor = {}
    for a in apostas:
        lado = re.sub(r"\s*[+-]?\d+(\.\d+)?( games)?$", "", a["selecao"])
        k = (a["evento_id"], a["mercado"], lado)
        if k not in melhor or a["ev"] > melhor[k]["ev"]:
            melhor[k] = a
    out, usados, por_jogo = [], {}, defaultdict(int)
    for a in sorted(melhor.values(), key=lambda x: -x["ev"]):
        if por_jogo[a["evento_id"]] >= max_jogo:  # volume controlado: só as melhores de cada partida
            continue
        grupo = "res" if a["mercado"] in ("h2h", "spreads") else "tot"
        lado = a["selecao"].split()[0] if grupo == "tot" else (a["casa_time"] if a["selecao"].startswith(a["casa_time"]) else a["fora_time"])
        k = (a["evento_id"], grupo)
        if k in usados and usados[k] != lado:
            continue
        usados[k] = lado
        por_jogo[a["evento_id"]] += 1
        out.append(a)
    return out


def msg_pre(cfg, a):
    m = a["modelo"]
    nome_a, nome_b = a["casa_time"], a["fora_time"]
    hora = datetime.fromisoformat(a["inicio"].replace("Z", "+00:00")).astimezone(TZ_BR).strftime("%d/%m %H:%M")
    sup = {"Hard": "dura", "Clay": "saibro", "Grass": "grama"}.get(a["superficie"], a["superficie"])
    return [("", False), (f"🎾 Tênis pré-jogo · {a['liga'].split(' · ')[-1]} ({sup})" + (" · ⚡ desajustada" if a["desajustada"] else ""), True),
            (f"{nome_a} x {nome_b} · {hora}", False),
            (f"➡️ {a['selecao'] if a['mercado'] != 'h2h' else a['selecao'] + ' vence'} @ {a['odd']:.2f} · justa {a['odd_justa']:.2f}", True),
            (f"EV {a['ev'] * 100:.1f}% · {a['faixa']} ({a['prob'] * 100:.0f}%) · {a['stake_pct'] * 100:.1f}% = R$ {a['stake']:.0f}", False),
            (f"📌 Elo {m['elo'][0]}x{m['elo'][1]} · saque {m['saque'][0] * 100:.0f}/{m['saque'][1] * 100:.0f}% · {m['estilo'][0]} x {m['estilo'][1]}"
             + (f" · cansaço {m['min_7d'][0]}x{m['min_7d'][1]} min/7d" if max(m["min_7d"]) >= 200 else ""), False)]


def registrar(cfg, apostas, alertar=False):
    plan = _ler(PLAN, [])
    ja = {(p["evento_id"], p["mercado"], p["selecao"]) for p in plan}
    # exposição: até exposicao_max_jogo por partida e tenis_exposicao_dia por dia (planilha própria do tênis)
    cap_j, cap_d = cfg["banca"] * cfg.get("exposicao_max_jogo", 0.04), cfg["banca"] * cfg.get("tenis_exposicao_dia", 0.10)
    novas = []
    for a in apostas:
        if (a["evento_id"], a["mercado"], a["selecao"]) in ja:
            continue
        pend = [p for p in plan if p["resultado"] == "pendente"]
        livre = min(cap_j - sum(p["stake"] for p in pend if p["evento_id"] == a["evento_id"]),
                    cap_d - sum(p["stake"] for p in pend if bot.dia_br(p) == bot.dia_br(a)))
        if livre < cfg.get("unidade", 100) * 0.2:
            continue
        if a["stake"] > livre:
            a["stake_kelly"], a["stake"] = a["stake"], round(livre, 2)
            a["stake_pct"] = round(a["stake"] / cfg["banca"], 4)
        plan.append(a)
        novas.append(a)
    _salvar(PLAN, plan)
    if alertar and novas and cfg.get("alerta_pre_jogo", True):
        for a in novas[: cfg.get("tenis_max_alertas", 4)]:
            try:
                bot.enviar(cfg, msg_pre(cfg, a))
            except Exception as e:
                print(f"tenis telegram: {e}", flush=True)
        if len(novas) >= 2:  # conclusão do prompt: aposta mais provável e maior EV
            mw, me = max(novas, key=lambda x: x["prob"]), max(novas, key=lambda x: x["ev"])
            try:
                bot.enviar(cfg, [("", False), ("🎾 Resumo do tênis", True),
                                 (f"Mais provável: {mw['selecao']} @ {mw['odd']:.2f} ({mw['prob'] * 100:.0f}%)", False),
                                 (f"Maior EV: {me['selecao']} @ {me['odd']:.2f} (EV {me['ev'] * 100:.1f}%)", False)])
            except Exception as e:
                print(f"tenis telegram: {e}", flush=True)
    return novas


# ------------------------------------------------------------------ resultados
def _resultados_tml():
    """{(jogador1, jogador2): (vencedor, placar, ret)} dos torneios em andamento e do ano (TennisMyLife)."""
    res = {}
    for m in jogos_historicos()[-6000:]:
        res[frozenset((chave(m["v"]), chave(m["p"])))] = (m["v"], m["placar"], m["ret"], m["data"])
    return res


def _resultados_espn():
    import analista
    res = {}
    for liga in ("atp", "wta"):
        try:
            d = json.loads(analista._get(f"https://site.api.espn.com/apis/site/v2/sports/tennis/{liga}/scoreboard"))
        except Exception:
            continue
        for e in d.get("events", []):
            for g in e.get("groupings", []) or [{"competitions": e.get("competitions", [])}]:
                for c in g.get("competitions", []):
                    if not c.get("status", {}).get("type", {}).get("completed"):
                        continue
                    cs = c.get("competitors", [])
                    if len(cs) != 2:
                        continue
                    nomes = [x.get("athlete", {}).get("displayName", "") for x in cs]
                    venc = next((n for n, x in zip(nomes, cs) if x.get("winner")), None)
                    sets = [[int(float(ls.get("value", 0))) for ls in x.get("linescores", [])] for x in cs]
                    if not venc or not sets[0]:
                        continue
                    iv = nomes.index(venc)
                    placar = " ".join(f"{a}-{b}" for a, b in zip(sets[iv], sets[1 - iv]))
                    ret = "retired" in json.dumps(c.get("status", {})).lower()
                    res[frozenset(chave(n) for n in nomes)] = (venc, placar, ret, None)
    return res


def _casar_res(res, a, b):
    ka, kb = chave(a), chave(b)
    if frozenset((ka, kb)) in res:
        return res[frozenset((ka, kb))]
    for k, v in res.items():
        x = list(k)
        if len(x) == 2 and ((_mesmo(x[0], a) and _mesmo(x[1], b)) or (_mesmo(x[0], b) and _mesmo(x[1], a))):
            return v
    return None


def liquidar(arqs=(PLAN, PLAN_AV)):
    res = None
    n = 0
    for arq in arqs:
        plan = _ler(arq, [])
        pend = [p for p in plan if p["resultado"] == "pendente" and p["inicio"] < (datetime.now(timezone.utc) - timedelta(hours=1.5)).isoformat()]
        if not pend:
            continue
        if res is None:
            res = {**_resultados_tml(), **_resultados_espn()}
        for p in pend:
            r = _casar_res(res, p["casa_time"], p["fora_time"])
            if not r:
                if p["inicio"] < (datetime.now(timezone.utc) - timedelta(days=4)).isoformat() and not espn.falhando():
                    p["resultado"] = "sem placar"
                continue
            venc, placar, ret, data = r
            if data and abs((data.date() - datetime.fromisoformat(p["inicio"][:10]).date()).days) > 10:
                continue
            casa_venceu = _mesmo(venc, p["casa_time"])
            sets = _sets(placar)
            gc = sum(x for x, y, _ in sets) if casa_venceu else sum(y for x, y, _ in sets)
            gf = sum(y for x, y, _ in sets) if casa_venceu else sum(x for x, y, _ in sets)
            p["placar"] = f"{venc.split()[-1]} venceu {placar}"
            if ret:
                p["resultado"] = "anulada"  # desistência: Unibet anula o que não foi decidido
            elif p["mercado"] == "h2h":
                p["resultado"] = "ganhou" if _mesmo(venc, p["selecao"]) else "perdeu"
            elif p["mercado"] == "totals":
                lado, ln = p["selecao"].split()[:2]
                tot = gc + gf
                p["resultado"] = "anulada" if tot == float(ln) else ("ganhou" if (tot > float(ln)) == (lado == "Over") else "perdeu")
            elif p["mercado"] == "spreads":
                ln = float(re.search(r"([+-]\d+(\.\d+)?) games", p["selecao"]).group(1))
                eu_casa = p["selecao"].startswith(p["casa_time"])
                sal = (gc - gf if eu_casa else gf - gc) + ln
                p["resultado"] = "anulada" if sal == 0 else ("ganhou" if sal > 0 else "perdeu")
            else:
                continue
            p["lucro"] = round(p["stake"] * (p["odd"] - 1), 2) if p["resultado"] == "ganhou" else (-p["stake"] if p["resultado"] == "perdeu" else 0.0)
            p["lucro_unidade"] = round(p["lucro"] / 100, 2)
            n += 1
        _salvar(arq, plan)
    return n


# ------------------------------------------------------------------ ao vivo
PTS = {"0": 0, "15": 1, "30": 2, "40": 3, "A": 4, "AD": 4}


def estado_kambi(live, bo=3):
    """Placar da Kambi -> (sets A, sets B, games A, games B, A saca?, pontos, games feitos, tie-break?, entre sets?)."""
    st = (live or {}).get("statistics", {}).get("sets") or {}
    sa_l, sb_l = st.get("home") or [], st.get("away") or []
    if not sa_l or len(sa_l) != len(sb_l):
        return None
    sets_a = sets_b = 0
    feitos_a = feitos_b = 0
    atual = None
    for i, (x, y) in enumerate(zip(sa_l, sb_l)):
        x, y = max(x, 0), max(y, 0)
        terminado = (max(x, y) >= 6 and abs(x - y) >= 2) or max(x, y) == 7
        if terminado:
            sets_a += x > y
            sets_b += y > x
            feitos_a += x
            feitos_b += y
        else:
            atual = (x, y)
            break
    if atual is None:
        atual = (0, 0)
    sc = (live.get("score") or {})
    h, a = str(sc.get("home", "0")).upper(), str(sc.get("away", "0")).upper()
    tb = atual == (6, 6) or (not (h in PTS and a in PTS))
    pts = (int(h), int(a)) if tb and h.isdigit() and a.isdigit() else (PTS.get(h, 0), PTS.get(a, 0))
    if not tb and pts[0] == 4 and pts[1] == 4:
        pts = (3, 3)
    saca_a = bool(st.get("homeServe", True))
    entre = atual == (0, 0) and pts == (0, 0)
    stb = sets_a == sets_b == bo // 2 and atual == (0, 0) and tb  # match tie-break no lugar do set decisivo
    return {"sa": sets_a, "sb": sets_b, "ga": atual[0], "gb": atual[1], "saca_a": saca_a, "pts": pts, "tb": tb,
            "feitos": (feitos_a, feitos_b), "entre_sets": entre, "super_tb": stb}


def prob_ao_vivo(ps, bo, e):
    pa, pb = ps
    ponto = e["pts"] if e["pts"] != (0, 0) or e["tb"] else None
    k = sum(e["pts"])
    if e["super_tb"]:
        return p_tiebreak(pa, pb, *e["pts"], 10, tb_primeiro(e["saca_a"], k))
    if e["tb"] and (e["ga"], e["gb"]) == (6, 6):
        f = tb_primeiro(e["saca_a"], k)
        w_set = p_tiebreak(pa, pb, *e["pts"], 7, f)
        alvo = bo // 2 + 1
        resto = lambda sa, sb: resumo_dist(dist_partida(pa, pb, bo, sa, sb, 0, 0, not f))["vit"] if sa < alvo and sb < alvo else float(sa >= alvo)
        return w_set * resto(e["sa"] + 1, e["sb"]) + (1 - w_set) * resto(e["sa"], e["sb"] + 1)
    d = dist_partida(pa, pb, bo, e["sa"], e["sb"], e["ga"], e["gb"], e["saca_a"], ponto)
    return resumo_dist(d)["vit"]


_BASE = None


def checar_aovivo(cfg, avisados):
    """Alertas de tênis ao vivo (só vencedor da partida): chance pelo placar x odd ao vivo da Unibet.
    Prioridade entre sets (EV normal); com bola rolando só EV alto. Cenário clássico: favorito perdeu o 1º set."""
    if agenda.pular_tenis(cfg):
        return []
    pre = _ler(PRE, {})
    out = []
    ev_pausa, ev_rolando = cfg.get("tenis_ev_aovivo", 0.06), cfg.get("tenis_ev_rolando", 0.10)
    omin, omax = cfg.get("odd_minima", 1.5), cfg.get("odd_maxima", 3.5)
    global _BASE
    for ev in kambi_tenis(ao_vivo=True):
        info = pre.get(str(ev["id"]))
        if not info and fora_do_banco(ev["torneio"]):
            continue
        if not info:
            if _BASE is None or time.monotonic() - _BASE[1] > 6 * 3600:
                try:
                    _BASE = (Base(), time.monotonic())
                except Exception as ex:
                    print(f"tenis base: {ex}", flush=True)
                    return out
            an = analisar(_BASE[0], ev["homeName"], ev["awayName"], ev["torneio"])
            if not an or not an["amostra_ok"]:
                continue
            info = {"casa": ev["homeName"], "fora": ev["awayName"], "inicio": ev["start"], "p_a": an["p_modelo"], "ps": list(an["ps"]),
                    "bo": 3, "torneio": ev["torneio"], "fonte": "modelo"}
            pre[str(ev["id"])] = info
        e = estado_kambi(ev.get("_live"), info["bo"])
        if not e:
            continue
        coletor.RITMO["jogos"] += 1
        odds = {}
        for b in ev.get("_bo", []):
            if (b.get("criterion", {}).get("englishLabel") or b.get("criterion", {}).get("label")) == "Match Odds":
                odds = {o["type"]: o["odds"] / 1000 for o in b.get("outcomes", []) if o.get("odds") and o.get("status", "OPEN") == "OPEN"}
        if not odds.get("OT_ONE") or not odds.get("OT_TWO"):
            continue
        try:
            p_a = prob_ao_vivo(tuple(info["ps"]), info["bo"], e)
        except RecursionError:
            continue
        fav_a = info["p_a"] >= 0.5
        for lado, nome, p, odd in (("OT_ONE", info["casa"], p_a, odds["OT_ONE"]), ("OT_TWO", info["fora"], 1 - p_a, odds["OT_TWO"])):
            evp = p * odd - 1
            eh_fav = fav_a == (lado == "OT_ONE")
            perdeu_1o = e["sa"] + e["sb"] == 1 and ((e["sb"] == 1) if lado == "OT_ONE" else (e["sa"] == 1))
            tipo = "Favorito perdeu o 1º set" if eh_fav and perdeu_1o and max(info["p_a"], 1 - info["p_a"]) >= 0.60 else "Entre sets" if e["entre_sets"] else "Bola rolando"
            minimo = ev_pausa if e["entre_sets"] or tipo.startswith("Favorito") else ev_rolando
            if not (omin <= odd <= omax) or evp < minimo or evp > 0.25:
                continue
            if odd >= cfg.get("odd_teto", 2.3) and not tipo.startswith("Favorito"):
                continue  # odd alta só no cenário do favorito que perdeu o 1º set (odd_alta.py)
            k = f"tenis:{ev['id']}:{e['sa'] + e['sb']}:{lado}"
            if k in avisados:
                continue
            avisados.append(k)
            un = 1.0 if evp >= 0.10 else 0.5
            stake = round(min(un * cfg.get("unidade", 100), cfg["banca"] * cfg.get("tenis_aposta_maxima_pct", 0.02)), 2)
            placar = f"sets {e['sa']}-{e['sb']} · {e['ga']}-{e['gb']}"
            linha = {"esporte": "Tênis", "detectada": datetime.now(timezone.utc).isoformat(), "inicio": info["inicio"], "liga": ev["torneio"],
                     "sport_key": "tennis", "evento_id": str(ev["id"]), "jogo": f"{info['casa']} x {info['fora']}", "casa_time": info["casa"],
                     "fora_time": info["fora"], "tipo": tipo, "mercado": "h2h", "selecao": nome, "casa": "Unibet (Kambi)", "odd": round(odd, 3),
                     "odd_justa": round(1 / p, 3), "ev": round(evp, 4), "stake": stake, "stake_pct": round(stake / cfg["banca"], 4),
                     "minuto": "entre sets" if e["entre_sets"] else f"{e['sa'] + e['sb'] + 1}º set", "placar_alerta": placar,
                     "momento": f"pré-jogo {info['p_a'] * 100:.0f}% para {info['casa']} ({info['fonte']}); agora {p_a * 100:.0f}%",
                     "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0}
            msg = [("", False), (f"🔴🎾 {tipo} · {ev['torneio'].split(' · ')[-1]}", True),
                   (f"{info['casa']} x {info['fora']} · {placar}", False),
                   (f"➡️ {nome} vence @ {odd:.2f} · mín {1 / p * (1 + minimo):.2f}", True),
                   (f"EV {evp * 100:.1f}% · {un:g} un = R$ {stake:.0f}", False),
                   (f"📌 chance {p * 100:.0f}% pelo placar (pré-jogo {(info['p_a'] if lado == 'OT_ONE' else 1 - info['p_a']) * 100:.0f}%)", False)]
            out.append((linha, msg))
            break  # um alerta por partida por vez
    _salvar(PRE, pre)
    return out


def contra_aberta(a, abertas):
    """Aposta pendente na vitória ou no handicap do ADVERSÁRIO, na mesma partida (pré-jogo ou ao vivo), ou None."""
    def lado(p):
        return "casa" if p["selecao"].startswith(p["casa_time"]) else "fora"
    return next((p for p in abertas if p.get("resultado") == "pendente" and str(p.get("evento_id")) == str(a["evento_id"])
                 and p.get("mercado") in ("h2h", "spreads") and lado(p) != lado(a)), None)


def rodar_aovivo(cfg, avisados):
    """Chamado pelo aovivo.py a cada volta: alerta, anota na planilha de tênis ao vivo e confere resultados de tempos em tempos."""
    al = checar_aovivo(cfg, avisados)
    if not al:
        return 0
    plan, pre = _ler(PLAN_AV, []), _ler(PLAN, [])
    n = 0
    for linha, msg in al:
        contra = contra_aberta(linha, pre + plan)
        if contra:  # um jogador agora e o adversário depois se contradizem (pedido do usuário, 28/12/2026)
            print(f"contra aposta aberta ({contra['selecao']}), sem alerta: {linha['jogo']} {linha['selecao']}", flush=True)
            continue
        n += 1
        try:
            bot.enviar(cfg, msg, push=4)
        except Exception as e:
            print(f"tenis telegram: {e}", flush=True)
        plan.append(linha)
        coletor.somar("alertas", "Tênis, sem Pinnacle")
        print(" | ".join(t for t, _ in msg if t), flush=True)
    _salvar(PLAN_AV, plan)
    return n


# ------------------------------------------------------------------ linha de comando
def main():
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = bot.carregar_config()
    if not cfg.get("tenis_ativo", True):
        print("tênis desligado (tenis_ativo = false)")
        return
    args = sys.argv[1:]
    if "--jogador" in args:
        b = Base()
        nome = args[args.index("--jogador") + 1]
        j = b.achar(nome)
        print(json.dumps(b.perfil(j, "Hard") if j else {"erro": "não achei " + nome}, ensure_ascii=False, indent=1, default=str))
        return
    if "--liquidar" in args or "--pre" in args:
        try:
            n = liquidar()
            print(f"tenis: {n} resultado(s) conferido(s)", flush=True)
        except Exception as e:
            print(f"tenis liquidar: {e}", flush=True)
    if "--pre" in args:
        coletor.PRE[0] = True
        apostas = buscar_pre(cfg)
        novas = registrar(cfg, apostas, alertar="--alertar" in args)
        print(f"tenis: {len(apostas)} value bet(s), {len(novas)} nova(s)", flush=True)
        for a in novas:
            print(" | ".join(t for t, _ in msg_pre(cfg, a) if t), flush=True)
        coletor.guardar_saude(coletor.SAUDE_BOT)
    if "--aovivo" in args:
        fim = time.monotonic() + float(args[args.index("--aovivo") + 1]) * 60
        avisados = _ler(AVISADOS, [])
        while time.monotonic() < fim:
            try:
                rodar_aovivo(cfg, avisados)
                _salvar(AVISADOS, avisados[-1000:])
            except Exception as e:
                print(f"tenis ao vivo: {e}", flush=True)
            time.sleep(60)


if __name__ == "__main__":
    main()
