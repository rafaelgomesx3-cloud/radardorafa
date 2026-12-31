"""Liga Saudita: cada clube com o nome de cada fonte, sem confundir um "Al" com outro, e a liga em todos os pontos do projeto."""
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
import analista  # noqa: E402
import bot  # noqa: E402
import coletor  # noqa: E402
import contexto  # noqa: E402
import ponte  # noqa: E402

SK = "soccer_saudi_arabia_pro_league"
# ESPN (base), Unibet, bet365 (MoviOdds), API-Football
CLUBES = [("Abha", "Abha", "Abha", "Abha"), ("Al Ahli", "Al Ahli Jeddah", "Al Ahli Jeddah", "Al-Ahli Jeddah"), ("Al Diriyah", "Al Draih", "Al Draih", "Al-Diriyah"),
          ("Al Ettifaq", "Al Ettifaq (KSA)", "Al Ittifaq Dammam", "Al-Ettifaq"), ("Al Faisaly", "Al Faisaly (KSA)", "Al Faisaly Harmah", "Al-Faisaly FC"),
          ("Al Fateh", "Al Fateh", "Al Fateh SC", "Al-Fateh"), ("Al Fayha", "Al Feiha", "Al Feiha", "Al-Fayha"), ("Al Hazem", "Al Hazem", "Al Hazm", "Al-Hazm"),
          ("Al Hilal", "Al Hilal", "Al Hilal Riyadh", "Al-Hilal Saudi FC"), ("Al Ittihad", "Al Ittihad (KSA)", "Al Ittihad Jeddah", "Al-Ittihad FC"),
          ("Al Khaleej", "Al Khaleej Saihat", "Al Khaleej Saihat", "Al Khaleej Saihat"), ("Al Kholood", "Al-Kholood", "Al Kholood", "Al Kholood"),
          ("Al Nassr", "Al Nassr", "Al-Nassr Riyadh", "Al-Nassr"), ("Al Qadsiah", "Al Qadisiya", "Al Qadisiya Al Khubar", "Al-Qadisiyah FC"), ("Al Riyadh", "Al Riyadh", "Al Riyadh", "Al Riyadh"),
          ("Al Shabab", "Al Shabab", "Al Shabab Riyadh", "Al Shabab"), ("Al Taawoun", "Al Taawon Buraidah", "Al Taawon Buraidah", "Al Taawon"), ("Neom SC", "Neom SC", "Neom SC", "NEOM")]


class Saudita(unittest.TestCase):
    def test_todo_nome_de_toda_fonte_acha_o_clube_certo(self):
        for casar in (analista.casar, contexto.achar):
            for i in range(4):
                for k in range(4):
                    lista = [c[k] for c in CLUBES]
                    for c in CLUBES:
                        self.assertEqual(casar(c[i], lista), c[k], (casar.__name__, c[i]))

    def test_clubes_diferentes_nunca_casam(self):
        for casar in (analista.casar, contexto.achar):
            for a in CLUBES:
                for b in CLUBES:
                    if a is not b:
                        self.assertFalse([(x, y) for x in a for y in b if casar(x, [y])])

    def test_acrescimo_do_primeiro_tempo(self):
        import canto_limite as cl
        v = lambda liga, m: {"min": m, "liga": liga, "placar": [1, 0]}
        p = lambda liga, m, t: cl._acrescimo_api(v(liga, m), t, [("gol", 10, 0, 600)])[0]
        self.assertAlmostEqual(p("Liga Saudita", 39, "1T") - p("Série sem ajuste", 39, "1T"), .6, 1)
        self.assertAlmostEqual(p("Liga Saudita", 85, "FT") - p("Série sem ajuste", 85, "FT"), .4, 1)

    def test_outras_ligas_nao_mudam(self):
        self.assertEqual(analista.casar("Wolverhampton", ["Wolves", "Watford"]), "Wolves")
        self.assertEqual(analista.casar("Real Madrid", ["Real Madrid CF", "Atletico Madrid"]), "Real Madrid CF")
        for t in ("Alaves", "Alanyaspor", "Almeria", "Real Madrid", "Al Ain"):
            self.assertIs(__import__("nomes").saudita(t, ["Al Ahli"]), False)

    def test_numero_da_liga_so_vale_com_o_pais_certo(self):
        for pais in ("Saudi-Arabia", "Saudi Arabia"):
            self.assertEqual(ponte.liga({"league": {"id": 307, "country": pais}}), SK)
        self.assertIsNone(ponte.liga({"league": {"id": 307, "country": "Kuwait"}}))
        self.assertIsNone(ponte.liga({"league": {"id": 307}}))
        self.assertEqual(ponte.liga({"league": {"id": 39}}), "soccer_epl")

    def test_liga_em_todos_os_pontos(self):
        l = next(x for x in coletor.LIGAS if x[3] == SK)
        self.assertEqual((l[1], l[2]), (10419, "football/saudi_arabia/professional_league"))
        self.assertEqual(ponte.LIGAS[307], SK)
        self.assertEqual(analista.ESPN[SK], "soccer/ksa.1")
        self.assertEqual(bot.PAIS_LIGA[SK], "sa")
        self.assertIn(f'"{SK}": "sa"', (RAIZ / "web" / "index.html").read_text(encoding="utf-8"))
        self.assertTrue((RAIZ / "web" / "bandeiras" / "sa.svg").exists())
        self.assertNotIn(SK, coletor.COPAS)
        self.assertEqual(len(coletor.COPAS), 11)
        self.assertIn("soccer_fa_cup", coletor.COPAS)          # tinha ficado de fora quando a lista mudou de tamanho


if __name__ == "__main__":
    unittest.main()
