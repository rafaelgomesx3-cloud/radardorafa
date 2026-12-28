"""Remontada no basquete ao vivo: a regra, a maior desvantagem lida dos lances e o alerta inteiro."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import acompanhar
import analista
import aovivo_nba as n
import coletor
import odd_alta
import sincronia

CFG = json.load(open("config.json", encoding="utf-8"))
ST = (datetime.now(timezone.utc) - timedelta(hours=1, minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
esp = lambda casa, fora, pc=0, pf=0: {"ult3_casa": casa, "ult3_fora": fora, "pior": {"home": pc, "away": pf}, "faltas": [], "amostra_min": 3}


class Remontada(unittest.TestCase):
    def setUp(self):
        n.PLACARES.clear()

    def test_regra(self):
        r = lambda dec, dif, e: n.remontada(CFG, 1, dec, dif, 48, e)
        self.assertEqual(r(33, -5, esp(12, 2, pc=-18))[0], "home")
        self.assertEqual(r(33, 5, esp(2, 12, pf=-15))[0], "away")
        for nome, x in {"antes do intervalo": r(20, -5, esp(12, 2, pc=-18)), "fim do jogo": r(45, -5, esp(12, 2, pc=-18)), "longe": r(33, -9, esp(12, 2, pc=-18)), "nunca perdeu por 15": r(33, -5, esp(12, 2, pc=-14)),
                        "sem corrida": r(33, -5, esp(8, 2, pc=-18)), "empatado": r(33, 0, esp(12, 2, pc=-18)), "sem dados": r(33, -5, None)}.items():
            self.assertIsNone(x, nome)

    def test_sem_espn_usa_placares_vistos(self):  # EuroLeague
        n.PLACARES[1] = [(20, -17), (26, -14), (29.8, -6)]
        self.assertEqual(n.remontada(CFG, 1, 30, -5, 40, None)[0], "home")

    def test_maior_desvantagem_dos_lances(self):
        L = lambda q, c, t, v: {"period": {"number": q}, "clock": {"displayValue": c}, "scoringPlay": True, "team": {"id": t}, "scoreValue": v}
        s = {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "1"}}, {"homeAway": "away", "team": {"id": "2"}}]}]}, "plays": [L(1, "9:00", "2", 16), L(2, "9:00", "1", 10), L(3, "9:00", "1", 3)]}
        with mock.patch.dict(n.ESPN_ID, {5: "99"}), mock.patch.object(sincronia, "espn", lambda *a: json.dumps(s)):
            self.assertEqual(n._espn({"id": 5})["pior"], {"home": -16, "away": 0})

    def test_handicap_primeiro(self):
        H = lambda l, odd, pj=0.62: ("spreads", "Handicap", f"Boston Celtics {l:+g}", odd, pj, pj, "home")
        V = ("h2h", "Vencedor", "Boston Celtics", 2.95, 0.36, 0.36, "home")
        f = lambda *c: [x[2] for x in n.opcoes_remontada(CFG, list(c), "home", 5, 0.03, 0.15)]
        self.assertEqual(f(V, H(7.5, 1.68), H(8.5, 1.72)), ["Boston Celtics +8.5"])  # maior EV entre os handicaps
        self.assertEqual(f(V, H(6.5, 1.72)), ["Boston Celtics"])                     # linha perto demais do placar: vencedor
        self.assertEqual(f(V, H(7.5, 1.60)), ["Boston Celtics"])                     # handicap sem valor
        self.assertEqual(f(V, H(9.5, 1.45, 0.72)), ["Boston Celtics"])               # odd abaixo de 1,50
        self.assertEqual(f((*H(7.5, 1.72)[:6], "away")), [])                         # lado contrário

    def rodar(self, odd, e, avisados=None, hcp=None):
        ev = {"event": {"id": 7, "homeName": "Boston Celtics", "awayName": "Miami Heat", "start": ST}, "liveData": {"matchClock": {"minute": 34, "second": 0, "running": False, "periodId": "Q3"}, "score": {"home": "80", "away": "85"}}}
        pin = {("Boston Celtics", "Miami Heat"): {"totals": {}, "spreads": {7.5: {"home": 1.62, "away": 2.4}} if hcp else {}, "h2h": {"home": 2.6, "away": 1.52}, "times": {"home": {}, "away": {}}}}
        of = {"h2h": {"Boston Celtics": odd, "Miami Heat": 1.45}, "totals": {}, "spreads": {7.5: {"home": hcp, "away": 2.1}} if hcp else {}, "parciais": {}}
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.object(n, "_espn", lambda x: e), mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x, url=None: of), mock.patch.object(acompanhar, "basquete", lambda *a: None), mock.patch.object(n, "quase", lambda *a: None), \
                mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), mock.patch.object(n.contexto, "necessidade_nba", lambda t: None):
            return n.checar(CFG, avisados if avisados is not None else [], {})

    def test_alerta_inteiro(self):
        av = []
        al = [x for x in self.rodar(2.95, esp(14, 3, pc=-18), av) if x[0]["tipo"] == "Remontada"]
        self.assertEqual([(p["selecao"], p["odd"], p["stake"]) for p, _ in al], [("Boston Celtics", 2.95, 0.5 * CFG["unidade"])])
        self.assertFalse(odd_alta.barrada(CFG, al[0][0]))
        self.assertFalse([x for x in self.rodar(2.95, esp(14, 3, pc=-18), av) if x[0]["tipo"] == "Remontada"])  # uma vez por jogo

    def test_alerta_com_handicap(self):
        al = [x for x in self.rodar(2.95, esp(14, 3, pc=-18), hcp=1.74) if x[0]["tipo"] == "Remontada"]
        self.assertEqual([(p["mercado"], p["selecao"]) for p, _ in al], [("spreads", "Boston Celtics +7.5")])
        self.assertIn("➡️ Boston Celtics +7.5 @ 1.74", al[0][1][3][0])

    def test_sem_valor_ou_sem_corrida_nao_alerta(self):
        self.assertFalse(self.rodar(2.6, esp(14, 3, pc=-18)))
        self.assertFalse(self.rodar(2.95, esp(6, 5, pc=-18)))


if __name__ == "__main__":
    unittest.main()
