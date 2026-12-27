"""Tênis só nos torneios grandes (pedido do usuário, 27/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from unittest import mock

import coletor
import tenis

SIM = ["Grand Slam · US Open", "Grand Slam · US Open Women", "Grand Slam · Australian Open", "Grand Slam · French Open Women", "Grand Slam · Wimbledon",
       "ATP Australian Open", "WTA Australian Open", "ATP Roland-Garros - R1", "ATP · Indian Wells", "WTA · Indian Wells", "ATP Miami - R2", "ATP · Monte-Carlo",
       "ATP · Monte Carlo", "WTA · Madrid", "ATP · Rome", "ATP · Toronto", "WTA · Montréal", "WTA · Cincinnati", "ATP · Shanghai", "ATP · Paris", "WTA · Doha",
       "WTA · Dubai", "WTA · Beijing", "WTA · Wuhan", "ATP · ATP Finals", "WTA · WTA Finals", "ATP Finals - Group Stage"]
NAO = ["United Cup · Men Singles", "United Cup Women Singles - Round Robin", "Exhibition · Six Kings Slam", "ITF Men · Antalya", "ITF Women · Madrid", "UTR Pro Tennis Series · USA - Waco",
       "ATP · Dubai", "ATP · Doha", "ATP · Beijing", "WTA · Paris", "WTA · Shanghai", "ATP Challenger · Miami", "Challenger · Rome", "WTA 125 · Paris", "WTA 125K · Doha 125",
       "ATP · Brisbane", "WTA · Adelaide", "ATP · Cyprus Open", "ATP · Next Gen ATP Finals", "Grand Slam Qual. · Australian Open", "WTA Australian Open - Qualifiers",
       "ATP Miami Doubles - R1", "Grand Slam · Wimbledon Boys", "ATP · Season Bets", "ATP · Davis Cup Finals", ""]


class Torneios(unittest.TestCase):
    def test_lista(self):
        self.assertEqual([t for t in SIM if not tenis.coberto(t)], [])
        self.assertEqual([t for t in NAO if tenis.coberto(t)], [])
        self.assertTrue(tenis.fora_do_banco("ATP · Brisbane"))

    def test_aposta_de_campeao_nao_e_jogo(self):
        d = {"events": [{"event": {"id": 1, "name": "Australian Open 2027", "state": "NOT_STARTED", "start": "2027-01-17T00:00:00Z", "path": [{"englishName": "Tennis"}, {"englishName": "Grand Slam"}, {"englishName": "Australian Open"}]}}]}
        with mock.patch.object(coletor, "_json", lambda u: d):
            self.assertEqual((tenis.kambi_tenis(), tenis.kambi_tenis(ao_vivo=True), tenis.agenda._TENIS), ([], [], []))

    def test_pinnacle_so_le_os_cobertos(self):
        lidas = []
        ligas = [{"id": 1, "name": "ATP Australian Open", "matchupCount": 9}, {"id": 2, "name": "United Cup", "matchupCount": 9}, {"id": 3, "name": "WTA Miami", "matchupCount": 0}]
        with mock.patch.object(coletor, "_json", lambda u: ligas), mock.patch.object(coletor, "pinnacle", lambda i: lidas.append(i) or {}):
            tenis.pinnacle_tenis()
        self.assertEqual(lidas, [1])


if __name__ == "__main__":
    unittest.main()
