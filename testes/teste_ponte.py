"""Ponte do modelo de 30/12: as respostas do API-Football e da balldontlie viram o que o radar já lê (Kambi e Pinnacle), sem inventar dado."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import copy
import io
import json
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import api_futebol
import aovivo
import coletor
import ponte

PRE = json.loads((Path(__file__).parent / "amostras" / "api_futebol_pre.json").read_text(encoding="utf-8"))   # Casa Pia x Famalicão, resposta real de 28/12/2026
st = lambda t, **v: {"team": {"id": t}, "statistics": [{"type": k.replace("_", " "), "value": x} for k, x in v.items()]}
FX = {"fixture": {"id": 7, "date": "2026-12-30T18:45:00+00:00", "status": {"short": "2H", "elapsed": 84, "extra": None}}, "league": {"id": 94},
      "teams": {"home": {"id": 1, "name": "Casa Pia"}, "away": {"id": 2, "name": "Famalicao"}}, "goals": {"home": 1, "away": 0},
      "statistics": [st(1, Total_Shots=12, Shots_on_Goal=4, Corner_Kicks=5, Ball_Possession="55%", Red_Cards=None), st(2, Total_Shots=7, Shots_on_Goal=None, Corner_Kicks=3)],
      "events": [{"time": {"elapsed": 45, "extra": 2}, "team": {"id": 1}, "type": "Goal", "detail": "Normal Goal"},
                 {"time": {"elapsed": 60, "extra": None}, "team": {"id": 2}, "type": "Goal", "detail": "Missed Penalty"},
                 {"time": {"elapsed": 70, "extra": None}, "team": {"id": 2}, "type": "Card", "detail": "Yellow Card"},
                 {"time": {"elapsed": 80, "extra": None}, "team": {"id": 2}, "type": "subst", "detail": "Substitution 1"}]}


def jogo(**s):
    x = copy.deepcopy(FX)
    x["fixture"]["status"].update(s)
    return x


class Futebol(unittest.TestCase):
    def test_lista_ao_vivo(self):
        e = ponte.lista_futebol([FX])["events"][0]
        self.assertEqual(aovivo._liga_de(e["event"]), "Primeira Liga")
        self.assertEqual(e["liveData"]["matchClock"], {"minute": 84, "second": 0, "periodId": "SECOND_HALF", "running": True})
        self.assertEqual(e["liveData"]["score"], {"home": "1", "away": "0"})
        f = e["liveData"]["statistics"]["football"]
        self.assertEqual((f["home"]["corners"], f["away"]["corners"], f["away"]["yellowCards"], f["home"]["redCards"]), (5, 3, 1, 0))
        self.assertNotIn("gol_f", e["_stats"])                 # null na API não vira zero
        self.assertEqual([x[0] for x in e["_lances"]], ["gol", "amar", "sub"])      # pênalti perdido não é gol
        self.assertEqual(e["_lances"][0], ("gol", 45, 2, "c"))

    def test_intervalo_acrescimo_e_fora(self):
        r = lambda x: ponte.lista_futebol([x])["events"]
        self.assertEqual(r(jogo(short="HT", elapsed=45))[0]["liveData"]["matchClock"]["running"], False)
        self.assertEqual(r(jogo(elapsed=90, extra=3))[0]["liveData"]["matchClock"]["minute"], 93)
        for s in ("NS", "FT", "ET", "P", "SUSP"):
            self.assertEqual(r(jogo(short=s)), [])
        x = copy.deepcopy(FX)
        x["league"]["id"] = 999
        self.assertEqual(r(x), [])

    def test_toda_liga_tem_caminho(self):
        self.assertEqual(set(ponte.LIGAS.values()), {l[3] for l in coletor.LIGAS})

    def test_odds_ao_vivo(self):
        v = lambda l, o, u, s=False: [{"value": "Over", "odd": o, "handicap": l, "suspended": s}, {"value": "Under", "odd": u, "handicap": l, "suspended": s}]
        x = {"fixture": {"id": 7}, "status": {"stopped": False, "blocked": False, "finished": False},
             "odds": [{"name": "Over/Under Line", "values": v("4.5", "2.0", "1.727") + v("4.75", "2.3", "1.6")}, {"name": "Match Corners", "values": v("9", "3.5", "1.833")},
                      {"name": "Asian Corners", "values": v("8.5", "1.85", "1.95")}, {"name": "Over/Under Line (1st Half)", "values": v("0.5", "1.9", "1.9", True)}]}
        with mock.patch.object(aovivo.sincronia, "ler_junto", lambda *a: ponte.odds_futebol(x)):
            K = aovivo._kambi_totais_ao_vivo(7)
        self.assertEqual(K["gols"], {4.5: {"Over": 2.0, "Under": 1.727}})
        self.assertEqual(K["escanteios"], {8.5: {"Over": 1.85, "Under": 1.95}})     # o mercado com "exatamente 9" fica de fora
        self.assertEqual(K["gols_1t"], {})                                          # suspenso
        for k in ("stopped", "blocked", "finished"):
            self.assertEqual(ponte.odds_futebol({**x, "status": {k: True}}), {"betOffers": []})

    def test_pre_com_resposta_real(self):
        pin, casas = ponte.pre_futebol(PRE)
        self.assertEqual(pin["h2h"], {"home": 2.91, "draw": 3.27, "away": 2.59})
        self.assertEqual(pin["escanteios"][9.5], {"over": 1.81, "under": 1.98})
        self.assertEqual(pin["spreads"][-0.5], {"home": 2.90, "away": 1.45})        # os dois lados na linha do mandante
        self.assertEqual(pin["parciais"][(0, "home")][1.5], {"over": 2.86, "under": 1.44})
        self.assertEqual(pin["parciais"][(1, None)][0.5], {"over": 1.42, "under": 2.85})
        self.assertEqual(list(casas), ["Bet365"])                                   # 1xBet não serve para apostar
        self.assertEqual(casas["Bet365"]["escanteios"][9.5], {"over": 1.90, "under": 1.90})
        for l, d in pin["spreads"].items():                                         # margem plausível = lados casados certo
            self.assertTrue(1.0 < 1 / d["home"] + 1 / d["away"] < 1.08, l)


class Nba(unittest.TestCase):
    J = {"id": 9, "datetime": "2026-12-29T00:30:00.000Z", "home_team": {"full_name": "Toronto Raptors"}, "visitor_team": {"full_name": "New Orleans Pelicans"},
         "home_team_score": 80, "visitor_team_score": 77, "period": 3, "status": "3rd Qtr", "time": "Q3 5:21"}

    def test_relogio(self):
        r = lambda **k: ponte._relogio({**self.J, **k})
        self.assertAlmostEqual(r()[0], 30.65)
        self.assertEqual(r(period=2, status="Halftime", time="Half"), (24.0, False))
        self.assertEqual(r(period=3, status="3rd Qtr", time="END Q3"), (36.0, False))
        self.assertIsNone(r(period=0, time=None, status="2026-12-29T00:30:00Z"))
        self.assertIsNone(r(period=4, time="Final", status="Final"))
        self.assertIsNone(r(period=3, time="", status="3rd Qtr"))                   # sem relógio não inventa

    def test_odds_no_formato_do_radar(self):
        x = {"game_id": 9, "vendor": "betrivers", "spread_home_value": "-3.5", "spread_home_odds": -110, "spread_away_value": "3.5", "spread_away_odds": -110,
             "moneyline_home_odds": -150, "moneyline_away_odds": 130, "total_value": "221.5", "total_over_odds": -105, "total_under_odds": -115,
             "alternate_totals": [{"total_value": "218.5", "total_over_odds": -145, "total_under_odds": 118}]}
        e = ponte.lista_nba([self.J])["events"][0]["event"]
        with mock.patch.object(coletor, "_json", lambda u: ponte.odds_nba([{**x, "vendor": "kalshi"}, x])):
            of = coletor.kambi_ofertas(e, "x")
        self.assertEqual(sorted(of["totals"]), [218.5, 221.5])
        self.assertEqual(of["spreads"], {-3.5: {"home": 1.909, "away": 1.909}})
        self.assertEqual(set(of["h2h"]), {"Toronto Raptors", "New Orleans Pelicans"})
        self.assertEqual(ponte.odds_nba([{**x, "vendor": "kalshi"}]), {"betOffers": []})


class Cliente(unittest.TestCase):
    def setUp(self):
        api_futebol._EST.update(seguidas=0, nivel=0, ate=0.0)
        api_futebol.COTA.update(resta=None, limite=None)
        self.env = mock.patch.dict("os.environ", {"API_FOOTBALL_KEY": "x"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def rodar(self, *resp, **p):
        with mock.patch.object(api_futebol, "_abrir", side_effect=resp) as m:
            return api_futebol.pegar("odds", **p), m.call_count

    def test_paginas_e_cota(self):
        h = {"x-ratelimit-requests-remaining": "300", "x-ratelimit-requests-limit": "7500"}
        self.assertEqual(self.rodar(({"response": [1], "paging": {"total": 2}}, {}), ({"response": [2], "paging": {"total": 2}}, h)), ([1, 2], 2))
        self.assertEqual(self.rodar(), (None, 0))                                    # abaixo da reserva: só o essencial
        self.assertEqual(self.rodar(({"response": [3]}, h), essencial=True), ([3], 1))

    def test_pagina_que_falha_nao_vira_lista_pela_metade(self):
        self.assertEqual(self.rodar(({"response": [1], "paging": {"total": 2}}, {}), OSError()), (None, 2))

    def test_recusas(self):
        self.assertEqual(self.rodar(({"errors": {"rateLimit": "x"}}, {})), (None, 1))
        self.assertTrue(api_futebol.em_descanso())
        self.assertEqual(self.rodar(), (None, 0))
        self.setUp()
        self.rodar(urllib.error.HTTPError("u", 429, "", {}, io.BytesIO()))
        self.assertTrue(api_futebol.em_descanso())

    def test_ate_20_por_pedido(self):
        with mock.patch.object(api_futebol, "pegar", side_effect=lambda *a, **k: k["ids"].split("-")) as m:
            self.assertEqual(len(api_futebol.ao_vivo(range(45))), 45)
        self.assertEqual(m.call_count, 3)


if __name__ == "__main__":
    unittest.main()
