"""Placa de acréscimos em modo sombra: 1 consulta por jogo e tempo, odd da linha certa e resultado conferido."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import canto_limite
import fotos_cantos
import placa

per = {v: k for k, v in canto_limite.PERIODO.items()}
LIGA = next(iter(canto_limite.SPORT))
K = {"gols": {2.5: {"Over": 5.0}, 3.5: {"Over": 9.0}}, "escanteios": {9.5: {"Over": 2.1}}, "gols_1t": {}, "escanteios_1t": {}}


def jogo(t="FT", m=90, **x):
    return {1: {"id": 1, "liga": LIGA, "jogo": "A x B", "inicio": "2027-01-05T13:00:00Z", "per": per[t], "min": m, "placar": [1, 1], "cantos": [5, 4], "corre": True, **x}}


class Placa(unittest.TestCase):
    def setUp(self):
        p = tempfile.TemporaryDirectory()
        self.addCleanup(p.cleanup)
        for alvo, nome, v in ((placa, "ARQ", Path(p.name) / "p.json"), (canto_limite, "NARRACAO", {1: {"lances": [], "placa": {"FT": (7, time.monotonic())}}})):
            m = mock.patch.object(alvo, nome, v)
            m.start()
            self.addCleanup(m.stop)
        self.consultas = []

    def rodar(self, vistos, prontas=None, cfg=None):
        return placa.rodar(cfg or {}, vistos, prontas or {}, lambda i: self.consultas.append(i) or K)

    def test_so_com_placa_e_jogo_correndo(self):
        for v in (jogo("1T", 45), jogo(m=88), jogo(corre=False)):
            self.assertEqual(self.rodar(v), 0)
        self.assertEqual(self.rodar(jogo(), cfg={"placa_sombra": False}), 0)
        self.assertEqual(self.consultas, [])

    def test_uma_consulta_e_linha_certa(self):
        self.rodar(jogo())
        self.rodar(jogo())
        self.rodar(jogo(m=91))  # sem odds prontas: não consulta de novo
        self.assertEqual(self.consultas, [1])
        self.rodar(jogo(m=92), {1: K})
        p, = placa.ler()
        self.assertEqual([x["min"] for x in p["leituras"]], [90, 92])
        x = p["leituras"][0]
        self.assertEqual((p["placa"], x["gol"]["odd"], x["canto"]["odd"]), (7, 5.0, 2.1))
        self.assertAlmostEqual(x["gol"]["chance"], .21, delta=.03)
        self.assertLess(p["leituras"][1]["gol"]["chance"], x["gol"]["chance"])

    def test_sem_linha_na_unibet(self):
        self.rodar(jogo(placar=[4, 4], cantos=[None, None]))
        x = placa.ler()[0]["leituras"][0]
        self.assertEqual((x["gol"]["odd"], x["gol"]["ev"], x["canto"]["odd"]), (None, None, None))
        self.assertIn("0 de 1", placa.resumo())

    def test_antecipacao(self):
        """Antes da placa só anota o que já foi lido; quando ela sobe, mede a queda da odd no mesmo minuto."""
        canto_limite.NARRACAO[1] = {"lances": [("para", 60, 0, 3600), ("volta", 65, 0, 3960)], "placa": {}, "lida": True}
        self.assertEqual(self.rodar(jogo(m=86)), 0)  # sem odds prontas: não consulta
        self.assertEqual(self.consultas, [])
        self.assertEqual(self.rodar(jogo(m=86), {1: K}), 1)
        self.rodar(jogo(m=88), {1: K})
        x = placa.ler()[0]["leituras"][0]
        self.assertGreaterEqual(x["previsto"], 5)
        self.assertTrue(.2 < x["gol"]["chance"] < .4 and .5 < x["canto"]["chance"] < .9)
        canto_limite.NARRACAO[1]["placa"]["FT"] = (7, time.monotonic())
        depois = {"gols": {2.5: {"Over": 4.0}}, "escanteios": {9.5: {"Over": 1.8}}}
        self.rodar(jogo(m=89), {1: depois})
        p, = placa.ler()
        self.assertEqual((p["placa"], len(p["leituras"]), p["leituras"][-1]["previsto"]), (7, 3, None))
        self.assertIn("5.00 -> 4.00, caiu em 1 de 1", placa.resumo())

    def test_liquida(self):
        self.rodar(jogo())
        s = {"header": {"competitions": [{"status": {"type": {"completed": True}}, "competitors": [{"linescores": [{"displayValue": "1"}, {"displayValue": "1"}, {"displayValue": "2"}]},
             {"linescores": [{"displayValue": "0"}, {"displayValue": "1"}, {"displayValue": "0"}]}]}]}}
        self.assertEqual(placa.gols_do_jogo(s), {"1T": 1, "FT": 3})  # a prorrogação não conta
        with mock.patch.object(analista, "espn_evento", lambda p: ("soccer/x", "9")), mock.patch.object(analista, "_get", lambda u: json.dumps(s)), \
                mock.patch.object(canto_limite, "cantos_do_jogo", lambda s: {"1T": 4, "FT": 9}), mock.patch.object(fotos_cantos, "cantos_vistos", lambda *a: None):
            self.assertEqual(placa.liquidar(datetime(2027, 1, 5, 14, tzinfo=timezone.utc)), 0)
            self.assertEqual(placa.liquidar(datetime(2027, 1, 5, 15, 30, tzinfo=timezone.utc)), 1)
        x = placa.ler()[0]["leituras"][0]
        self.assertEqual((x["gol"]["saiu"], x["canto"]["saiu"]), (True, False))
        self.assertIn("1V 0D, +4.00 un", placa.resumo())

    def test_sem_resultado_nao_fica_pendente_para_sempre(self):
        self.rodar(jogo())
        with mock.patch.object(analista, "espn_evento", lambda p: (None, None)), mock.patch.object(fotos_cantos, "cantos_vistos", lambda *a: None):
            placa.liquidar(datetime(2027, 1, 5, 13, tzinfo=timezone.utc) + timedelta(days=3))
        self.assertEqual(placa.ler()[0]["resultado"], "sem placar")


if __name__ == "__main__":
    unittest.main()
