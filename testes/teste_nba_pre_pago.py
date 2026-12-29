"""Pré-jogo da NBA com a Pinnacle do OddsPapi e as casas da balldontlie (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import balldontlie
import bot
import coletor
import fontes
import linha_pre
import nba_pre as n
import oddspapi
import volta

SK = "basketball_nba"
z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
NOITE = datetime(2027, 1, 6, 0, 0, tzinfo=timezone.utc)                # 21h de Brasília


class PrePago(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for x in (n._AGENDA, n._LEIT):
            x.clear()
            self.addCleanup(x.clear)
        self.addCleanup(n.MODO.__setitem__, 0, None)
        self.addCleanup(lambda: [x.__setitem__(0, False) for x in (fontes.LIGADO, fontes.SO_PAGAS, fontes.PRE_NBA, oddspapi.LIBERADO)])
        self.cfg = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "so_fontes_pagas": True, "nba_pre_oddspapi": True, "nba_creditos": False}
        fontes.ligar(self.cfg)
        self.t, self.bdl, self.papi, self.dormiu, self.parada, self.falha = NOITE - timedelta(minutes=20), [], [], [], 5, 0
        self.jogos = [{"id": 101, "datetime": z(NOITE), "home_team": {"full_name": "Toronto Raptors"}, "visitor_team": {"full_name": "Denver Nuggets"}},
                      {"id": 102, "datetime": z(NOITE + timedelta(hours=3)), "home_team": {"full_name": "Phoenix Suns"}, "visitor_team": {"full_name": "Chicago Bulls"}}]
        for m in (mock.patch.object(coletor, "AGENDA_LIGAS", Path(t.name) / "a.json"), mock.patch.object(linha_pre, "guardar", lambda *a: None), mock.patch.object(n, "ARQ", Path(t.name) / "n.json"), mock.patch.object(n, "FECHAMENTO", Path(t.name) / "f.json"),
                  mock.patch.object(n, "_agora", lambda: self.t), mock.patch.object(n, "_dormir", self.dormiu.append), mock.patch.object(balldontlie, "tudo", self.tudo), mock.patch.object(oddspapi, "_get", self.get),
                  mock.patch.object(oddspapi, "converter", lambda r, por_fixture=False: r[0]), mock.patch.dict(os.environ, {"ODDSPAPI_KEY": "x"}), mock.patch.object(coletor, "_mistura_nba", lambda c, a, b, p, l, lt, po, i, per: po),
                  mock.patch.object(bot, "_get", side_effect=AssertionError("The Odds API")), mock.patch.object(analista, "lista_nba", side_effect=AssertionError("site da NBA")), mock.patch("time.sleep", lambda s: None)):
            m.start()
            self.addCleanup(m.stop)

    def tudo(self, cam):
        self.bdl.append(cam)
        if self.falha:
            self.falha -= 1
            return None
        if cam.startswith("/v1/games"):
            return self.jogos
        x = {"game_id": 101, "updated_at": z(self.t - timedelta(minutes=self.parada)), "total_value": "221.5", "total_over_odds": -110, "total_under_odds": -110, "spread_home_value": "-3.5", "spread_home_odds": -110, "spread_away_odds": -110}
        return [{**x, "vendor": "betrivers", "alternate_totals": [{"total_value": "222.5", "total_over_odds": 115, "total_under_odds": -140}]}, {**x, "vendor": "bet365"}, {**x, "vendor": "kalshi", "total_over_odds": 400}]

    def get(self, rota, **p):
        self.papi.append(rota)
        self.assertTrue(oddspapi.LIBERADO[0])
        if rota == "fixtures":
            return [{"fixtureId": "f1", "participant1Name": "Toronto Raptors", "participant2Name": "Denver Nuggets", "startTime": z(NOITE), "tournamentId": oddspapi.IDS[SK]}]
        vazio = {c: {} for c in ("h2h", "escanteios", "escanteios_1t", "parciais", "btts", "h2h_1t", "spreads_1t")}
        return [{"f1": {**vazio, "totals": {221.5: {"over": 1.93, "under": 1.93}, 222.5: {"over": 2.0, "under": 1.86}}, "spreads": {-3.5: {"home": 1.92, "away": 1.94}}}}]

    def buscar(self, **k):
        with mock.patch.object(coletor, "datetime", mock.Mock(wraps=datetime, now=lambda tz=None: self.t, fromisoformat=datetime.fromisoformat)), \
             mock.patch.object(bot, "fim_do_dia", lambda c, a=None: self.t + timedelta(hours=12)):
            return coletor.buscar_gratis(self.cfg, so_ligas={"NBA"}, **k)

    def test_acha_valor_na_linha_alternativa(self):
        n.MODO[0] = "escalacao"
        ap, jogos, erros = self.buscar(ate_min=35)
        self.assertEqual((jogos, erros), (1, []))
        self.assertEqual({(a["selecao"], a["casa"], round(float(a["odd"]), 2)) for a in ap}, {("Over 222.5", "BetRivers (EUA)", 2.15)})
        self.assertEqual(self.papi, ["fixtures", "odds-by-tournaments"])
        self.assertNotIn("game_ids[]=102", "".join(self.bdl))                      # só os jogos da vez
        self.assertFalse(oddspapi.LIBERADO[0])
        self.assertEqual(n._ler()[SK]["feitas"][0]["lidos"], 1)

    def test_preco_parado_nao_gasta_a_cota(self):
        self.parada, n.MODO[0] = 90, "escalacao"
        self.assertEqual(self.buscar(ate_min=35)[0], [])
        self.assertEqual((self.papi, n._ler()), ([], {}))

    def test_chave_ocupada_tenta_de_novo(self):
        self.falha, n.MODO[0] = 2, "escalacao"
        self.assertEqual(len(self.buscar(ate_min=35)[0]), 1)
        self.assertEqual(self.dormiu, [25, 25])

    def test_balldontlie_fora_do_ar(self):
        self.falha, n.MODO[0] = 9, "escalacao"
        self.assertEqual(self.buscar(ate_min=35), ([], 0, ["NBA: fonte sem resposta agora"]))
        self.assertIn("NBA", coletor.SEM_REFERENCIA)                               # as já publicadas ficam
        self.assertEqual(self.papi, [])

    def test_o_monitor_nao_le(self):
        self.assertEqual(self.buscar()[0], [])
        self.assertEqual((self.bdl, self.papi), ([], []))

    def test_pos_escalacao_sem_o_site_da_nba(self):
        with mock.patch.object(coletor, "buscar_gratis", return_value=([], 0, [])) as b:
            bot.pos_escalacao(self.cfg, lambda s: self.fail("esperou"), lambda: self.t)
        self.assertTrue(b.called)

    def test_conferencia(self):
        self.assertEqual([x[0] for x in volta._itens()], ["Modelo novo", "API-Football", "balldontlie", "OddsPapi", "EuroLeague"])


if __name__ == "__main__":
    unittest.main()
