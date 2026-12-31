"""ver_ao_vivo.py: mostra a estatística do jogo em andamento e gasta no máximo 2 pedidos."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ver_ao_vivo  # noqa: E402


def jogo(stats=True):
    st = lambda c: [{"type": "Corner Kicks", "value": c}, {"type": "Total Shots", "value": 6}, {"type": "Ball Possession", "value": "50%"}]
    return {"league": {"id": 307, "country": "Saudi-Arabia"}, "fixture": {"id": 9, "date": "2026-12-31T13:10:00+00:00", "status": {"short": "2H", "elapsed": 60}},
            "teams": {"home": {"id": 1, "name": "Al-Ettifaq"}, "away": {"id": 2, "name": "Al-Fayha"}}, "goals": {"home": 1, "away": 0},
            "events": [{"type": "subst", "detail": "Substitution 1", "time": {"elapsed": 55}, "team": {"id": 1}}],
            "statistics": [{"team": {"id": 1}, "statistics": st(2)}, {"team": {"id": 2}, "statistics": st(4)}] if stats else []}


class Ver(unittest.TestCase):
    def rodar(self, js):
        with mock.patch.object(ver_ao_vivo.api_futebol, "pegar", side_effect=[js, js]) as p, contextlib.redirect_stdout(io.StringIO()) as t:
            ver_ao_vivo.main(307)
        return p.call_count, t.getvalue()

    def test_mostra_o_que_veio(self):
        n, t = self.rodar([jogo()])
        self.assertEqual(n, 2)
        self.assertIn("cantos_c=2", t)
        self.assertIn("sub 1", t)

    def test_sem_estatistica_diz_nenhuma(self):
        self.assertIn("estatística: NENHUMA", self.rodar([jogo(False)])[1])

    def test_sem_jogo_gasta_um_pedido(self):
        self.assertEqual(self.rodar([])[0], 1)


if __name__ == "__main__":
    unittest.main()
