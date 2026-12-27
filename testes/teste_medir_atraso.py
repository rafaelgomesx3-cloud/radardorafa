"""Medidor do atraso da ESPN: acha o jogo, para no fim e acaba na 1ª recusa."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import espn
import medir_atraso as m


def _ficha(acabou):
    st = [{"name": k, "displayValue": "3"} for k in m.CAMPOS]
    return {"header": {"competitions": [{"status": {"displayClock": "10'", "type": {"state": "in", "completed": acabou}},
                                         "competitors": [{"homeAway": "home", "score": "1", "team": {"id": "1"}}, {"homeAway": "away", "score": "0", "team": {"id": "2"}}]}]},
            "boxscore": {"teams": [{"team": {"id": "1"}, "statistics": st}, {"team": {"id": "2"}, "statistics": st}]},
            "commentary": [{"time": {"displayValue": "9'"}, "text": "Attempt", "play": {"wallclock": "x"}}, {"text": "sem hora"}]}


PLACAR = {"events": [{"id": "77", "competitions": [{"competitors": [{"homeAway": "home", "team": {"displayName": "Casa"}}, {"homeAway": "away", "team": {"displayName": "Fora"}}]}]}]}


class Atraso(unittest.TestCase):
    def rodar(self, respostas):
        pedidos = []

        def abrir(url, *a, **k):
            pedidos.append(url)
            r = respostas[min(len(pedidos), len(respostas)) - 1]
            if isinstance(r, int):
                raise urllib.error.HTTPError(url, r, "x", {}, None)
            if isinstance(r, Exception):
                raise r
            return json.dumps(r).encode()
        conta = {"ok": 0, "recusas": 0, "falhas": 0, "poupadas": 0}
        with tempfile.TemporaryDirectory() as p, mock.patch.object(m.analista, "_abrir", abrir), mock.patch.object(m, "ARQ", os.path.join(p, "a.jsonl")), \
                mock.patch.dict(espn._EST, {"seguidas": 0, "nivel": 0, "ate": 0.0, "proxima": 0.0}), mock.patch.object(espn, "PC", [False]), \
                mock.patch.object(espn, "_contas", lambda: conta), mock.patch.object(espn, "INTERVALO", [0]):
            espn._COPIA.clear()
            try:
                m.main("Casa", datetime.now(timezone.utc).isoformat(), dormir=lambda s: None)
            finally:
                espn._COPIA.clear()
                self.pedidos = len(pedidos)
                self.linhas = [json.loads(x) for x in Path(m.ARQ).read_text(encoding="utf-8").splitlines()] if os.path.exists(m.ARQ) else []

    def test_le_ate_o_fim(self):
        self.rodar([PLACAR, _ficha(False), TimeoutError(), _ficha(False), _ficha(True)])
        self.assertEqual((self.pedidos, len(self.linhas)), (5, 3))
        self.assertEqual((self.linhas[0]["stats"]["c"]["shotsOnTarget"], self.linhas[0]["placar"]), ("3", {"c": "1", "f": "0"}))

    def test_primeira_recusa_acaba(self):
        for codigo in (403, 429):
            with self.assertRaises(m.Recusa):
                self.rodar([PLACAR, _ficha(False), codigo, _ficha(True)])
            self.assertEqual(self.pedidos, 3)
        with self.assertRaises(m.Recusa):
            self.rodar([403, PLACAR])
        self.assertEqual(self.pedidos, 1)

    def test_nao_roda_no_pc(self):
        with mock.patch.object(espn, "PC", [True]), self.assertRaises(SystemExit):
            m.main("Casa", "2026-12-27T16:30:00Z")


if __name__ == "__main__":
    unittest.main()
