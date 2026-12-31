"""Acréscimo do fim do jogo e rank por campeonato, refeitos em 31/12/2026."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import canto_limite as cl  # noqa: E402
import prioridade as pr  # noqa: E402


def previsto(liga, tempo="FT", minuto=85):
    v = {"id": "x", "min": minuto, "liga": liga, "placar": [1, 0]}
    return cl._acrescimo_api(v, tempo, [("sub", 60, 0, 0), ("amar", 70, 0, 0)])[0]


class AjusteLigas(unittest.TestCase):
    def test_fim_do_jogo(self):
        base = previsto("Süper Lig")
        self.assertAlmostEqual(previsto("Premiership (Escócia)") - base, -.8, places=1)
        self.assertAlmostEqual(previsto("Conference League") - base, -.6, places=1)
        self.assertAlmostEqual(previsto("Liga Saudita") - base, .4, places=1)

    def test_sem_ajuste_nas_outras(self):
        for liga in ("2. Bundesliga", "Taça de Portugal"):
            self.assertEqual(previsto(liga), previsto("Süper Lig"))

    def test_primeiro_tempo_nao_muda(self):
        for liga in ("Premiership (Escócia)", "Conference League"):
            self.assertEqual(previsto(liga, "1T", 39), previsto("Süper Lig", "1T", 39))

    def test_rank(self):
        sa = "soccer_saudi_arabia_pro_league"
        self.assertEqual([v.index(sa) + 1 for v in pr.OVER_LIMITE.values()], [8, 8])
        canto = {"tipo": "Canto limite", "mercado": "escanteios", "sport_key": "soccer_usa_mls"}
        self.assertEqual(pr.campeonato_canto(canto), 2)
        self.assertIsNone(pr.campeonato_canto(dict(canto, sport_key="soccer_brazil_campeonato")))


if __name__ == "__main__":
    unittest.main()
