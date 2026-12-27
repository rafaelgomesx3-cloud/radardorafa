"""Times com nome diferente na Unibet e na ESPN (26/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest

import analista
import contexto
import nomes

LIGAS = (("Anderlecht", "Antwerp", "Cercle Brugge KSV", "Club Brugge", "KV Kortrijk", "Racing Genk", "Royal Charleroi SC", "Standard Liege", "Waasland-Beveren"),
         ("Athletic Club", "Atlético Madrid", "Racing Santander", "Real Madrid"), ("FC Cologne", "Bayern Munich", "SC Freiburg"), ("Stade Rennais", "Brest", "Lens"),
         ("C.D. Nacional", "Sporting CP", "Santa Clara"),
         ("Heart of Midlothian", "Hibernian", "Celtic", "Rangers", "Dundee United"), ("Olympiacos", "Panathinaikos", "Olympique Lyonnais"))


class Nomes(unittest.TestCase):
    def test_fixos(self):
        for uni, espn in nomes.FIXOS:
            op = next(list(x) for x in LIGAS if espn in x)
            self.assertEqual((contexto.achar(uni, op), analista.casar(uni, op, 0.8)), (espn, espn))
            self.assertIsNone(contexto.achar(uni, [o for o in op if o != espn]))   # sem o certo, não inventa outro

    def test_os_outros_seguem_iguais(self):
        for uni, espn in (("Cercle Brugge", "Cercle Brugge KSV"), ("Club Brugge", "Club Brugge"), ("Standard de Liège", "Standard Liege"), ("Royal Antwerp FC", "Antwerp")):
            self.assertEqual(contexto.achar(uni, list(LIGAS[0])), espn)
        self.assertEqual(contexto.achar("Real Madrid", list(LIGAS[1])), "Real Madrid")


if __name__ == "__main__":
    unittest.main()
