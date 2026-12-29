"""Gatilho da EuroLeague: a nossa conta escolhe o minuto e 1 crédito busca a Pinnacle. Só anota, com teto por dia, e nunca atrapalha o monitor."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import bot
import confirmar
import el_gatilho as g

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "api_key": "x", "el_gatilho": True, "el_gatilho_dia": 2}
AGORA = datetime.now(timezone.utc)
CASA, FORA = "Real Madrid", "Olympiacos"


def jogo(i=5):
    return {"id": i, "homeName": CASA, "awayName": FORA, "start": (AGORA - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}


class Gatilho(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pedidos, self.preco, self.teto = [], (1.75, 2.15), 10
        for m in (mock.patch.object(g, "ARQ", Path(tmp.name) / "g.json"), mock.patch.object(confirmar, "ARQ", Path(tmp.name) / "c.json"), mock.patch.object(confirmar, "tetos", lambda c, u: (self.teto, 0, 2)),
                  mock.patch.object(confirmar, "evento_api", lambda c, p, t: {"id": "ev"}), mock.patch.dict(confirmar._PAUSA, {"ate": 0.0}), mock.patch.dict(confirmar._COTA, {"pago": None}), mock.patch.object(bot, "_get", self.get)):
            m.start()
            self.addCleanup(m.stop)
        self.of = {"spreads": {-3.5: {"home": 2.0, "away": 1.8}}, "totals": {}, "h2h": {}, "parciais": {(0, "home"): {80.5: {"Over": 1.95, "Under": 1.85}}}}

    def get(self, cam, q):
        self.pedidos.append(q["markets"])
        a, b = self.preco
        return {"bookmakers": [{"key": "pinnacle", "markets": [{"key": "alternate_spreads", "last_update": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "outcomes": [{"name": CASA, "point": -3.5, "price": a}, {"name": FORA, "point": 3.5, "price": b}]}]}]}, "400", "100"

    def olhar(self, dec=31, i=5, cfg=CFG):
        return g.olhar(cfg, jogo(i), dec, (62, 56), self.of, (82.5, 77), (82, 76.5))

    def test_um_credito_no_minuto_certo(self):
        self.assertEqual((self.olhar(20), self.olhar(38), self.pedidos), (0, 0, []))
        self.assertEqual(self.olhar(31), 2)
        self.assertEqual(self.pedidos, ["alternate_spreads"])            # pontos de um time não gasta
        self.assertEqual(self.olhar(33), 0)                              # o mesmo jogo não repete
        d = {p["mercado"]: p for p in g.ler()}
        self.assertEqual((d["spreads"]["selecao"], d["spreads"]["pinnacle"], d["pontos_time"]["pinnacle"]), (f"{CASA} -3.5", "confirma", "não consultada"))
        self.assertEqual({p["resultado"] for p in d.values()}, {"pendente"})
        self.assertIn("Pinnacle: confirma", g.resumo())

    def test_nega_teto_do_dia_e_cota(self):
        self.preco = (2.15, 1.75)
        for i in (1, 2, 3):
            self.olhar(i=i)
        self.assertEqual([p["pinnacle"] for p in g.ler() if p["mercado"] == "spreads"], ["nega", "nega", "sem crédito"])
        self.assertEqual((len(self.pedidos), confirmar._uso()["usadas"]), (2, 2))
        self.teto = 0
        self.olhar(i=4, cfg={**CFG, "el_gatilho_dia": 9})
        self.assertEqual(len(self.pedidos), 2)

    def test_erro_nao_atrapalha(self):
        with mock.patch.object(bot, "_get", side_effect=OSError("x?apiKey=segredo")):
            self.assertEqual(self.olhar(), 2)
        self.assertNotIn("segredo", g.ARQ.read_text(encoding="utf-8"))
        with mock.patch.object(g, "candidatas", side_effect=RuntimeError):
            self.assertEqual(self.olhar(i=8), 0)
        self.assertEqual(self.olhar(i=9, cfg={**CFG, "el_gatilho": False}), 0)


if __name__ == "__main__":
    unittest.main()
