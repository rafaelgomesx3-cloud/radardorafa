"""Over de gols pela nossa conta, meio a meio com a odd da Unibet, nos jogos com pressão em que a Pinnacle não confirmou (pedido do usuário, 28/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from unittest import mock

import aovivo
import odd_propria
import teste_favorito_atras as base  # o módulo, para não repetir os testes dele aqui

CFG, MORNO = base.CFG, base.MORNO

FORTE = dict(MORNO, chutes_c=4, chutes_f=0, gol_c=2)


class Lidos(dict):
    """Jogos que a volta já leu na Unibet (o monitor limpa a lista no começo de cada volta)."""
    def clear(self):
        pass


class OddPropriaFutebol(unittest.TestCase):
    def rodar(self, lidos=(7,), **k):
        with mock.patch.object(aovivo, "_K_VOLTA", Lidos.fromkeys(lidos)):
            return base.FavoritoAtras().rodar(**{"odd": 2.4, "placar": (1, 0), "pin": None, "mom": FORTE, "kambi": 1.92, **k})

    def test_alerta_e_marca(self):
        (x, m), = self.rodar()
        p = aovivo.chance_mais(1, 58, .55)
        self.assertEqual((x["selecao"], x["odd_propria"], x["sem_pinnacle"], x["stake"]), ("Over 1.5", True, True, 50.0))
        self.assertAlmostEqual(x["chance_propria"], p, places=3)
        self.assertLess(1 / x["odd_justa"], x["chance_propria"])                       # a chance usada é a mista, menor que a nossa sozinha
        self.assertGreaterEqual(x["ev"] if x["ev"] < 1 else x["ev"] / 100, .03)
        t = " ".join(a for a, _ in m)
        self.assertIn("junto com a odd da casa", t)
        self.assertNotIn("Unibet", t)
        self.assertGreater(p, .5)

    def test_nao_alerta(self):
        nada = lambda x: [a for a, _ in x if a.get("odd_propria")]
        for k in ({"cfg": dict(CFG, odd_propria_futebol=False)}, {"mom": MORNO}, {"mom": dict(FORTE, verm_f=1)}, {"mom": None}, {"placar": (3, 0)}, {"kambi": 1.52}, {"minuto": 81}, {"minuto": 9}, {"lidos": ()}):
            self.assertEqual(nada(self.rodar(**k)), [], k)

    def test_pinnacle_confirmando_segue_como_antes(self):
        a = self.rodar(pin=(1.75, 2.12))
        self.assertEqual([x.get("odd_propria") for x, _ in a], [None])

    def test_um_por_placar(self):
        av = []
        self.assertEqual([len(self.rodar(av=av)), len(self.rodar(av=av))], [1, 0])

    def test_mista_mais_exigente_que_a_nossa(self):
        self.assertLess(odd_propria.mista(.6, 1.87, 1.87) * 1.87 - 1, .6 * 1.87 - 1)


if __name__ == "__main__":
    unittest.main()
