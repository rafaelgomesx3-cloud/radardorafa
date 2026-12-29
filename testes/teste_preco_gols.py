"""Preço dos gols (precificação de 29/12/2026): ajuste por quantidade, e o mesmo gol com o mesmo preço nas duas contas."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest

import aovivo


class Preco(unittest.TestCase):
    def test_mesmo_gol_mesmo_preco(self):
        for minuto in (46, 55, 65):
            for o in (.4, .55, .7):
                self.assertAlmostEqual(aovivo.chance_over15(minuto, 1, o), aovivo.chance_mais(1, minuto, o), places=9)

    def test_ajuste_pequeno_e_so_para_cima_no_over(self):
        for minuto in range(10, 81, 5):
            for o in (.35, .55, .8):
                for n, teto in ((1, .015), (2, .015)):
                    d = aovivo.chance_mais(n, minuto, o) - aovivo.chance_mais(n, minuto, o, ajuste=False)
                    self.assertTrue(0 < d < teto, (n, minuto, o, d))
                self.assertEqual(aovivo.chance_mais(3, minuto, o), aovivo.chance_mais(3, minuto, o, ajuste=False))

    def test_ordem_das_chances(self):
        for minuto in (10, 45, 80):
            p = [aovivo.chance_mais(n, minuto, .55) for n in (1, 2, 3, 4)]
            self.assertEqual(p, sorted(p, reverse=True))


if __name__ == "__main__":
    unittest.main()
