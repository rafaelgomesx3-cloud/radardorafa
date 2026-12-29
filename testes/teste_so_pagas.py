"""Só fonte paga (29/12/2026): nada sai para Unibet, Pinnacle, ESPN, The Odds API, OddsPapi, SportsAPI, NBA e EuroLeague. Futebol e NBA ao vivo seguem."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import unittest
import urllib.request
from unittest import mock

import analista
import bot
import coletor
import fontes
import lesoes_nba
import nba_pre
import oddspapi
import sombra_nba
import sportsapi
import volta

BASE = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))


class SoPagas(unittest.TestCase):
    def setUp(self):
        self.saiu = []

        def abrir(u, *a, **k):
            self.saiu.append(getattr(u, "full_url", u))
            raise OSError("teste")
        for m in (mock.patch.object(urllib.request, "urlopen", abrir), mock.patch.object(bot, "CACHE", mock.Mock()), mock.patch.dict(os.environ, {"ODDS_API_KEY": "x", "ODDSPAPI_KEY": "x", "SPORTSAPI_KEY": "x"})):
            m.start()
            self.addCleanup(m.stop)
        self.addCleanup(lambda: [x.__setitem__(0, False) for x in (fontes.LIGADO, fontes.SO_PAGAS, fontes.BASQ_ATUAL)])
        self.cfg = {**BASE, "fontes_diretas": False, "so_fontes_pagas": True, "nba_pre_oddspapi": False, "el_creditos": False, "basquete_atual": True, "aovivo_euroleague": True, "api_key": "x"}
        fontes.ligar(self.cfg)

    def test_nenhuma_gratis_sai(self):
        for u in ("https://site.api.espn.com/apis/x", "https://live.euroleague.net/api/Header?gamecode=1", "https://api-live.euroleague.net/v2/x", "https://stats.nba.com/js/x.json"):
            with self.assertRaises(Exception):
                analista._get(u)
        for u in (f"{coletor.PIN}/sports/4/matchups/live", f"{coletor.PIN}/leagues/487/matchups", f"{coletor.KAMBI}/listView/basketball/euroleague/all/all/in-play.json"):
            with self.assertRaises(Exception):
                coletor._json(u)
        with self.assertRaises(coletor.SemLeitura):
            bot._get("/sports", {"apiKey": "x"})
        with self.assertRaises(coletor.SemLeitura):
            nba_pre.agenda("basketball_euroleague")
        with self.assertRaises(coletor.SemLeitura):
            nba_pre.proximos("basketball_nba")                      # o monitor não lê nem a agenda
        self.assertIsNone(oddspapi._get("account"))
        self.assertIsNone(lesoes_nba.relatorio())
        self.assertFalse(sportsapi.chave())
        self.assertEqual((bot.buscar(self.cfg)["erros"], bot.pos_escalacao(self.cfg), sombra_nba.rodar(self.cfg)), ([], 0, 0))
        self.assertEqual(self.saiu, [])

    def test_as_pagas_seguem(self):
        for u in ("https://v3.football.api-sports.io/fixtures", "https://api.balldontlie.io/v1/games", "https://www.football-data.co.uk/mmz4281/2627/E0.csv"):
            fontes.cortar(u)
        self.assertEqual((fontes.LIGADO[0], fontes.BASQ_ATUAL[0], self.cfg["aovivo_euroleague"], self.cfg["nba_ev_rolando"], self.cfg["nba_time_over"], self.cfg["aovivo_confirma_dia"]), (True, False, False, .04, [24, 44], 0))
        self.assertEqual([x[0] for x in volta._itens()], ["Modelo novo", "API-Football", "balldontlie"])

    def test_a_config_publicada(self):
        self.assertTrue(BASE["so_fontes_pagas"])
        self.assertFalse(BASE["fontes_diretas"])


if __name__ == "__main__":
    unittest.main()
