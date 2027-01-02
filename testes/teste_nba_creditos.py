"""NBA sem o plano de odds: total aos 36, 39 e 42 minutos com os créditos da The Odds API (sem eles, a nossa odd mínima), e pré-jogo só com o OddsPapi (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aovivo_nba
import balldontlie
import bot
import coletor
import el_vivo
import fontes
import nba_creditos as n
import nba_perfil
import nba_pre
import oddspapi
import sem_preco

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "so_fontes_pagas": True, "nba_pre_oddspapi": True, "el_creditos": True, "nba_creditos": True, "sem_odd_varias": True}
z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
C, F = "Toronto Raptors", "Denver Nuggets"


class Base(unittest.TestCase):
    def setUp(self):
        for x in (n._LIDAS, n._FIM, nba_pre._AGENDA, nba_pre._LEIT, balldontlie._FORA_DO_PLANO, fontes._COPIA):
            x.clear()
            self.addCleanup(x.clear)
        n._ODDS.update(t=-1e9, jogos=[])
        el_vivo._ODDS.update(t=-1e9, jogos=[], resta=None)
        self.addCleanup(lambda: el_vivo._ODDS.update(t=-1e9, jogos=[], resta=None))
        self.cfg = {**CFG, "nba_relogio_parado": 0, "nba_hcp_creditos": False, "nba_time_creditos": False}      # esperar o relógio parar tem teste próprio (teste_relogio_parado.py)
        fontes.ligar(self.cfg)
        self.addCleanup(lambda: [x.__setitem__(0, False) for x in (fontes.LIGADO, fontes.SO_PAGAS, fontes.PRE_NBA, fontes.EL_CREDITOS, fontes.NBA_CREDITOS, oddspapi.LIBERADO)])
        self.addCleanup(nba_pre.MODO.__setitem__, 0, None)


class Vivo(Base):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.sem = []
        self.t, self.pagas, self.odd, self.velha, self.jogos, self.erro, self.av = 1000.0, [], (1.95, 1.87), 10, [self.jogo(1, 42)], None, []
        for m in (mock.patch.object(balldontlie, "dia_ao_vivo", lambda d: self.jogos), mock.patch.object(bot, "_get", self.api), mock.patch.object(sem_preco, "ARQ", Path(t.name) / "sp.json"), mock.patch.object(bot, "enviar", lambda c, l, push=None: self.sem.append("\n".join(x for x, _ in l))), mock.patch.dict(os.environ, {"ODDS_API_KEY": "x"}),
                  mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0), mock.patch.object(el_vivo.time, "monotonic", lambda: self.t)):
            m.start()
            self.addCleanup(m.stop)

    def jogo(self, i, dec, pc=100, pf=98):
        q, s = min(int(dec // 12) + 1, 4), round((12 - dec % 12) * 60)
        return {"id": i, "period": q, "time": f"Q{q} {s // 60}:{s % 60:02d}", "status": f"Q{q}", "status_state": "in", "home_team_score": pc, "visitor_team_score": pf, "datetime": "2027-01-06T00:00:00.000Z",
                "home_team": {"full_name": C if i == 1 else "Phoenix Suns"}, "visitor_team": {"full_name": F if i == 1 else "Chicago Bulls"}}

    def api(self, cam, p):
        fontes.cortar(f"{bot.API}{cam}")
        self.pagas.append((cam, p["markets"]))
        if self.erro:
            raise self.erro
        mk = [{"key": "totals", "last_update": z(datetime.now(timezone.utc) - timedelta(seconds=self.velha)), "outcomes": [{"name": "Over", "point": 224.5, "price": self.odd[0]}, {"name": "Under", "point": 224.5, "price": self.odd[1]}]}]
        return [{"id": "a", "commence_time": "2027-01-06T00:00:00Z", "home_team": C, "away_team": F, "bookmakers": [{"key": "unibet_nl", "markets": mk}]}], "300", "0"

    def volta(self, *decs):
        if decs:
            self.jogos = [self.jogo(i + 1, d) for i, d in enumerate(decs)]
        fontes._COPIA.clear()
        al = aovivo_nba.checar(self.cfg, self.av, {})
        self.t += 30
        return al

    def test_alerta_com_a_casa(self):
        self.assertEqual([self.volta(d) for d in (20, 35.5, 38)], [[], [], []])
        self.assertEqual(self.pagas, [])                                       # fora das marcas não gasta
        (p, msg), = self.volta(42.1)
        self.assertEqual(self.pagas, [("/sports/basketball_nba/odds", "totals")])
        self.assertEqual((p["selecao"], p["casa"], p["odd"], p["mercado"], p["evento_id"], p["idade_justa"]), ("Over 224.5", "Unibet", 1.95, "totals", "k1", None))
        self.assertTrue(.05 <= p["ev"] <= .15)
        self.assertIn("(Unibet)", "".join(t for t, _ in msg))
        n._FIM.clear(), n._LIDAS.clear()                                       # turno novo do monitor
        self.assertEqual((self.volta(42.8), len(self.pagas), self.sem), ([], 1, []))

    def test_tres_leituras_no_maximo(self):
        self.odd = (1.6, 2.3)
        for d in (36, 36.6, 39, 39.5, 42, 42.6, 43, 44):
            self.assertEqual(self.volta(d), [])
        self.assertEqual((len(self.pagas), self.sem), (3, []))                 # a casa tinha preço e não pagava: nenhum alerta

    def test_sem_preco_sai_a_nossa_conta(self):
        self.velha = 300
        for d in (36, 39, 42, 42.5, 43, 44):
            self.assertEqual(self.volta(d), [])
        self.assertEqual((len(self.pagas), len(self.sem)), (4, 2))             # uma aos 36 e uma aos 42, com o placar novo
        for x in ("Sem a odd da casa", "Over: ", "Under: ", "No máximo 1 aposta"):
            self.assertIn(x, self.sem[0])
        regs = sem_preco.ler()
        self.assertEqual([r["selecao"].split()[0] for r in regs], ["Over", "Under"] * 2)
        for r in regs:
            self.assertGreaterEqual(r["prob"] * r["odd_minima"], 1.09)

    def test_odd_atrasada_no_fim_nao_segura(self):
        self.odd = (1.6, 2.3)
        self.volta(36), self.volta(39)                                         # tinha preço, sem valor
        self.velha = 300
        self.volta(42), self.volta(42.3)
        self.assertEqual(len(self.sem), 1)

    def test_sem_credito(self):
        el_vivo._ODDS["resta"] = 5
        self.volta(42), self.volta(42.5)
        self.assertEqual((self.pagas, len(self.sem)), ([], 1))

    def test_36_e_39_so_com_a_sobra(self):
        el_vivo._ODDS["resta"] = 5 + n.guardar()
        self.volta(36), self.volta(39)
        self.assertEqual(self.pagas, [])
        self.volta(42)
        self.assertEqual(len(self.pagas), 1)

    def test_dois_jogos_um_credito(self):
        self.volta(42, 42.5)
        self.assertEqual(len(self.pagas), 1)

    def test_sem_perfil_ou_com_recusa(self):
        with mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: None):
            self.assertEqual((self.volta(42), self.pagas), ([], []))
        n._FIM.clear()
        self.erro = urllib.error.HTTPError("x?apiKey=segredo", 429, "não", {}, None)
        self.volta(42), self.volta(42.5)
        self.assertEqual(len(self.pagas), 1)
        self.assertFalse(fontes.ODDS_API[0])

    def test_a_euroleague_guarda_a_parte_da_nba(self):
        self.assertEqual((n.guardar(datetime(2027, 1, 1, tzinfo=timezone.utc)), n.guardar(datetime(2027, 1, 31, 20, tzinfo=timezone.utc))), (233, 8))
        el_vivo._ODDS["resta"] = 5 + n.guardar()
        self.assertEqual((el_vivo._casas(), self.pagas), ([], []))
        self.assertEqual(len(self.volta(42)), 1)                               # a NBA ainda lê
        self.assertEqual(len(self.pagas), 1)

    def test_nunca_pede_o_que_o_plano_nao_tem(self):
        with mock.patch.object(balldontlie, "_abrir", side_effect=AssertionError("odds")):
            self.assertIsNone(balldontlie.odds(1))
            fontes.pre_nba()

    def test_recusa_de_um_dado_nao_para_o_placar(self):
        balldontlie._PEDIDAS.clear()
        balldontlie._EST.update(seguidas=0, ate=0.0, motivo="")
        pedidos = []

        def abrir(u):
            pedidos.append(u)
            if "injuries" in u:
                raise urllib.error.HTTPError(u, 401, "não", {}, None)
            return {"data": [1]}
        with mock.patch.dict(os.environ, {"BALLDONTLIE_KEY": "x"}), mock.patch.object(balldontlie, "_abrir", abrir):
            self.assertIsNone(balldontlie.tudo("/v1/player_injuries"))
            self.assertIsNone(balldontlie.tudo("/v1/player_injuries"))
            self.assertEqual(balldontlie._direto(balldontlie.URL + "?dates[]=x"), [1])
        self.assertEqual(len(pedidos), 2)


class Pre(Base):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.noite = datetime(2027, 1, 6, 0, 0, tzinfo=timezone.utc)
        self.agora, self.papi, self.sem_pin = self.noite - timedelta(minutes=20), [], False
        js = [{"id": 101, "datetime": z(self.noite), "home_team": {"full_name": C}, "visitor_team": {"full_name": F}}]
        vazio = {c: {} for c in ("h2h", "escanteios", "escanteios_1t", "parciais", "btts", "h2h_1t", "spreads_1t")}

        def tudo(cam):
            self.assertNotIn("odds", cam)
            return js

        def get(rota, **p):
            self.assertTrue(oddspapi.LIBERADO[0])
            self.papi.append(p.get("bookmaker", rota))
            if rota == "fixtures":
                return [{"fixtureId": "f1", "participant1Name": C, "participant2Name": F, "startTime": z(self.noite), "tournamentId": 132}]
            if self.sem_pin:
                return None
            o = {"pinnacle": 2.0, "unibet": 2.15, "coolbet": 1.95}[p["bookmaker"]]
            return [{"f1": {**vazio, "totals": {222.5: {"over": o, "under": 1.86}}, "spreads": {}}}]
        for m in (mock.patch.object(nba_pre, "ARQ", Path(t.name) / "n.json"), mock.patch.object(nba_pre, "_agora", lambda: self.agora), mock.patch.object(balldontlie, "tudo", tudo), mock.patch.object(oddspapi, "_get", get),
                  mock.patch.object(oddspapi, "converter", lambda r, por_fixture=False: r[0]), mock.patch.dict(os.environ, {"ODDSPAPI_KEY": "x"}), mock.patch.object(bot, "_get", side_effect=AssertionError("The Odds API")), mock.patch("time.sleep", lambda s: None)):
            m.start()
            self.addCleanup(m.stop)

    def test_pinnacle_e_casas_do_oddspapi(self):
        nba_pre.MODO[0] = "escalacao"
        (pin, casas), = nba_pre.leitura("basketball_nba").values()
        self.assertEqual((pin["casa"], pin["totals"][222.5]["over"]), (C, 2.0))
        self.assertEqual({c: x["totals"][222.5]["over"] for c, x in casas.items()}, {"Unibet": 2.15, "Coolbet": 1.95})
        self.assertEqual([x for x in self.papi if x != "fixtures"], ["pinnacle", "unibet", "coolbet"])
        self.assertFalse(oddspapi.LIBERADO[0])
        nba_pre._LEIT.clear()
        with self.assertRaises(coletor.SemLeitura):                            # uma leitura de perto por dia
            nba_pre.leitura("basketball_nba")

    def test_sem_a_pinnacle_nao_gasta_com_as_casas(self):
        self.sem_pin, nba_pre.MODO[0] = True, "escalacao"
        with self.assertRaises(coletor.EmDescanso):
            nba_pre.leitura("basketball_nba")
        self.assertEqual([x for x in self.papi if x != "fixtures"], ["pinnacle"])


class HandicapComCredito(Vivo):
    """Sem a PropLine, o handicap com a The Odds API, só com o relógio parado (usuário, 31/12/2026)."""
    locals().update({t: None for t in dir(Vivo) if t.startswith("test")})      # os do total já rodam em Vivo
    def setUp(self):
        super().setUp()
        self.cfg = {**self.cfg, "nba_relogio_parado": 30, "nba_hcp_creditos": True}
        n._ODDS_H.update(t=-1e9, jogos=[])
        n._HCP.update(t=-1e9, dia=None, pode=0, n=0)
        self.parado, self.resta, self.hcp = 40, 48, 2.05
        for m in (mock.patch.object(n.propline, "parado_ha", lambda i: self.parado), mock.patch.object(n, "_agora", lambda: datetime(2026, 12, 31, 23, tzinfo=timezone.utc)),
                  mock.patch.object(n, "_centro", lambda cfg, e, merc, *a: 0.0 if merc == "totals" else 6.0), mock.patch.object(aovivo_nba, "fora_do_filtro", lambda *a: False)):
            m.start()
            self.addCleanup(m.stop)

    def api(self, cam, p):
        fontes.cortar(f"{bot.API}{cam}")
        self.pagas.append(p["markets"])
        self.resta -= 1
        agora = datetime.now(timezone.utc)
        mk = [{"key": "spreads", "last_update": z(agora - timedelta(seconds=10)), "outcomes": [{"name": C, "point": -4.5, "price": self.hcp}, {"name": F, "point": 4.5, "price": 1.77}]}] if p["markets"] == "spreads" else []
        return [{"id": "a", "commence_time": "2027-01-06T00:00:00Z", "home_team": C, "away_team": F, "bookmakers": [{"key": "unibet_nl", "markets": mk}]}], str(self.resta), "0"

    def test_alerta_com_a_odd_da_casa_uma_vez(self):
        (p, msg), = self.volta(20)
        self.assertEqual((p["mercado"], p["selecao"], p["odd"], self.pagas), ("spreads", f"{C} -4.5", 2.05, ["spreads"]))
        self.assertIn("Handicap", msg[1][0])
        self.t += 100
        self.assertEqual((self.volta(20), self.pagas), ([], ["spreads"]))                         # já saiu: nem pergunta

    def test_so_com_o_relogio_parado(self):
        self.parado = 14
        self.assertEqual((self.volta(20), self.pagas), ([], []))

    def test_uma_por_minuto_e_um_credito_para_todos(self):
        self.hcp = 1.80
        for _ in range(4):                    # voltas de 30 em 30 s
            self.volta(20, 22)
        self.assertEqual(self.pagas, ["spreads"] * 2)

    def test_deixa_os_creditos_do_total(self):
        self.hcp, guarda = 1.80, el_vivo.RESERVA + n.guardar()
        self.resta = guarda + 4               # último dia do mês: gasta tudo o que não é do total
        for _ in range(20):
            self.volta(20)
            self.t += 60
        self.assertEqual(self.resta, guarda)

    def test_divide_pelos_dias_que_faltam(self):
        self.hcp, el_vivo._ODDS["resta"] = 1.80, 300
        self.resta = 300
        with mock.patch.object(n, "_agora", lambda: datetime(2027, 1, 12, 23, tzinfo=timezone.utc)):
            pode = (300 - el_vivo.RESERVA - n.guardar()) // 20
            for _ in range(20):
                self.volta(20)
                self.t += 60
        self.assertEqual((len(self.pagas), pode > 3), (pode, True))

    def test_com_a_propline_nao_gasta(self):
        with mock.patch.object(n.propline, "ativa", lambda: True), mock.patch.object(n.cota_propline, "nba", lambda *a: (55, 20)), mock.patch.object(n.propline, "casas", lambda *a, **k: []):
            self.volta(20)
        self.assertEqual(self.pagas, [])


class MinimoDoTotal(Vivo):
    for _n in [n_ for n_ in dir(Vivo) if n_.startswith("test_")]:
        locals()[_n] = None

    def test_total_pede_5_e_anota_de_4_a_5(self):
        def um(odd, cfg):
            n._LIDAS.clear(), n._FIM.clear()
            n._ODDS["t"] = -1e9
            self.odd, self.av, feitos = (odd, 1.87), [], []
            with mock.patch.object(n.fluxo, "conta", lambda *a: feitos.append(a[-1])), mock.patch.dict(self.cfg, cfg):
                return self.volta(42.1), feitos
        evs = {o / 100: al[0][0]["ev"] for o in range(170, 215) for al, _ in [um(o / 100, {"nba_total_ev": .04})] if al}
        meio = [o for o, v in evs.items() if .041 < v < .049]
        self.assertTrue(meio, evs)
        al, feitos = um(meio[0], {})
        self.assertEqual((al, "abaixo do mínimo do total" in feitos), ([], True))

    def test_antes_dos_36_pede_8(self):
        ev = {"id": 1, "homeName": C, "awayName": F, "start": "2027-01-06T00:00:00Z"}
        def um(odd, dec, cfg):
            g = {"casa": C, "fora": F, "totals": {224.5: {"over": odd, "under": 1.87}}, "horas": {("totals", 224.5): datetime.now(timezone.utc)}}
            with mock.patch.object(el_vivo, "precos", lambda *a, **k: [("Unibet", g)]):
                r = n.com_preco({**self.cfg, "movi_fonte": False, **cfg}, ev, dec, 60, 58, (113.5, 112.5))[0]
            return [r] if r else []
        def faixa(dec, cfg):
            return {o: al[0][0]["ev"] for o in range(150, 260, 2) for al in [um(o / 100, dec, cfg)] if al}
        livre, no_ar = faixa(30, {"nba_total_ev_cedo": 0}), faixa(30, {"nba_total_ev_cedo": .08})
        self.assertTrue(any(v < .08 for v in livre.values()) and no_ar, (livre, no_ar))
        self.assertEqual(no_ar, {o: v for o, v in livre.items() if v >= .08})
        self.assertEqual(faixa(42.1, {"nba_total_ev_cedo": .08}), faixa(42.1, {"nba_total_ev_cedo": 0}))          # reta final: nada muda


if __name__ == "__main__":
    unittest.main()
