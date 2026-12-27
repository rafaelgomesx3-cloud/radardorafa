"""E-mail de aviso só ao dono (aviso_dono.py) quando uma fonte para."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import json
import unittest
from unittest import mock

import aovivo
import aviso_dono
import espn


class Aviso(unittest.TestCase):
    def test_sem_segredo_nao_envia(self):
        with mock.patch.object(aviso_dono, "enviar", mock.Mock(side_effect=AssertionError)), mock.patch.dict(espn._EST, {"nivel": 1}):
            aovivo.avisar_fontes()

    def test_bloqueio_vai_por_email_e_falha_tenta_de_novo(self):
        pedidos, cair = [], [True]

        def abrir(req, timeout=0):
            if cair[0]:
                raise OSError("rede")
            pedidos.append(json.loads(req.data))
            return io.BytesIO(b"{}")
        with mock.patch.dict(aviso_dono.os.environ, {"RESEND_KEY": "x", "AVISO_EMAIL": "dono@exemplo.com"}), \
                mock.patch.object(aviso_dono.urllib.request, "urlopen", abrir), mock.patch.dict(espn._EST, {"nivel": 1, "seguidas": 3, "avisado": False}):
            aovivo.avisar_fontes()
            cair[0] = False
            for _ in range(3):
                aovivo.avisar_fontes()
        self.assertEqual([(p["to"], p["subject"]) for p in pedidos], [(["dono@exemplo.com"], "Radar do Rafa · ESPN recusou o robô")])


if __name__ == "__main__":
    unittest.main()
