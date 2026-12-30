"""Caça ao valor: só anota, só gasta quando as outras casas veem 5%+, e respeita a cota e os intervalos."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import os
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import caca
import fluxo
import movi
import nba_creditos
import propline
import teste_movi

E = {"id": 7, "homeName": "Portland Trail Blazers", "awayName": "Brooklyn Nets"}
CASAS = ("unibet", "pinnacle", "fanduel", "draftkings", "betway")


def jogos(alvo):
    h = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    m = lambda l: {"key": "totals", "last_update": h, "outcomes": [{"name": "Over", "point": l, "price": -115}, {"name": "Under", "point": l, "price": -115}]}
    return [{"id": "a", "home_team": E["homeName"], "away_team": E["awayName"], "commence_time": h, "bookmakers": [{"key": k, "markets": [m(alvo if k == "unibet" else 246.5)]} for k in CASAS]}]


class Caca(unittest.TestCase):
    def setUp(self):
        self.regs, self.lidas, self.pode = [], [], True
        caca._ULT.update(lida=None, t=-1e9)
        caca._PERGUNTOU.clear()
        for m in (mock.patch.dict(os.environ, {"MOVIODDS_KEY": "x", "LINHAS_PASTA": "x"}), mock.patch.object(nba_creditos, "VIVOS", [(E, 36.0, 90, 88)]), mock.patch.dict(propline._COPIA, {}, clear=True),
                  mock.patch.object(propline, "COM_CANDIDATAS", [True]), mock.patch.object(fluxo, "caca", self.regs.extend), mock.patch.object(movi, "sobra", lambda *a, **k: self.pode),
                  mock.patch.object(movi, "_ler", lambda sk, caca=False: (self.lidas.append(caca), teste_movi.resp())[1])):
            m.start()
            self.addCleanup(m.stop)

    def volta(self, alvo, cfg=None):
        propline._COPIA["basketball_nba", "x", ()] = (time.monotonic(), jogos(alvo))
        return caca.rodar({"caca_sombra": True} if cfg is None else cfg)

    def test_pergunta_e_anota(self):
        self.assertEqual(self.volta(248.5), 1)
        r = self.regs[0]
        self.assertEqual((r["selecao"], r["casa"], self.lidas), ("Under 248.5", "unibet", [True]))
        self.assertTrue(r["mercado"] >= .05 and r["bet365"] >= .05)
        self.assertEqual(self.volta(248.5), 0)                     # logo em seguida: não repete
        caca._ULT["t"] = -1e9
        self.assertEqual(self.volta(248.5), 0)                     # mesmo jogo e mercado: só depois de 2 min
        self.assertEqual(len(self.lidas), 1)

    def test_nao_gasta_a_toa(self):
        self.assertEqual(self.volta(246.5), 0)                     # sem valor
        self.assertEqual(self.volta(270.5), 0)                     # valor demais: odd velha
        self.assertEqual(self.volta(248.5, {}), 0)
        self.pode = False
        self.assertEqual(self.volta(248.5), 0)                     # cota do dia no fim
        self.assertEqual(self.lidas, [])

    def test_erro_nao_derruba(self):
        with mock.patch.object(movi, "preco", lambda *a: 1 / 0):
            self.assertEqual(self.volta(248.5), 0)


if __name__ == "__main__":
    unittest.main()
