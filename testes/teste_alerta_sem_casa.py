"""Os alertas do Telegram não citam a Unibet (pedido do usuário, 27/12/2026). A casa segue na planilha."""
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).parent.parent
sys.path.insert(0, str(RAIZ))
import aovivo  # noqa: E402


class SemCasa(unittest.TestCase):
    def test_alerta_ao_vivo(self):
        t = "\n".join(x for x, _ in aovivo._msg({"banca": 1000, "fracao_kelly": 0.25}, "Gols", "Premier League", "A", 1, 0, "B", 60, "Over 2.5", 1.9, 0.56, 0.06, "pressão"))
        self.assertIn("➡️ Over 2.5 @ 1.90 · mín", t)
        self.assertNotIn("unibet", t.lower())

    def test_nenhuma_linha_de_aposta_cita_a_casa(self):
        for arq in ("aovivo.py", "aovivo_nba.py", "tenis.py", "bot.py", "canto_limite.py"):
            for l in (RAIZ / arq).read_text(encoding="utf-8").splitlines():
                if "➡️" in l:
                    self.assertIsNone(re.search(r"\(Unibet|\(Kambi", l), l)


if __name__ == "__main__":
    unittest.main()
