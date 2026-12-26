"""Fila da IA (26/12/2026): Groq primeiro, Gemini de reserva; o GPT do GitHub saiu."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from unittest import mock

import analista


class FilaIA(unittest.TestCase):
    def rodar(self, groq, gemini):
        self.uso = []
        with mock.patch.multiple(analista, groq=groq, gemini=gemini, _ia_falhou=set(), _IA_ATE={}, anotar_uso=lambda n, ok, d="": self.uso.append((n, ok))):
            return analista.parecer("x")

    def test_groq_responde(self):
        self.assertEqual(self.rodar(lambda p: ({}, "Groq"), mock.Mock(side_effect=AssertionError))[1], "Groq")
        self.assertEqual(self.uso, [("groq", True)])

    def test_groq_falha_vai_direto_ao_gemini(self):
        for erro in ("HTTP Error 400: Bad Request", "HTTP Error 429: Too Many Requests"):
            self.assertEqual(self.rodar(mock.Mock(side_effect=RuntimeError(erro)), lambda p: ({}, "Gemini"))[1], "Gemini")
            self.assertEqual(self.uso, [("groq", False), ("gemini", True)])

    def test_as_duas_falham(self):
        f = mock.Mock(side_effect=RuntimeError("fora"))
        with self.assertRaises(RuntimeError):
            self.rodar(f, f)


if __name__ == "__main__":
    unittest.main()
