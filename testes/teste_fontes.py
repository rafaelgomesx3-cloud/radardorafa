"""Modelo de 30/12 ligado: o radar inteiro lê o API-Football e a balldontlie, e nenhuma consulta sai para a Unibet nem para a Pinnacle."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import copy
import json
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import api_futebol
import aovivo
import balldontlie
import bot
import coletor
import fontes
import sincronia

CFG = json.loads(Path("config.json").read_text(encoding="utf-8"))
PRE = json.loads((Path(__file__).parent / "amostras" / "api_futebol_pre.json").read_text(encoding="utf-8"))
AGORA = datetime.now(timezone.utc)


def fixture(i, quando, short="NS", elapsed=None, **k):
    return {"fixture": {"id": i, "date": quando.strftime("%Y-%m-%dT%H:%M:%S+00:00"), "status": {"short": short, "elapsed": elapsed, "extra": None}},
            "league": {"id": 94, "season": 2026}, "teams": {"home": {"id": 1, "name": "Casa Pia"}, "away": {"id": 2, "name": "Famalicao"}},
            "goals": {"home": 1, "away": 0}, "statistics": [], "events": [], **k}


class Fontes(unittest.TestCase):
    def setUp(self):
        fontes._COPIA.clear()
        fontes.VISTOS_FIM.clear()
        coletor.LIDAS.clear()
        coletor._COM_JOGO.clear()
        fontes.LIGADO[0] = True
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        self.pedidos = []
        self.jogos = [fixture(1575582, AGORA + timedelta(hours=3))]
        for m in (mock.patch.object(api_futebol, "pegar", self.api), mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("saiu para a internet"))):
            m.start()
            self.addCleanup(m.stop)

    def api(self, rota, essencial=False, **p):
        self.pedidos.append((rota, p))
        if rota == "fixtures":
            return [j for j in self.jogos if (str(j["fixture"]["id"]) in p["ids"].split("-") if "ids" in p else j["fixture"]["date"].startswith(p["date"]))]
        if rota == "odds":
            return [copy.deepcopy(PRE)] if p["date"] == self.jogos[0]["fixture"]["date"][:10] else []
        if rota == "odds/live":
            v = lambda l, o, u: [{"value": "Over", "odd": o, "handicap": l}, {"value": "Under", "odd": u, "handicap": l}]
            return [{"fixture": {"id": 1575582}, "status": {}, "odds": [{"name": "Over/Under Line", "values": v("2.5", "1.9", "1.9")}]}]
        self.fail(rota)

    def test_nome_sem_importar_barra_a_publicacao(self):
        """29/12/2026: bot.py usava fontes na rotina principal sem importar, e a busca do pré-jogo inteira cairia em silêncio."""
        import checar
        self.assertEqual(checar.soltos("def f():\n    return fontes.LIGADO[0]\n", "x"), ["fontes"])
        self.assertEqual(checar.soltos("import fontes\ndef f(a):\n    global N\n    N = [i for i in a]\n    return fontes, N, len(a)\nf(1); print(N)\n", "x"), [])

    def test_botao(self):
        for v, liga in ((True, False), (None, False), (False, True)):
            fontes.ligar({"fontes_diretas": v})
            self.assertEqual(fontes.LIGADO[0], liga)
        fontes.ligar({})
        self.assertFalse(fontes.LIGADO[0])

    def test_pre_jogo_inteiro(self):
        cfg = {**CFG, "ev_minimo": -0.05, "agenda_ligas": False}
        ap, n, erros = coletor.buscar_gratis(cfg, so_hoje=False, so_ligas=["Primeira Liga"])
        self.assertEqual((n, erros), (1, []))
        self.assertTrue(ap)
        self.assertEqual({a["casa"] for a in ap}, {"Bet365"})            # diz a casa que paga a odd, e não "Unibet"
        self.assertEqual({a["referencia"] for a in ap}, {"Pinnacle"})
        esc = [a for a in ap if a["mercado"] == "escanteios"]
        self.assertIn(("Over 9.5", 1.90), [(a["selecao"], a["odd"]) for a in esc])
        self.assertNotIn("Over 9", [a["selecao"] for a in esc])         # a bet365 se contradiz: Over 9 a 1,85 e Over 9,5 a 1,90
        json.dumps(ap)
        self.assertLessEqual(len(self.pedidos), 5)
        antes = len(self.pedidos)
        coletor.buscar_gratis(cfg, so_hoje=False, so_ligas=["Primeira Liga"])
        self.assertEqual(len(self.pedidos), antes)                       # a segunda busca usa a cópia

    def test_linha_asiatica(self):
        """Over 9 devolve com 9 cantos: entra, com o valor descontado da devolução, quando a casa não se contradiz."""
        boa = copy.deepcopy(PRE)
        b365 = next(b for b in boa["bookmakers"] if b["name"] == "Bet365")
        next(m for m in b365["bets"] if m["id"] == 45)["values"] = [{"value": v, "odd": o} for v, o in (("Over 9", "1.80"), ("Under 9", "2.10"), ("Over 9.5", "2.00"), ("Under 9.5", "1.85"))]
        with mock.patch.dict(globals(), PRE=boa):
            ap, _, _ = coletor.buscar_gratis({**CFG, "ev_minimo": 0.0, "agenda_ligas": False}, so_hoje=False, so_ligas=["Primeira Liga"])
        a = next(a for a in ap if a["mercado"] == "escanteios" and a["selecao"] == "Over 9")
        cheio = a["prob"] * 1.80 - 1
        self.assertAlmostEqual(a["mercado_info"]["fator_ev"], 1 - (.630 - .522), delta=.012)   # sem o penaltyblog (PC) a margem sai pela conta simples: 0,892; com ele (GitHub), 0,884
        self.assertTrue(0 < a["ev"] < cheio)

    def test_ao_vivo(self):
        self.jogos = [fixture(1575582, AGORA - timedelta(minutes=70), "2H", 55)]
        d = coletor._json(aovivo.KAMBI_LIVE)
        self.assertEqual([aovivo._liga_de(e["event"]) for e in d["events"]], ["Primeira Liga"])
        self.assertEqual(aovivo._kambi_totais_ao_vivo(1575582)["gols"], {2.5: {"Over": 1.9, "Under": 1.9}})
        self.assertIsNotNone(sincronia.lida(sincronia.url_jogo(1575582)))
        antes = len(self.pedidos)
        coletor._json(aovivo.KAMBI_LIVE)
        self.assertEqual(len(self.pedidos), antes)

    def test_sem_jogo_perto_nao_gasta(self):
        self.assertEqual(coletor._json(aovivo.KAMBI_LIVE), {"events": []})
        self.assertNotIn("ids", str(self.pedidos))

    def test_jogo_que_acabou_sai_do_pedido(self):
        self.jogos = [fixture(1575582, AGORA - timedelta(minutes=125), "FT", 90)]
        r = coletor._json(aovivo.KAMBI_LIVE)["events"][0]["liveData"]["matchClock"]      # aparece uma vez, parado: o resultado fica visto
        self.assertEqual((r["minute"], r["running"]), (90, False))
        self.assertEqual(fontes.em_jogo(), [])

    def test_pinnacle_e_tenis_diretos_ficam_na_porta(self):
        for u in (f"{coletor.PIN}/sports/29/markets/live/straight", f"{coletor.KAMBI}/listView/tennis.json?x=1", f"{coletor.PIN}/leagues/487/matchups"):
            self.assertRaises(coletor.EmDescanso, coletor._json, u)
        self.assertRaises(coletor.EmDescanso, coletor.pinnacle, 487)
        self.assertRaises(coletor.EmDescanso, coletor._abrir, f"{coletor.KAMBI}/x", 5, "Unibet (Kambi)")

    def test_fonte_fora_do_ar_nao_volta_a_unibet(self):
        with mock.patch.object(api_futebol, "pegar", return_value=None):
            self.assertRaises(coletor.EmDescanso, coletor._json, aovivo.KAMBI_LIVE)
            ap, n, erros = coletor.buscar_gratis({**CFG, "agenda_ligas": False}, so_ligas=["Primeira Liga"])
        self.assertEqual((ap, n), ([], 0))
        self.assertTrue(erros)

    def test_nba(self):
        j = {"id": 9, "datetime": "2027-01-05T00:30:00.000Z", "home_team": {"full_name": "Toronto Raptors"}, "visitor_team": {"full_name": "New Orleans Pelicans"},
             "home_team_score": 80, "visitor_team_score": 77, "period": 3, "status": "3rd Qtr", "time": "Q3 5:21"}
        o = {"game_id": 9, "vendor": "betrivers", "total_value": "221.5", "total_over_odds": -105, "total_under_odds": -115}
        with mock.patch.object(balldontlie, "dia_ao_vivo", return_value=[j]), mock.patch.object(balldontlie, "odds", return_value=[o]):
            e = coletor._json(aovivo.aovivo_nba.KAMBI_NBA)["events"][0]["event"]
            of = coletor.kambi_ofertas(e, sincronia.url_jogo(e["id"]))
        self.assertEqual(list(of["totals"]), [221.5])

    def test_config_liga_todos_os_programas(self):
        with mock.patch.object(bot, "CONFIG", mock.Mock(read_text=lambda **k: '{"fontes_diretas": false}')):
            fontes.LIGADO[0] = False
            bot.carregar_config()
        self.assertTrue(fontes.LIGADO[0])


if __name__ == "__main__":
    unittest.main()
