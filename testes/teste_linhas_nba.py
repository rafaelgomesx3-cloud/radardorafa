"""Linhas do basquete ao vivo: o que é gravado, quando grava, e que nada é gravado (nem muda) fora do GitHub."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import linhas_nba as l

E = {"id": 7, "homeName": "Boston Celtics", "awayName": "Miami Heat", "start": "2026-12-26T01:00:00Z"}
AG = datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc)  # 23h de 25/12 em Brasília
P = lambda o=1.9: {"totals": {220.5: {"over": o, "under": 1.92}, 230.5: {"over": 2.6, "under": 1.5}}, "spreads": {-3.5: {"home": 1.9, "away": 1.95}}, "h2h": {"home": 1.6, "away": 2.4}}
OF = {"totals": {220.5: {"Over": 1.8, "Under": 2.0}, 221.5: {"Over": 1.9, "Under": 1.9}}, "spreads": {}, "h2h": {"Boston Celtics": 1.62, "Miami Heat": 2.3}}


class Linhas(unittest.TestCase):
    def setUp(self):
        l.ULTIMA.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"LINHAS_PASTA": self.tmp.name, "GITHUB_RUN_ID": "99"})
        p.start()
        self.addCleanup(p.stop)

    def nota(self, dec=17.2, pin=None, of=OF, cfg=None):
        l.anotar(cfg or {}, E, "NBA", dec, True, (44, 40), pin or P(), of, 34, "copia", AG)

    def lidas(self):
        a = Path(self.tmp.name) / "2026-12-25" / "99.jsonl"
        return [json.loads(x) for x in a.read_text(encoding="utf-8").splitlines()] if a.exists() else []

    def test_conteudo(self):
        self.nota()
        r = self.lidas()[0]
        self.assertEqual(r["pin"], {"total": [220.5, 1.9, 1.92], "hcp": [-3.5, 1.9, 1.95], "venc": [1.6, 2.4]})
        self.assertEqual(r["uni"], {"total": [221.5, 1.9, 1.9], "hcp": None, "venc": [1.62, 2.3]})
        self.assertEqual(r["uni_igual"], {"total": [220.5, 1.8, 2.0], "hcp": None})
        self.assertEqual((r["min"], r["placar"], r["idade"], r["t"]), (17.2, [44, 40], 34, "2026-12-26T02:00:00Z"))

    def test_quando_grava(self):
        self.nota(); self.nota(17.6)                      # mesmo minuto, mesmo preço: 1 linha
        self.assertEqual(len(self.lidas()), 1)
        self.nota(17.8, P(1.85))                          # preço novo da Pinnacle
        self.nota(18.1, P(1.85))                          # minuto novo
        self.nota(19.1, P(1.85), None)                    # sem Unibet e sem preço novo: nada
        self.nota(19.2, P(1.8), None)                     # sem Unibet, mas Pinnacle nova
        self.nota(19.4, P(1.8))                           # a Unibet apareceu no mesmo minuto
        self.assertEqual([x["min"] for x in self.lidas()], [17.2, 17.8, 18.1, 19.2, 19.4])
        self.assertIsNone(self.lidas()[3]["uni"])

    def test_so_total_da_chave_paga(self):
        self.nota(pin={"totals": P()["totals"]})
        self.assertIsNone(self.lidas()[0]["pin"]["venc"])

    def test_desligado_ou_no_pc(self):
        self.nota(cfg={"linhas_nba": False})
        with mock.patch.dict(os.environ):
            del os.environ["LINHAS_PASTA"]
            self.nota()
        self.assertEqual(list(Path(self.tmp.name).iterdir()), [])

    def test_erro_nao_derruba(self):
        self.nota(pin={"totals": {220.5: "x"}})
        self.assertEqual(self.lidas(), [])

    def test_monitor_grava(self):  # ligado de verdade no aovivo_nba: a mesma simulação da projeção, agora com a pasta definida
        import teste_projecao
        t = teste_projecao.Projecao()
        com = t.rodar(teste_projecao.CFG)[0]
        arqs, nossa = ([a for a in Path(self.tmp.name).rglob("*.jsonl") if ("justa" in a.parts) == x] for x in (False, True))
        self.assertEqual((len(arqs), len(nossa)), (1, 1))                      # e a odd justa pela nossa conta (odd_propria.py), à parte
        r = json.loads(arqs[0].read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((r["placar"], r["fonte"], r["uni_igual"]["total"][0]), ([50, 46], "copia", r["pin"]["total"][0]))
        with mock.patch.dict(os.environ):
            del os.environ["LINHAS_PASTA"]
            self.assertEqual([x[1] for x in com], [x[1] for x in t.rodar(teste_projecao.CFG)[0]])  # alertas iguais


if __name__ == "__main__":
    unittest.main()
