"""Unibet como reserva dos resultados do futebol, só com a ESPN falhando (analista._futebol_reserva)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import copy
import json
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

import analista
import coletor
import espn
import fotos_cantos as f

INI = "2027-01-05T10:00:00Z"  # "agora" nos testes: 05/01/2027 15:00 UTC
JOGO = {"77": {"jogo": "Fulham x Brighton", "liga": "Premier League", "inicio": INI, "1T": {"placar": [0, 1], "cantos": [2, 3], "min": 45, "parado": True, "ok": True},
               "FT": {"placar": [1, 2], "cantos": [4, 7], "min": 95, "parado": True, "ok": True}}}


def aposta(mercado="totals", selecao="Over 2.5", **k):
    return {"sport_key": "soccer_epl", "evento_id": "k77", "inicio": INI, "casa_time": "Fulham", "fora_time": "Brighton", "mercado": mercado,
            "selecao": selecao, "resultado": "pendente", **k}


class Reserva(unittest.TestCase):
    def setUp(self):
        self.erro, self.corpo = 403, {"events": []}
        self.placar = {"d": copy.deepcopy(JOGO), "mudou": False}
        est = {"seguidas": 0, "nivel": 0, "ate": 0.0, "proxima": 0.0, "avisado": False}
        for alvo, nome, v in ((f, "_PLACAR", self.placar), (espn, "_EST", est), (espn, "_COPIA", {}), (espn, "FALHAS", [0]), (coletor, "_SAUDE", {}),
                              (espn, "INTERVALO", [0]), (analista, "_abrir", self.abrir)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def abrir(self, url, *a):
        if self.erro:
            raise urllib.error.HTTPError(url, self.erro, "", {}, None)
        return json.dumps(self.corpo).encode()

    def test_com_a_espn_recusando_liquida_pela_unibet(self):
        for m, s, r in (("totals", "Over 2.5", "ganhou"), ("h2h", "Brighton", "ganhou"), ("spreads", "Fulham +1", "anulada"), ("btts", "Sim", "ganhou"),
                        ("gols_1t", "Over 1.5", "perdeu"), ("escanteios", "Under 11.5", "ganhou"), ("escanteios_time", "Fulham Over 4.5", "perdeu"),
                        ("escanteios_1t", "Over 4.5", "ganhou")):
            p = aposta(m, s)
            self.assertEqual(analista.resultado_espn(p)[1], r, m)
            self.assertEqual(p["fonte_resultado"], "Unibet")

    def test_espn_respondendo_manda_ela(self):
        self.erro = None  # respondeu, mas não tem o jogo: não é falha
        p = aposta()
        self.assertIsNone(analista.resultado_espn(p))
        self.assertNotIn("fonte_resultado", p)

    def test_regras_de_seguranca(self):
        def sem(**k):
            self.assertIsNone(analista.resultado_espn(aposta(**k)))
        self.placar["d"]["77"]["FT"]["ok"] = False  # o fim do jogo não foi visto
        sem()
        self.placar["d"] = copy.deepcopy(JOGO)
        sem(casa_time="Everton")  # outro jogo
        sem(inicio="2027-01-04T10:00:00Z")  # outro dia
        sem(mercado="finalizacoes", selecao="Over 20.5")  # a Unibet não dá esse número
        self.placar["d"]["77"]["1T"]["ok"] = False
        sem(mercado="gols_1t", selecao="Over 0.5")
        self.placar["d"] = {}
        sem()

    def test_espera_2h30_do_inicio(self):
        espn._EST["seguidas"] = 3
        for h, m, tem in ((12, 20, False), (12, 40, True)):
            self.assertEqual(bool(analista._futebol_reserva(aposta(), datetime(2027, 1, 5, h, m, tzinfo=timezone.utc))), tem)

    def test_falha_passageira_espera_6h(self):
        for h, tem in ((15, False), (17, True)):
            self.assertEqual(bool(analista._futebol_reserva(aposta(), datetime(2027, 1, 5, h, tzinfo=timezone.utc))), tem)

    def test_nba_nao_usa_a_unibet(self):
        self.assertIsNone(analista.resultado_espn(aposta(sport_key="basketball_nba")))


if __name__ == "__main__":
    unittest.main()
