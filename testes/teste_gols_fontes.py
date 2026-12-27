"""Medição de gols, SportsAPI x Unibet: só anota."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import fonte_stats  # noqa: E402
import gols_fontes as gf  # noqa: E402
import sportsapi  # noqa: E402

EV = {"id": 7, "homeName": "A", "awayName": "B"}


class Gols(unittest.TestCase):
    def setUp(self):
        gf._JOGOS.clear(), gf._NOVOS.clear()

    def ler(self, *leituras):
        for fonte, total, t in leituras:
            gf.ver(EV, fonte, total, 30, t)
        return gf._NOVOS

    def test_api_antes_e_depois(self):
        n = self.ler(("api", 0, 0), ("unibet", 0, 0), ("api", 1, 28), ("unibet", 0, 30), ("unibet", 1, 45), ("unibet", 2, 60), ("api", 2, 84))
        self.assertEqual([(x["gol"], x["dif"], x["folga_api"], x["folga_unibet"]) for x in n], [(1, -17, 28, 15), (2, 24, 56, 15)])

    def test_gol_de_antes_de_chegar_nao_conta(self):
        self.assertEqual(self.ler(("unibet", 2, 0), ("api", 1, 5), ("api", 2, 33)), [])

    def test_gol_anulado_e_gol_novo_com_o_mesmo_numero(self):
        n = self.ler(("api", 0, 0), ("unibet", 0, 0), ("api", 1, 28), ("api", 0, 90), ("unibet", 1, 600), ("api", 1, 620))
        self.assertEqual([(x["tipo"], x.get("no_ar"), x.get("dif")) for x in n], [("voltou atrás", 62, None), ("gol", None, 20)])

    def test_sem_placar_e_dois_gols_de_uma_vez(self):
        n = self.ler(("api", 0, 0), ("unibet", 0, 0), ("unibet", None, 10), ("unibet", 2, 20), ("api", 2, 28))
        self.assertEqual([(x["gol"], x["dif"]) for x in n], [(1, 8), (2, 8)])

    def test_ficha_sem_a_lista_de_lances(self):
        n = self.ler(("unibet", 0, 0), ("api", None, 1), ("api", 1, 28), ("unibet", 1, 40), ("api", None, 60), ("api", 1, 90))
        self.assertEqual([(x["tipo"], x["dif"]) for x in n], [("gol", -12)])
        gf._JOGOS.clear(), gf._NOVOS.clear()
        self.assertEqual(self.ler(("unibet", 1, 0), ("api", None, 1), ("api", 1, 28)), [])  # gol de antes de o radar chegar

    def test_sem_lista_nao_e_atraso(self):
        d = {"statistics": [{"key": k, "home": "5", "away": "2"} for k in (sportsapi.CAMPOS["chutes"], sportsapi.CAMPOS["gol"])]}
        self.assertEqual([sportsapi.stats(d)[k] for k in ("gols", "verm")], [None, None])
        d["incidents"] = [{"type": "yellow_card"}, {"type": "goal"}]
        self.assertEqual([sportsapi.stats(d)[k] for k in ("gols", "verm")], [1, 0])

    def test_grava_somando_e_resume(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gf, "ARQ", Path(d) / "g.json"):
            for i in range(2):
                gf._JOGOS.clear()
                self.ler(("api", 0, 0), ("unibet", 0, 0), ("api", 1, 28), ("unibet", 1, 60))
                gf.gravar()
            d = json.loads(gf.ARQ.read_text(encoding="utf-8"))
        self.assertEqual((len(d), gf._NOVOS), (2, []))
        self.assertIn("2 gols", gf.resumo(d)[0])

    def test_erro_na_medicao_nao_derruba_a_leitura(self):
        with mock.patch.object(gf, "ver", side_effect=KeyError("x")):
            fonte_stats._gols(EV, "api", 1, 30, 0)


if __name__ == "__main__":
    unittest.main()
