"""Economia de consultas à ESPN em modo sombra (sombra_espn.py): só anota."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aovivo_nba as n
import economia
import sincronia
import sombra_espn as s

F = {"chutes_c": 5, "chutes_f": 3, "gol_c": 2, "gol_f": 1}
E = lambda c, f, **k: {"ult3_casa": c, "ult3_fora": f, "amostra_min": 3, "pior": {"home": 0, "away": 0}, **k}


class Sombra(unittest.TestCase):
    def setUp(self):
        self.velho = True
        for d in (s._JOGO, s._DIAS):
            d.clear()
        p = mock.patch.object(economia, "preco_velho", lambda *a: self.velho)
        p.start()
        self.addCleanup(p.stop)

    def g(self, e):
        return s._DIAS[economia._dia()][e]

    def fut(self, t, minuto=20, per="FIRST_HALF", corre=True, **k):
        s.futebol({}, 7, per, minuto, corre, {**F, **k}, t)
        return s._JOGO["7"]["motivo"]

    def test_futebol_uma_por_minuto_so_com_preco_velho(self):
        self.assertEqual([bool(self.fut(t)) for t in (0, 25, 50, 75, 100)], [False, True, True, False, True])
        self.velho = False
        self.assertIsNone(self.fut(125))
        self.assertEqual(self.g("futebol")["lidas"], 6)
        self.fut(125)  # a mesma leitura, reaproveitada: não conta de novo
        self.assertEqual(self.g("futebol")["lidas"], 6)

    def test_fim_dos_tempos_e_intervalo(self):
        self.assertEqual([self.fut(t, 42) for t in (0, 25)], [None, None])
        self.assertEqual([self.fut(t, 45, corre=False) for t in (50, 75, 200)], [None, "intervalo", "intervalo"])
        self.assertEqual([self.fut(t, 88, "SECOND_HALF") for t in (900, 925)], [None, None])

    def test_futebol_alerta_em_risco_so_se_os_chutes_mudaram(self):
        a = {"esporte": "Futebol", "evento_id": "k7", "jogo": "A x B", "selecao": "Over 1.5"}
        self.fut(0)
        self.fut(25)
        s.conferir([a])
        self.assertNotIn("em risco", self.g("futebol"))
        self.fut(50, chutes_c=6)
        s.conferir([a])
        self.assertEqual((self.g("futebol")["alertas"], len(self.g("futebol")["em risco"])), (2, 1))

    def test_regra_dos_45_segundos(self):
        a = {"esporte": "Futebol", "evento_id": "k7", "jogo": "A x B", "selecao": "Over 1.5"}
        self.velho = False
        for t, x in ((0, 5), (30, 6), (60, 6), (90, 6)):
            self.fut(t, chutes_c=x)
            s.conferir([a])
        g = self.g("futebol")
        self.assertEqual((g["regra dos 45 s dispensaria"], len(g["em risco com 45 s"])), (2, 1))  # aos 30 s mudou; aos 90 s, não
        self.assertNotIn("em risco", g)  # com preço novo a outra regra lê tudo

    def test_basquete_espn_e_a_referencia(self):
        s.basquete(9, 20, E(8, 2), E(8, 4), False, True, 0)
        s.basquete(9, 21, E(12, 0), E(7, 0), False, False, 25)
        s.basquete(9, 22, E(5, 5), None, True, True, 50)
        s.basquete(9, 23, E(5, 5, fonte="placar"), None, True, True, 75)  # sem a ESPN não há o que comparar
        g = self.g("basquete")
        self.assertEqual((g["lidas"], g["dispensaria: nenhuma aposta com valor"], g["comparadas"], g["soma do erro (pontos)"], g["decisão diferente"]), (3, 1, 2, 7, 1))

    def test_basquete_com_valor_na_volta_nao_corre_risco(self):
        a = {"esporte": "Basquete", "evento_id": "k9", "jogo": "A x B", "selecao": "A +5"}
        s.basquete(9, 20, E(8, 2), None, False, True, 0)
        s.basquete(9, 21, E(8, 2), None, False, True, 25)
        s.conferir([a])
        s.basquete(9, 21.2, E(8, 2), None, True, True, 25)  # mesma leitura, mas agora há valor
        s.conferir([a])
        self.assertEqual(len(self.g("basquete")["em risco"]), 1)

    def test_monitor_da_nba_chama_a_sombra(self):
        with mock.patch.dict(n.PONTOS, {5: [(27, 60, 60), (30, 75, 62)]}, clear=True), mock.patch.dict(n.ESPN_ID, {5: "99"}), \
                mock.patch.dict(sincronia._ESPN, {"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=99": (10.0, "")}):
            n._sombra({}, 5, 30, 13, 48, E(9, 2), None, [("spreads", "", "A +1", 1.9, 0.55, 0.5, "home")])
        g = self.g("basquete")
        self.assertEqual((g["comparadas"], g["soma do erro (pontos)"], g["decisão diferente"]), (1, 6, 1))

    def test_erro_nao_atrapalha_e_grava(self):
        s.futebol({}, 1, "FIRST_HALF", None, None, F, 5)
        s.conferir([None])
        self.fut(0)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(s, "ARQ", Path(d) / "x.json"):
            s.gravar()
            self.fut(100)
            s.gravar()
            self.assertEqual(json.loads(s.ARQ.read_text(encoding="utf-8"))[economia._dia()]["futebol"]["lidas"], 2)
            self.assertIn("futebol: 2 leituras", s.resumo())


if __name__ == "__main__":
    unittest.main()
