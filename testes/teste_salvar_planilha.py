"""A planilha ao vivo é salva logo depois de um alerta ou resultado, sem salvar à toa (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aovivo


class Salvar(unittest.TestCase):
    def test_so_quando_muda(self):
        with tempfile.TemporaryDirectory() as t:
            arq = Path(t) / "p.json"
            grava = lambda *r: arq.write_text(json.dumps([{"evento_id": f"k{i}", "selecao": "Over 1.5", "detectada": "x", "resultado": x} for i, x in enumerate(r)]), encoding="utf-8")
            with mock.patch.object(aovivo, "PLAN_AV", arq), mock.patch.object(aovivo.tenis, "PLAN_AV", Path(t) / "nada.json"), mock.patch.object(aovivo, "_SALVA", [None]):
                grava("pendente")
                self.assertTrue(aovivo.hora_de_salvar({}, 700))
                self.assertFalse(aovivo.hora_de_salvar({}, 120))      # nada mudou
                grava("ganhou")
                self.assertFalse(aovivo.hora_de_salvar({}, 30))       # no máximo uma vez por minuto
                self.assertTrue(aovivo.hora_de_salvar({}, 61))        # resultado
                grava("ganhou", "pendente")
                self.assertTrue(aovivo.hora_de_salvar({}, 61))        # alerta novo
                self.assertFalse(aovivo.hora_de_salvar({}, 599))
                self.assertTrue(aovivo.hora_de_salvar({}, 601))       # a de sempre


if __name__ == "__main__":
    unittest.main()
