"""Crédito da The Odds API no futebol (plano grátis): só Over 1.5 no intervalo ou jogo quente perto dos 60'."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import acompanhar
import aovivo
import aovivo_nba
import bot
import confirmar
import lote

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "api_key": "x", "lote_gratis_reserva": 0}
LIGA = next(n for n, k in aovivo.SPORT.items() if k == "soccer_epl")
QUENTE = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 4, "chutes_f": 2, "gol_c": 2, "gol_f": 1, "cantos_c": 2, "cantos_f": 0}
PERFIL = aovivo.perfil_times
VIVO = {"chutes_c": 7, "chutes_f": 5, "gol_c": 3, "gol_f": 2, "cantos_c": 4, "cantos_f": 3}


SEM_ESPERA = mock.patch.dict(CFG, over15_espera_de=99)  # regra do intervalo, hoje desligada pela espera do intervalo (teste_over15_espera.py)


class Futebol(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.q, self.gols, self.precisa, self.over = [], {1.5: {"Over": 2.0, "Under": 1.8}, 2.5: {"Over": 3.2, "Under": 1.3}}, {"Arsenal"}, True
        self.conf, self.cen, self.pre = 1.2, None, []
        for a, n, v in ((bot, "BTTS_USO", Path(t.name) / "b.json"), (confirmar, "ARQ", Path(t.name) / "c.json"), (confirmar, "_COTA", {"ate": 0.0, "pago": None, "gratis": None}),
                        (confirmar, "_PAUSA", {"ate": 0.0}), (confirmar, "_EVENTOS", {}), (acompanhar, "JOGOS", {}), (acompanhar, "VAZIO", {}), (acompanhar, "VAZIO_ATE", {}),
                        (aovivo, "HIST", {1: [(45, VIVO)]}), (bot, "_get", self.api), (bot, "ler_planilha", lambda: self.pre), (aovivo, "PLAN_AV", Path(t.name) / "av.json"), (aovivo, "PLAN_AV_CSV", Path(t.name) / "av.csv"), (aovivo, "AVISADOS", Path(t.name) / "avis.json"), (lote, "ultimo_dia", lambda a: False),
                        (aovivo.futebol_perfil, "reacao", lambda *a: (False, "")),
                        (aovivo.contexto, "necessidade", lambda sk, n: {"precisa": n in self.precisa}), (aovivo, "perfil_times", lambda *a: {"over": self.over, "over_txt": "campeonato over", "cenario": self.cen, "confronto": self.conf, "gols_liga": 2.9}),
                        (aovivo, "kambi_totais_ao_vivo", lambda i: {"gols": self.gols, "escanteios": {}, "gols_1t": {}})):
            p = mock.patch.object(a, n, v)
            p.start()
            self.addCleanup(p.stop)
        self.ini = lote.z(datetime.now(timezone.utc) - timedelta(minutes=50))

    def api(self, c, p):
        self.q.append(c)
        if c == "/sports":
            return [], "400", "100"
        if c.endswith("/events"):
            return [{"id": "e1", "home_team": "Arsenal", "away_team": "Chelsea", "commence_time": self.ini}], None, None
        self.assertEqual(p["markets"], "alternate_totals")
        return {"bookmakers": [{"key": "pinnacle", "markets": [{"key": "alternate_totals", "last_update": lote.z(datetime.now(timezone.utc)),
                "outcomes": [{"name": n, "point": l, "price": o} for l, a, b in ((1.5, 1.8, 2.05), (2.5, 3.0, 1.38)) for n, o in (("Over", a), ("Under", b))]}]}]}, "399", "101"

    def olhar(self, minuto, gc=0, gf=0, pid="SECOND_HALF", corre=True, mom=QUENTE, novo=True):
        """(preço devolvido, créditos gastos)"""
        if novo:
            acompanhar.JOGOS.clear()
        ev = {"id": 1, "homeName": "Arsenal", "awayName": "Chelsea", "start": self.ini}
        self.e = {"event": ev, "liveData": {"matchClock": {"minute": minuto, "periodId": pid, "running": corre}}}
        n = len(self.q)
        P = acompanhar.futebol(CFG, "soccer_epl", ev, gc, gf, not corre, lambda: aovivo._vale_consulta(CFG, self.e, LIGA, "Arsenal", "Chelsea", gc, gf, minuto, mom))
        return P, sum(c.endswith("/odds") for c in self.q[n:])

    def intervalo(self, gc=0, gf=0, **k):
        return self.olhar(45, gc, gf, "HALF_TIME", False, None, **k)

    @SEM_ESPERA
    def test_intervalo_so_over_15(self):
        P, n = self.intervalo()
        self.assertEqual((n, set(P["gols"])), (1, {1.5}))
        a = aovivo._intervalo(CFG, self.e, LIGA, "Arsenal", "Chelsea", 0, 0, P, {"casa": True, "fora": False}, False, None, None, None, [])
        self.assertEqual([x[0]["selecao"] for x in a], ["Over 1.5"])
        self.assertGreaterEqual(a[0][0]["ev"], CFG["intervalo_ev_minimo"] if "intervalo_ev_minimo" in CFG else 0.0)
        self.assertEqual(self.intervalo(novo=False)[1], 0)  # não repete logo depois
        self.assertEqual(self.intervalo(1, 1)[1], 0)        # Over 1.5 já bateu
        self.gols = {1.5: {"Over": 1.35, "Under": 3.0}, 2.5: {"Over": 2.0, "Under": 1.8}}
        self.assertEqual(self.intervalo(1, 0)[1], 0)        # odd abaixo de 1.50

    @SEM_ESPERA
    def test_over_15_na_medida(self):
        """Só com 50% ou mais pela Pinnacle; abaixo disso anota em silêncio e a vaga fica para o over limite."""
        q = []
        faz = lambda over, under: aovivo._intervalo(CFG, self.e, LIGA, "Arsenal", "Chelsea", 0, 0, {"gols": {1.5: {"over": over, "under": under}}, "h2h": {}},
                                                    {"casa": True, "fora": False}, False, None, None, None, [])
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append(m)):
            self.gols = {1.5: {"Over": 2.0, "Under": 1.8}}
            self.assertEqual(self.intervalo()[1], 1)
            self.assertEqual([x[0]["selecao"] for x in faz(1.8, 2.05)], ["Over 1.5"])
            self.gols = {1.5: {"Over": 2.3, "Under": 1.6}}
            self.assertEqual(faz(2.1, 1.75), [])                 # ~45% de chance: valor de sobra, mas perde mais do que ganha
            self.assertEqual(self.intervalo()[1], 0)             # e nem gasta crédito
        self.assertEqual(q, ["Over 1.5 com menos de 50% de chance"])

    @SEM_ESPERA
    def test_stats_do_1t_sao_apoio(self):
        parado, faz = dict(VIVO, chutes_c=4, chutes_f=2, gol_c=1, gol_f=0), lambda o, u, st: (aovivo.HIST.update({1: [(45, st)]}), aovivo._intervalo(
            CFG, self.e, LIGA, "Arsenal", "Chelsea", 0, 0, {"gols": {1.5: {"over": o, "under": u}, 0.5: {"over": 1.2, "under": 5}}, "h2h": {}}, {"casa": True, "fora": False}, False, None, None, None, []))[1]
        self.intervalo()
        with mock.patch.object(aovivo, "quase", lambda *a: None):
            self.assertEqual(len(faz(1.7, 2.2, parado)), 1)     # 1º tempo parado não barra: a chance é alta
            self.gols = {1.5: {"Over": 2.1, "Under": 1.75}}
            self.assertEqual(faz(1.88, 1.96, parado), [])       # ~51%: com 1 chute no gol a régua sobe para 53%
            self.assertEqual(len(faz(1.88, 1.96, VIVO)), 1)     # e com 5 no gol, 50% basta

    def test_limite_pela_pressao_so_anota(self):
        q, forte = [], dict(QUENTE, chutes_c=4, chutes_f=2)
        self.gols = {1.5: {"Over": 2.2, "Under": 1.65}}
        self.olhar(74, 1, 0)
        n = len(self.q)
        faz = lambda m, mom, av: aovivo._limite_pressao(CFG, self.e, LIGA, "Arsenal", "Chelsea", 1, 0, m, mom, av)
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, f: (av.append("q|" + ch), q.append((l["selecao"], f)))):
            av = []
            faz(74, forte, av)
            faz(75, forte, av)                                   # uma vez por placar
            faz(60, forte, [])
            faz(74, dict(forte, chutes_c=1, chutes_f=0), [])
            faz(74, None, [])
        self.assertEqual(q, [("Over 1.5", "over limite pela pressão, sem Pinnacle (teste)")])
        self.assertEqual(len(self.q), n)                         # sem gastar crédito

    def test_favorito_e_camisa(self):
        fav = lambda c, f: {"x": {"casa": "Arsenal", "fora": "Everton", "odd_casa": c, "odd_fora": f}}
        r = lambda fv, gc, gf, casa="Arsenal", fora="Everton", sk="soccer_epl": round(aovivo._reacao(CFG, fv, sk, casa, fora, gc, gf), 4)
        self.assertEqual(r(fav(1.35, 9), 0, 2), round(1.15 * 1.05, 4))   # super favorito e clube tradicional perdendo
        self.assertEqual(r(fav(1.7, 5), 0, 1), round(1.05 * 1.05, 4))
        self.assertEqual(r(fav(2.2, 3.4), 0, 1), round(1.03 * 1.05, 4))  # parelho e a camisa
        self.assertEqual((r(fav(1.7, 5), 1, 0), r(fav(1.7, 5), 2, 0), r(fav(1.2, 13), 1, 0)), (1.03, 1.05, 1.0))   # quem não é favorito também se abre; o grande azarão, não
        self.assertEqual((r(fav(1.35, 9), 0, 0), r(fav(1.35, 9), 2, 0), r(fav(1.7, 5), 0, 3)), (1.0, 1.0, 1.0))
        self.assertEqual(r({"x": {"casa": "Hull", "fora": "Everton", "odd_casa": 6, "odd_fora": 1.38}}, 1, 0, "Hull"), 1.15)
        self.assertEqual(r({}, 0, 1, "Hull"), 1.03)                      # sem odd guardada
        self.assertGreater(aovivo.chance_over(1, 70, reacao=1.2), aovivo.chance_over(1, 70))
        c = aovivo.futebol_perfil.camisa
        for sk, n in (("soccer_italy_serie_a", "Inter"), ("soccer_portugal_primeira_liga", "Sporting Lisbon"), ("soccer_turkey_super_league", "Fenerbahçe"), ("soccer_spl", "Rangers"),
                      ("soccer_uefa_champs_league", "FC Barcelona"), ("soccer_spain_la_liga", "Atlético Madrid"), ("soccer_belgium_first_div", "Club Brugge"),
                      ("soccer_brazil_campeonato", "Atlético-MG"), ("soccer_brazil_campeonato", "Sao Paulo"), ("soccer_conmebol_copa_libertadores", "Boca Juniors"),
                      ("soccer_argentina_primera_division", "River Plate"), ("soccer_mexico_ligamx", "Club America")):
            self.assertTrue(c(sk, n), n)
        for sk, n in (("soccer_usa_mls", "Inter Miami"), ("soccer_efl_champ", "Queens Park Rangers"), ("soccer_spain_la_liga", "Athletic Bilbao"), ("soccer_belgium_first_div", "Cercle Brugge"),
                      ("soccer_epl", "Newcastle United"), ("soccer_portugal_primeira_liga", "Sporting Braga"), ("soccer_germany_bundesliga", "Borussia Mönchengladbach"), ("", "Arsenal"),
                      ("soccer_brazil_serie_b", "América"), ("soccer_brazil_serie_b", "Botafogo-SP"), ("soccer_brazil_campeonato", "Athletico Paranaense"), ("soccer_mexico_ligamx", "Santos Laguna"),
                      ("soccer_conmebol_copa_libertadores", "Barcelona"), ("soccer_conmebol_copa_libertadores", "Independiente del Valle"), ("soccer_uefa_champs_league", "Santos")):
            self.assertFalse(c(sk, n), n)

    def test_dois_gols_libera_so_o_over(self):
        d = aovivo.placar_decidido
        self.assertEqual([d(2, 0, False, True), d(0, 2, False, True), d(3, 0, True, True), d(1, 0, False, True)], [False, False, True, False])
        self.assertEqual([d(2, 0, False), d(2, 0, True), d(1, 0, False), d(0, 3, True)], [True, False, False, True])   # Under e escanteios como antes
        # intervalo 2 x 0 sem favorito nem necessidade: sai o Over, nunca vitória
        aovivo.HIST[1] = [(45, VIVO)]
        self.olhar(45, 2, 0, "HALF_TIME", False, None)
        self.gols = {3.5: {"Over": 1.95, "Under": 1.85}}
        P = {"gols": {3.5: {"over": 1.8, "under": 2.05}}, "h2h": {"home": 1.05, "draw": 12, "away": 40}}
        a = aovivo._intervalo(CFG, self.e, LIGA, "Arsenal", "Chelsea", 2, 0, P, {"casa": False, "fora": False}, False, "fora", None, None, [])
        self.assertEqual([(x[0]["mercado"], x[0]["selecao"]) for x in a], [("totals", "Over 3.5")])

    def test_espera_nao_gasta_credito(self):
        self.assertEqual(self.intervalo()[1], 0)
        self.gols = {1.5: {"Over": 2.1, "Under": 1.7}}
        self.assertEqual([self.olhar(m, 1, 0)[1] for m in (45, 47, 55, 60)], [0, 1, 1, 1])
        self.assertEqual(self.olhar(50, 2, 0)[1], 0)         # dos 46 aos 54' o crédito é só do Over 1.5
        self.gols = {1.5: {"Over": 3.4, "Under": 1.3}}
        self.assertEqual(self.olhar(60)[1], 0)               # 0 x 0: a odd não paga a nossa conta

    def test_intervalo_sem_motivo(self):
        aovivo.HIST[1] = [(45, dict(VIVO, verm_c=1))]
        self.assertEqual(self.intervalo()[1], 0)            # expulsão
        aovivo.HIST[1] = [(45, VIVO)]
        self.over = False
        self.assertEqual(self.intervalo()[1], 0)            # nem times nem campeonato over, 0 x 0

    def test_quente(self):
        P, n = self.olhar(60, 1, 0)
        self.assertEqual((n, set(P["gols"])), (1, {1.5, 2.5}))
        for m in (30, 50, 82):
            self.assertEqual(self.olhar(m)[1], 0)
        self.assertEqual(self.olhar(60, mom=dict(QUENTE, chutes_c=1, chutes_f=0, gol_c=0, gol_f=0))[1], 0)  # sem pressão

    def test_equacao(self):
        c = aovivo.chance_over
        self.assertAlmostEqual(c(1, 60), 0.70, delta=0.02)   # medido: 70% dos jogos têm mais um gol depois dos 60'
        self.assertAlmostEqual(c(2, 60), 0.35, delta=0.02)
        self.assertAlmostEqual(c(1, 70), 0.59, delta=0.02)
        self.assertAlmostEqual(c(1, 80), 0.42, delta=0.02)
        self.assertGreater(c(1, 70, {"gols_liga": 3.3}) - c(1, 70, {"gols_liga": 2.3}), 0.07)  # cada campeonato tem a sua média
        self.assertGreater(c(1, 60, {"confronto": 1.3}), c(1, 60, {"confronto": 0.8}))

    def test_quem_escolhe_e_a_conta(self):
        """Nenhum fator sozinho corta: jogo de ataque fraco entra se a odd compensar, e jogo forte não entra com odd ruim."""
        self.precisa, self.over, self.conf = set(), False, 0.8
        self.gols = {0.5: {"Over": 1.65, "Under": 2.2}}
        self.assertEqual(self.olhar(60)[1], 1)
        self.precisa, self.over, self.conf = {"Arsenal"}, True, 1.3
        self.gols = {1.5: {"Over": 1.9, "Under": 1.85}}
        self.assertEqual(self.olhar(60)[1], 0)
        self.assertEqual(self.olhar(60, 0, 2)[1], 0)         # perdendo por 2: mesma odd, faltaria só a linha 2.5
        self.gols = {2.5: {"Over": 1.6, "Under": 2.3}}
        self.assertEqual(self.olhar(60, 0, 2)[1], 1)         # quem perde precisa
        self.precisa = set()
        with mock.patch.object(aovivo.futebol_perfil, "reacao", lambda *a: (False, "")):
            self.assertEqual(self.olhar(60, 0, 2)[1], 1)     # 2 gols: o Over segue com qualquer time (26/12/2026)
            self.assertEqual(self.olhar(60, 0, 3)[1], 0)     # 3 gols: decidido

    def test_perfil_calcula_o_confronto(self):
        lg = __import__("analista").ESPN["soccer_epl"]
        tab = {"Arsenal": (10, 20, 8), "Chelsea": (10, 18, 20), "Everton": (10, 7, 8), "Fulham": (10, 7, 9)}  # jogos, gols feitos, sofridos
        nada = mock.Mock(mando=lambda *a: None, media_liga=lambda *a: None, mando_txt=lambda *a: None)
        with mock.patch.object(aovivo, "_PERFIL", {lg: (__import__("time").monotonic(), tab, 1.3)}), mock.patch.object(aovivo, "futebol_perfil", nada):
            forte, fraco = PERFIL(LIGA, "Arsenal", "Chelsea"), PERFIL(LIGA, "Everton", "Fulham")
        self.assertGreater(forte["confronto"], 1.2)
        self.assertLess(fraco["confronto"], 0.5)

    def test_over_limite(self):
        self.gols = {1.5: {"Over": 2.1, "Under": 1.7}, 2.5: {"Over": 3.4, "Under": 1.3}}
        P, n = self.olhar(75, 1, 0)
        self.assertEqual((n, set(P["gols"])), (1, {1.5}))     # só mais um gol
        self.gols = {2.5: {"Over": 3.4, "Under": 1.3}}
        self.assertEqual(self.olhar(75, 1, 0)[1], 0)          # sem a linha do limite na Unibet
        self.gols = {1.5: {"Over": 1.6, "Under": 2.3}}
        self.assertEqual(self.olhar(79, 1, 0)[1], 0)          # odd baixa para o tempo que falta
        self.gols = {1.5: {"Over": 2.1, "Under": 1.7}}
        self.assertEqual(self.olhar(75, 1, 0, mom=dict(QUENTE, chutes_c=1, chutes_f=0, gol_c=0, gol_f=0))[1], 0)  # sem pressão

    def test_over_15_ja_recomendado(self):
        ap = lambda sel, placar="1 x 1", **k: {"evento_id": "k1", "esporte": "Futebol", "mercado": "totals", "selecao": sel, "placar_alerta": placar, "jogo": "Arsenal x Chelsea",
                                                "casa_time": "Arsenal", "fora_time": "Chelsea", "inicio": self.ini, "sport_key": "soccer_epl", "resultado": "pendente", "liga": LIGA,
                                                "odd": 2.2, "odd_justa": 2.0, "ev": .05, "stake": 50, "stake_pct": .005, "tipo": "Gols", "minuto": 75, "detectada": self.ini, "casa": "Unibet (Kambi)", "momento": "", "placar": "", "lucro": 0.0, "lucro_unidade": 0.0, **k}
        antes = ap("Over 1.5", "0 x 0", resultado="ganhou")
        self.assertTrue(bot.over15_antes(ap("Over 1.5", "1 x 0"), [antes]))
        self.assertTrue(bot.over15_antes(ap("Over 0.5", "0 x 0"), [antes]))
        self.assertIsNone(bot.over15_antes(ap("Over 2.5"), [antes]))     # 2 gols: o Over 1.5 já ganhou, o over limite pode sair
        self.assertIsNone(bot.over15_antes(ap("Over 3.5", "2 x 1"), [antes]))
        self.assertIsNone(bot.over15_antes(ap("Over 2.5", "1 x 0"), [antes]))     # mais dois gols: não é over limite
        self.assertIsNone(bot.over15_antes(ap("Under 2.5"), [antes]))
        self.assertIsNone(bot.over15_antes(ap("Over 2.5"), [ap("Over 2.5", "0 x 0")]))
        self.assertIsNone(bot.over15_antes(ap("Over 2.5"), [ap("Over 1.5", evento_id="k9", jogo="A x B", casa_time="Everton", fora_time="Fulham")]))
        self.gols = {2.5: {"Over": 2.2, "Under": 1.65}}
        self.assertEqual(self.olhar(75, 1, 1)[1], 1)
        aovivo.PLAN_AV.write_text(json.dumps([antes]), encoding="utf-8")
        self.gols = {1.5: {"Over": 2.2, "Under": 1.65}}
        self.assertEqual(self.olhar(75, 1, 0)[1], 0)                     # 1 gol: nem gasta crédito
        aovivo.PLAN_AV.write_text("[]", encoding="utf-8")
        self.assertEqual(self.olhar(75, 1, 0)[1], 1)                     # sem o Over 1.5 antes, olharia
        aovivo.PLAN_AV.write_text(json.dumps([antes]), encoding="utf-8")
        env, q = [], []
        with mock.patch.object(bot, "enviar", lambda c, l, **k: env.append(l)), mock.patch.object(aovivo_nba, "quase", lambda av, ch, l, f: q.append(f)):
            self.assertEqual(aovivo.despachar(CFG, [(ap("Over 1.5", "1 x 0"), [("x", False)])], []), [])
            self.assertEqual((env, q), ([], ["já tem Over 1.5 no jogo"]))
            self.assertEqual([p["selecao"] for p in aovivo.despachar(CFG, [(ap("Over 2.5"), [("x", False)])], [])], ["Over 2.5"])   # 2 gols: sai

    def test_limite_por_jogo(self):
        self.gols = {0.5: {"Over": 1.65, "Under": 2.2}}
        self.assertEqual(sum(self.olhar(60)[1] for _ in range(8)), CFG.get("futebol_pago_jogo", 4))

    @SEM_ESPERA
    def test_intervalo_guarda_credito_para_o_2o_tempo(self):
        self.assertEqual(sum(self.intervalo()[1] for _ in range(6)), CFG["futebol_pago_intervalo"])
        self.gols = {0.5: {"Over": 1.65, "Under": 2.2}}
        self.assertEqual(sum(self.olhar(60)[1] for _ in range(6)), CFG.get("futebol_pago_jogo", 4) - CFG["futebol_pago_intervalo"])

    def test_jogo_equilibrado_vale_como_favorito(self):
        lf = lambda c, f, gc, gf, a="Arsenal", b="Chelsea": aovivo.lado_favorito(CFG, {"odd_casa": c, "odd_fora": f}, gc, gf, "soccer_epl", a, b)
        tab = [[{"time": n, "rank": i + 1, "jogos": 10} for i, n in enumerate(("Arsenal", "Brentford", "Fulham", "Everton", "Burnley", "Chelsea"))]]
        p = mock.patch.object(aovivo.contexto, "_tabela", lambda liga: tab)
        p.start()
        self.addCleanup(p.stop)
        self.assertTrue(lf(2.4, 2.9, 0, 1, b="Brentford")[2])         # grande x médio
        self.assertTrue(lf(2.4, 2.9, 0, 1, "Fulham", "Brentford")[2])  # médio x médio
        self.assertFalse(lf(2.4, 2.9, 0, 1, b="Burnley")[2])          # pequeno (terço de baixo) fica fora
        self.assertEqual(lf(1.5, 6.0, 1, 0, b="Burnley")[:2], ("casa", 1.5))  # favorito de verdade segue com qualquer adversário
        self.assertEqual(lf(2.4, 2.9, 0, 1), ("casa", 2.4, True))     # big six: vale para quem estiver perdendo
        self.assertEqual(lf(2.4, 2.9, 2, 1), ("fora", 2.9, True))
        self.assertEqual(lf(2.4, 2.9, 1, 1), (None, None, False))     # ninguém perde
        self.assertEqual(lf(1.9, 4.2, 1, 0), (None, None, False))     # azarão perdendo não entra
        self.assertEqual(lf(1.5, 6.0, 1, 0), ("casa", 1.5, False))    # com favorito, tudo como antes
        self.assertEqual(aovivo.lado_favorito(CFG, None, 0, 1), (None, None, False))

    def test_confirmacao_no_intervalo(self):
        p = {"evento_id": "k1", "esporte": "Futebol", "tipo": "Intervalo", "mercado": "totals", "selecao": "Over 2.5", "sport_key": "soccer_epl", "ev": .05, "idade_justa": 300,
             "jogo": "Arsenal x Chelsea", "casa_time": "Arsenal", "fora_time": "Chelsea", "inicio": self.ini, "odd": 2.0, "stake": 50, "minuto": 45, "placar_alerta": "0 x 0"}
        with mock.patch.object(confirmar.bot, "contra_aberta", lambda *a: None):
            self.assertEqual(confirmar.tentar(CFG, [(p, [("x", False)])], []), [])
        self.assertIn("só para Over 1.5", p["confirmacao"])
        p.update(tipo="Over à frente", selecao="Over 1.5")
        with mock.patch.object(confirmar.bot, "contra_aberta", lambda *a: None):
            self.assertEqual(confirmar.tentar(CFG, [(p, [("x", False)])], []), [])   # não gasta crédito nem volta para a aposta cheia
        self.assertFalse([c for c in self.q if c.endswith("/odds")])


if __name__ == "__main__":
    unittest.main()
