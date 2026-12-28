"""Teste da The Odds API no futebol: 10 casas num crédito, a Pinnacle escolhida pelo nome e a contagem de quem acompanha a Unibet."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import medir_futebol_api as m
import medir_odds_api

AGORA = datetime.now(timezone.utc)
T = lambda minutos: (AGORA + timedelta(minutes=minutos)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Casas(unittest.TestCase):
    def test_uma_volta_completa(self):
        self.assertEqual((len(medir_odds_api.CASAS), len(set(medir_odds_api.CASAS)), medir_odds_api.CASAS[0]), (10, 10, "pinnacle"))   # 11 casas custariam 2 créditos
        pedidos, foto = [], [0]
        casa = lambda k, over: {"key": k, "markets": [{"key": "totals", "last_update": T(0), "outcomes": [{"name": "Over", "point": 2.5, "price": over}, {"name": "Under", "point": 2.5, "price": 1.9}]}]}

        def get(rota, p):
            pedidos.append((rota, p.get("bookmakers"), p.get("markets")))
            base = {"id": "a", "home_team": "Gil Vicente", "away_team": "Arouca"}
            if rota.endswith("/events"):
                return [base], 100, 0
            if "/events/" in rota:
                return dict(base, bookmakers=[casa("pinnacle", 1.8)]), 100, 0
            foto[0] += 1
            return [dict(base, bookmakers=[casa("betsson", 1.7 + foto[0] / 100), casa("pinnacle", 1.95), {"key": "coolbet", "markets": []}])], 100, 0   # a Pinnacle não vem primeiro
        ev = {"id": 1, "name": "Gil Vicente - Arouca", "homeName": "Gil Vicente", "awayName": "Arouca", "start": T(-20)}
        saida = io.StringIO()
        with mock.patch.object(m.bot, "_get", get), mock.patch.object(m.bot, "carregar_config", lambda: {"api_key": "x"}), mock.patch.object(m.coletor, "_json", lambda *a, **k: {"events": [{"event": ev, "liveData": {}}]}), \
                mock.patch.object(m, "unibet", lambda js: {1: {2.5: (1.8 + foto[0] / 100, 2.0)}}), mock.patch.object(m.aovivo, "pinnacle_ao_vivo", lambda: {}), mock.patch.object(m.time, "sleep", lambda s: None), \
                mock.patch.object(m.sys, "argv", ["x", "soccer_portugal_primeira_liga", "3", "120"]), contextlib.redirect_stdout(saida):
            m.main()
        t = saida.getvalue()
        liga = [p for p in pedidos if p[0].endswith("primeira_liga/odds")]
        self.assertEqual((len(liga), len(liga[0][1].split(",")), liga[0][2]), (3, 10, "totals"))
        self.assertIn("API por liga     [2.5, 1.95, 1.9]", t)
        self.assertIn("'betsson': {'trocas': 2, 'mudou': 2, 'Unibet mudou': 2, 'mudaram juntas': 2, 'mesma linha da Unibet': 3, 'fotos': 3}", t)
        self.assertIn("'pinnacle': {'trocas': 2, 'mudou': 0", t)
        self.assertNotIn("casas: KeyError", t)


if __name__ == "__main__":
    unittest.main()
