"""cantos_pre.py: guarda as linhas de escanteio de antes do jogo, tudo da Liga Saudita, o total nas ligas das duas contas, e só com a pasta privada."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cantos_pre  # noqa: E402

SK = "soccer_saudi_arabia_pro_league"
ITEM = {"fixture": {"id": 7, "date": "2026-12-31T15:10:00+00:00"}, "update": "2026-12-31T14:00:00+00:00", "bookmakers": [
    {"name": "Bet365", "bets": [{"name": "Corners Over Under", "values": [{"value": "Over 9.5", "odd": "1.90"}, {"value": "Under 9.5", "odd": "1.90"}]}, {"name": "Goals Over/Under", "values": []}]},
    {"name": "1xBet", "bets": [{"name": "Corners Over Under", "values": [{"value": "Over 9.5", "odd": "2.50"}]}]}]}


class CantosPre(unittest.TestCase):
    def setUp(self):
        cantos_pre._ULT.clear()
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def lidas(self):
        return [json.loads(l) for a in Path(self.d.name).rglob("*.jsonl") for l in a.read_text(encoding="utf-8").splitlines()]

    def test_grava_so_escanteio_e_so_quando_muda(self):
        with mock.patch.dict(os.environ, {"LINHAS_PASTA": self.d.name}):
            self.assertEqual([cantos_pre.anotar(SK, [ITEM]) for _ in range(2)], [1, 0])
            outro = copy.deepcopy(ITEM)
            outro["bookmakers"][0]["bets"][0]["values"][0]["odd"] = "1.95"
            self.assertEqual(cantos_pre.anotar(SK, [outro]), 1)
        r = self.lidas()
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0]["casas"], {"Bet365": {"Corners Over Under": [["Over 9.5", None, "1.90"], ["Under 9.5", None, "1.90"]]}})

    def test_nada_sem_pasta_ou_em_outra_liga(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("LINHAS_PASTA", None)
            self.assertEqual(cantos_pre.anotar(SK, [ITEM]), 0)
        with mock.patch.dict(os.environ, {"LINHAS_PASTA": self.d.name}):
            self.assertEqual([cantos_pre.anotar(s, [ITEM]) for s in ("soccer_usa_mls", "soccer_epl")], [0, 0])     # liga sem finalizações; item sem a Pinnacle

    def test_outras_ligas_guardam_so_o_das_duas_contas(self):
        x = copy.deepcopy(ITEM)
        x["bookmakers"][0]["bets"].append({"name": "Corners 1x2", "values": [{"value": "Home", "odd": "1.90"}]})
        x["bookmakers"].append({"name": "Pinnacle", "bets": [{"name": "Match Winner", "values": [{"value": "Home", "odd": "2.10"}]},
                                                             {"name": "Goals Over/Under", "values": [{"value": "Over 2.5", "odd": "1.95"}, {"value": "Over 3.5", "odd": "3.10"}]}]})
        with mock.patch.dict(os.environ, {"LINHAS_PASTA": self.d.name}):
            self.assertEqual([cantos_pre.anotar("soccer_epl", [x], times={7: ["A", "B"]}) for _ in range(2)], [1, 0])
        r, = self.lidas()
        self.assertEqual((r["times"], r["casas"]), (["A", "B"], {"Bet365": {"Corners Over Under": [["Over 9.5", None, "1.90"], ["Under 9.5", None, "1.90"]]},
                                                                "jogo": {"Match Winner": [["Home", "2.10"]], "Goals Over/Under": [["Over 2.5", "1.95"]]}}))

    def test_dado_quebrado_nao_derruba(self):
        with mock.patch.dict(os.environ, {"LINHAS_PASTA": self.d.name}):
            self.assertEqual(cantos_pre.anotar(SK, [{"bookmakers": ITEM["bookmakers"]}]), 0)


if __name__ == "__main__":
    unittest.main()
