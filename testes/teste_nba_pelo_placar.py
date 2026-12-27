"""NBA ao vivo sem a ESPN: últimos 3 min pelo placar da Unibet (aovivo_nba._pelo_placar)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from unittest import mock

import aovivo_nba as n


class PeloPlacar(unittest.TestCase):
    def ler(self, h, dec=None, pre=None):
        with mock.patch.dict(n.PONTOS, {1: h}, clear=True), mock.patch.dict(n.LINHA_PRE, {1: pre} if pre else {}, clear=True):
            return n._pelo_placar(1, h[-1][0] if dec is None and h else dec or 0)

    def test_conta_os_3_minutos(self):
        r = self.ler([(10, 20, 30), (20, 40, 58), (26.6, 60, 66), (27.1, 61, 68), (30, 73, 70)], pre=-4.5)
        self.assertEqual((r["ult3_casa"], r["ult3_fora"], r["amostra_min"], r["linha_pre"], r["faltas"]), (12, 2, 3, -4.5, []))
        self.assertEqual(r["pior"], {"home": -18, "away": -3})

    def test_sem_base_segura_nao_inventa(self):
        for h in ([], [(30, 70, 70)], [(25, 60, 60), (30, 70, 70)], [(28, 60, 60), (30, 70, 70)], [(27, 75, 60), (30, 70, 70)], [(27, 20, 20), (30, 70, 70)]):
            self.assertIsNone(self.ler(h), h)
        self.assertIsNone(self.ler([(27, 60, 60), (30, 70, 70)], dec=31))

    def test_remontada_usa_a_reserva(self):
        h = [(20, 40, 58), (27, 61, 68), (30, 73, 78)]
        with mock.patch.dict(n.PONTOS, {1: h}, clear=True), mock.patch.dict(n.PLACARES, {1: [(t, a - b) for t, a, b in h]}, clear=True):
            r = n._pelo_placar(1, 30)
            self.assertEqual((r["ult3_casa"], r["ult3_fora"], r["pior"]["home"]), (12, 10, -18))
            self.assertIsNone(n.remontada({}, 1, 30, -5, 48, r))  # corrida de só 2 pontos


if __name__ == "__main__":
    unittest.main()
