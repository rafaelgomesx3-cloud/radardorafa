"""Odd justa pela nossa conta (sombra): a conta, a gravação só na pasta privada e nada de consulta ou alerta."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aovivo
import odd_propria

E = {"id": 7, "homeName": "Toronto Raptors", "awayName": "Houston Rockets", "start": "2026-12-28T23:00:00Z"}
P = {"totals": {230.5: {"over": 1.9, "under": 1.95}}, "spreads": {-3.5: {"home": 1.9, "away": 1.95}}, "h2h": {}}
OF = {"totals": {228.5: {"Over": 1.87, "Under": 1.87}}, "spreads": {-4.5: {"home": 1.87, "away": 1.87}}, "h2h": {}}


class Justa(unittest.TestCase):
    def setUp(self):
        odd_propria._ULT.clear()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)

    def linhas(self):
        return [json.loads(x) for a in self.pasta.rglob("*.jsonl") for x in a.read_text(encoding="utf-8").splitlines()]

    def test_conta(self):
        c = odd_propria.chance_basquete
        self.assertEqual((c("total", 228.5, 228.5, 2), c("hcp", 4.5, -4.5, 2)), (.5, .5))          # no centro: 50%
        self.assertGreater(c("total", 236, 228.5, 3), c("total", 236, 228.5, 1))                    # a mesma folga vale mais no fim
        self.assertAlmostEqual(c("total", 228.5 + 13.3, 228.5, 2), .8413, places=3)                 # um desvio
        self.assertGreater(c("hcp", 8, -4.5, 2), .5)
        self.assertLess(c("hcp", 2, -4.5, 2), .5)
        self.assertEqual([odd_propria.margem("total", q) for q in (0, 1, 3, 4, 5)], [18.1, 15.5, 9.5, 4.7, 4.7])

    def test_euroleague_tem_margem_propria(self):
        m, c = odd_propria.margem, odd_propria.chance_basquete
        self.assertEqual([m("hcp", q, True) for q in (0, 1, 2, 3, 4)], [11.1, 10.3, 9.1, 7.3, 3.7])
        self.assertTrue(all(m(k, q / 4, True) < m(k, q / 4) for k in ("total", "hcp") for q in range(2, 16)))
        self.assertGreater(c("total", 160, 160, 2, True), .5)                                       # a projeção de pontos sai baixa: soma 1
        self.assertEqual(c("hcp", 4.5, -4.5, 2, True), .5)

    def test_mista_fica_entre_as_duas(self):
        m = odd_propria.mista
        self.assertEqual(m(.5, 1.87, 1.87), .5)
        self.assertTrue(.5 < m(.7, 1.87, 1.87) < .7)
        self.assertAlmostEqual(m(.7, 1.87, 1.87) + m(.3, 1.87, 1.87), 1, places=3)                    # os dois lados somam 100%
        self.assertTrue(.5 < m(1, 1.87, 1.87) < 1)

    def test_grava_so_com_a_pasta_privada_e_a_cada_2_minutos(self):
        b = lambda dec, cfg={}, res=(116, 112): odd_propria.basquete(cfg, E, "NBA", dec, (60, 58), 48, P, OF, 30, (116, 114), res)
        with mock.patch.dict(os.environ):
            os.environ.pop("LINHAS_PASTA", None)
            self.assertEqual(b(24), 0)
        with mock.patch.dict(os.environ, LINHAS_PASTA=str(self.pasta)):
            self.assertEqual((b(24, {"justa_sombra": False}), b(24), b(25), b(26), b(28.5, res=None)), (0, 2, 0, 2, 1))
        x = self.linhas()[0]
        self.assertEqual((x["merc"], x["uni"], x["pin"], x["centro"]), ("total", [228.5, 1.87, 1.87], [230.5, 1.9, 1.95], 230))
        self.assertTrue(.5 < x["mista"] < x["nossa"])

    def test_pontos_de_um_time(self):
        of = dict(OF, parciais={(0, "home"): {115.5: {"Over": 1.87, "Under": 1.87}}, (0, "away"): {112.5: {"Over": 1.9, "Under": 1.85}}, (1, "home"): {55.5: {"Over": 1.9, "Under": 1.85}}})
        P2 = dict(P, times={"home": {115.5: {"over": 1.95, "under": 1.88}}, "away": {}})
        with mock.patch.dict(os.environ, LINHAS_PASTA=str(self.pasta)):
            self.assertEqual(odd_propria.basquete({}, E, "NBA", 24, (60, 58), 48, P2, of, 30, (118, 112), None), 3)          # total e os dois times
        c, f = (next(x for x in self.linhas() if x["merc"] == m) for m in ("time_casa", "time_fora"))
        self.assertEqual((c["uni"], c["pin"], c["centro"], f["pin"]), ([115.5, 1.87, 1.87], [115.5, 1.95, 1.88], 118, None))
        self.assertTrue(f["nossa"] < .5 < c["nossa"])
        ch = odd_propria.chance_basquete
        self.assertAlmostEqual(ch("time", 80 + 7.9 - .5, 80, 2, True), .8413, places=3)                                       # EuroLeague: soma 0,5
        self.assertTrue(all(odd_propria.margem("time", q / 4, el) < odd_propria.margem("total", q / 4, el) for q in range(17) for el in (False, True)))

    def test_futebol(self):
        ev = {"id": 1, "homeName": "A", "awayName": "B"}
        K = {"gols": {.5: {"Over": 1.01, "Under": 9}, 1.5: {"Over": 1.5, "Under": 2.5}, 2.5: {"Over": 2.0, "Under": 1.8}, 3.0: {"Over": 1.9, "Under": 1.9}}}
        with mock.patch.dict(os.environ, LINHAS_PASTA=str(self.pasta)):
            f = lambda o25: odd_propria.futebol({}, ev, "Premier League", 40, 1, 0, K, {"gols": {2.5: {"over": 2.1, "under": 1.8}}, "idade": 20}, o25, aovivo.chance_mais)
            self.assertEqual((f(None), f(.55), f(.55)), (0, 1, 0))
        x = self.linhas()[0]
        self.assertEqual((x["uni"][0], x["pin"], x["nossa"]), (2.5, [2.5, 2.1, 1.8], round(aovivo.chance_mais(2, 40, .55), 4)))

    def test_erro_nao_derruba(self):
        with mock.patch.dict(os.environ, LINHAS_PASTA=str(self.pasta)):
            self.assertEqual((odd_propria.basquete({}, {}, "NBA", 24, (0, 0), 48, None, None, 0, None, None), odd_propria.futebol({}, {}, "", 1, 0, 0, {"gols": None}, {}, .5, None)), (0, 0))


if __name__ == "__main__":
    unittest.main()
