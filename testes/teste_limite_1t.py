"""Over limite do 1º tempo, dos 15 aos 33', com os critérios do over limite do 2º tempo (pedido do usuário, 28/12/2026)."""
import apoio
import json
import unittest
from unittest import mock

import aovivo

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
FORTE = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 4, "chutes_f": 2, "gol_c": 1, "gol_f": 1, "cantos_c": 0, "cantos_f": 0}


class Limite1T(unittest.TestCase):
    def rodar(self, minuto=25, placar=(0, 0), mom=FORTE, odd=None, cfg=CFG, av=None, periodo="FIRST_HALF", over25=.55, correndo=True):
        self.lidas = []
        linha = sum(placar) + .5
        odd = odd or round(1.08 / aovivo.chance_1t(25, .55), 2)
        ev = {"event": {"id": 7, "homeName": "Arsenal", "awayName": "Chelsea", "start": "2027-01-05T14:00:00Z"},
              "liveData": {"matchClock": {"minute": minuto, "periodId": periodo, "running": correndo}, "score": {"home": str(placar[0]), "away": str(placar[1])}}}
        K = {"gols": {}, "gols_1t": {linha: {"Over": odd, "Under": 1.7}, linha + 1: {"Over": 3.4, "Under": 1.3}}}
        fav = {"x": {"casa": "Arsenal", "fora": "Chelsea", "odd_casa": 2.4, "odd_fora": 3.0, "over25": over25}}
        with mock.patch.object(aovivo, "_liga_de", lambda e: "Premier League"), mock.patch.object(aovivo, "momento", lambda *a, **k: mom), \
                mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: self.lidas.append(i) or K):
            return aovivo._limite_1t(cfg, {"events": [ev]}, fav, [] if av is None else av)

    def test_chance_calibrada(self):
        for t, p in ((15, .61), (18, .58), (21, .54), (27, .45), (30, .40), (33, .35)):
            self.assertAlmostEqual(aovivo.chance_1t(t, .55), p, delta=.006)

    def test_alerta(self):
        for placar, sel in (((0, 0), "Over 0.5"), ((1, 0), "Over 1.5"), ((2, 0), "Over 2.5")):
            (x, m), = self.rodar(placar=placar)
            self.assertEqual((x["mercado"], x["selecao"], x["limite_1t"], x["sem_pinnacle"], x["stake"]), ("gols_1t", sel, True, True, 50.0))
            self.assertTrue(.05 <= x["ev"] <= .15)
        self.assertIn("SÓ NO 1º TEMPO", " ".join(t for t, _ in m))
        self.assertIn("odd mínima", " ".join(t for t, _ in m))
        self.assertEqual([len(self.rodar(minuto=t, odd=round(1.08 / aovivo.chance_1t(t, .55), 2))) for t in (15, 22, 33)], [1, 1, 1])

    def test_nao_alerta(self):
        for k in ({"minuto": 14}, {"minuto": 34}, {"mom": None}, {"mom": dict(FORTE, chutes_c=3)}, {"mom": dict(FORTE, verm_f=1)}, {"placar": (3, 0)}, {"periodo": "SECOND_HALF"},
                  {"correndo": False}, {"over25": None}, {"cfg": dict(CFG, limite_1t=False)}, {"av": ["7|gols_1t|Over|0-0"]}):
            self.assertEqual(self.rodar(**k), [], k)
            self.assertEqual(self.lidas, [], k)              # fora do método: nem consulta a odd
        for p in (1.03, 1.20):                               # odd sem valor, ou boa demais para ser verdade
            self.assertEqual(self.rodar(odd=round(p / aovivo.chance_1t(25, .55), 2)), [], p)

    def test_um_por_placar(self):
        av = []
        self.assertEqual([len(self.rodar(av=av)), len(self.rodar(av=av)), len(self.rodar(av=av, placar=(1, 0)))], [1, 0, 1])


if __name__ == "__main__":
    unittest.main()
