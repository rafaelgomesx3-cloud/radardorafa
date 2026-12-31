"""EuroLeague: a nossa conta é o gatilho e 1 crédito da The Odds API traz a odd das casas, 1 vez por minuto de jogo, dos 30 aos 37 min (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

import analista
import aovivo_nba
import bot
import coletor
import el_vivo as e
import fontes
import linha_pre
import nba_perfil

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "so_fontes_pagas": True, "el_creditos": True, "nba_creditos": False}
TIMES = [("Real Madrid", "Dubai Basketball"), ("Olympiacos Piraeus", "Paris Basketball")]
z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")


class Creditos(unittest.TestCase):
    def setUp(self):
        e._AGENDA.update(t=-1e9, jogos=[])
        e._EST.update(falhas=0, ate=0.0)
        e._ODDS.update(t=-1e9, jogos=[], resta=None)
        e._VOLTA.clear()
        e._FEITAS.clear()
        e._COM_PRECO.clear()
        self.sem = []
        self.cfg = dict(CFG)
        fontes.ligar(self.cfg)
        self.addCleanup(lambda: [x.__setitem__(0, False) for x in (fontes.LIGADO, fontes.SO_PAGAS, fontes.PRE_NBA, fontes.EL_CREDITOS)])
        self.ini, self.relogio, self.av = datetime.now(timezone.utc) - timedelta(minutes=80), 1000.0, []
        self.placar, self.pagas, self.odd, self.velha, self.resta, self.erro = (30, 61, 58), [], (2.35, 1.62), 10, 300, None
        jogos = [{"gameCode": 195 + i, "season": {"year": 2026}, "utcDate": z(self.ini), "played": False, "local": {"club": {"name": c}}, "road": {"club": {"name": f}}} for i, (c, f) in enumerate(TIMES)]
        for m in (mock.patch.object(analista, "_euroleague_jogos", lambda: jogos[:self.n]), mock.patch.object(analista, "_get", self.site), mock.patch.object(bot, "_get", self.api), mock.patch.object(e.sem_preco, "enviar", lambda c, r, m, manda=True: self.sem.append((r, m)) or True), mock.patch.object(e.sem_preco, "ja", lambda *a: bool(self.sem)), mock.patch.dict(os.environ, {"ODDS_API_KEY": "x"}),
                  mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 20.0), mock.patch.object(linha_pre, "forca", lambda c, f: 6.0), mock.patch.object(e.time, "monotonic", lambda: self.relogio)):
            m.start()
            self.addCleanup(m.stop)
        self.n = 1

    def site(self, url, *a):
        fontes.cortar(url)
        d, a, b = self.placar
        s = round(d * 60)
        r = (600 - s % 600) % 600
        return json.dumps({"GameTime": f"{s // 60:02d}:{s % 60:02d}", "RemainingPartialTime": f"{r // 60:02d}:{r % 60:02d}", "ScoreA": str(a), "ScoreB": str(b)}).encode()

    def api(self, cam, p):
        fontes.cortar(f"{bot.API}{cam}")                                     # só passa durante a leitura
        self.pagas.append(p)
        if self.erro:
            raise self.erro
        self.resta -= 1
        mk = lambda c, f, o: [{"key": "spreads", "last_update": z(datetime.now(timezone.utc) - timedelta(seconds=self.velha)), "outcomes": [{"name": c, "point": -4.5, "price": o[0]}, {"name": f, "point": 4.5, "price": o[1]}]}]
        return [{"id": str(i), "commence_time": z(self.ini), "home_team": c.split()[0] if i else c, "away_team": f, "bookmakers": [{"key": "unibet_nl", "markets": mk(c.split()[0] if i else c, f, self.odd)}, {"key": "betsson", "markets": mk(c, f, (1.85, 1.95))}]}
                for i, (c, f) in enumerate(TIMES)], str(self.resta), "0"

    def volta(self, d=None, a=61, b=58, depois=30):
        if d is not None:
            self.placar = (d, a, b)
        al = aovivo_nba.checar(self.cfg, self.av, {}, "euroleague")
        self.relogio += depois
        return al

    def test_sincronia_desligada_nao_segura_odd_de_ate_60_s(self):
        for liga, alertas in ((True, 0), (False, 1)):                          # valor agora, mas nao com o placar da hora da odd
            self.cfg["el_sincronia"] = liga
            self.av.clear()
            e._FEITAS.clear()
            e._ODDS["t"] = -1e9
            with mock.patch.object(e.propline, "a_conferir", lambda *k: datetime.now(timezone.utc) - timedelta(seconds=40)), mock.patch.object(e.propline, "placar_em", lambda *k: (29.5, 55, 62)):
                self.assertEqual(len(self.volta(30, depois=60)), alertas, liga)

    def test_alerta_com_a_casa(self):
        (p, msg), = self.volta(30)
        self.assertEqual((p["selecao"], p["casa"], p["odd"], p["minuto"], p["evento_id"], p["conta_el"]), ("Real Madrid -4.5", "Unibet", 2.35, "fim do Q3", "el195", True))
        self.assertTrue(.03 <= p["ev"] <= .15)
        self.assertIn("(Unibet)", "".join(t for t, _ in msg))
        self.assertEqual((self.pagas[0]["markets"], len(self.pagas[0]["bookmakers"].split(","))), ("spreads", 9))
        self.assertEqual((self.volta(31), len(self.pagas)), ([], 1))          # alertou: não gasta mais
        e._FEITAS.clear()                                                    # turno novo do monitor: a marca vem dos avisados
        self.assertEqual((self.volta(32, depois=60), len(self.pagas)), ([], 1))

    def test_um_credito_por_minuto_de_jogo(self):
        self.odd = (1.85, 1.95)
        for d in (22, 29, 30, 30.4, 30.9, 31.2, 31.8, 32.1, 37.5, 38):
            self.assertEqual(self.volta(d, depois=600 if d < 30 else 30), [])
        self.assertEqual(len(self.pagas), 3)                                 # 30, 31 e 32

    def test_dois_jogos_um_credito(self):
        self.n, self.odd = 2, (1.85, 1.95)
        self.volta(30)
        self.assertEqual(len(self.pagas), 1)

    def test_nao_alerta(self):
        self.velha = 300                                                     # preço velho da casa
        self.assertEqual(self.volta(30), [])
        self.velha, self.odd = 10, (3.2, 1.3)                                # valor alto demais: linha velha
        self.assertEqual(self.volta(31), [])
        n = len(self.pagas)
        self.assertEqual(self.volta(32, 90, 60), [])                         # jogo decidido nem gasta
        self.assertEqual(len(self.pagas), n)

    def test_cota_e_erro(self):
        e._ODDS["resta"] = 5
        self.assertEqual((self.volta(30), self.pagas), ([], []))
        e._ODDS["resta"], self.erro = None, urllib.error.HTTPError("x?apiKey=segredo", 429, "não", {}, None)
        for d in (31, 32, 33):
            self.volta(d)
        self.assertEqual(len(self.pagas), 1)                                 # recusa: uma hora sem insistir
        self.assertFalse(fontes.ODDS_API[0])

    def test_sem_credito_sai_a_nossa_conta(self):
        e._ODDS["resta"] = 5
        for d in (30, 31.5, 33, 34.2, 35.1):
            self.assertEqual(self.volta(d), [])
        self.assertEqual((self.pagas, len(self.sem)), ([], 1))               # uma vez por jogo, dos 33' em diante
        self.assertEqual({r["mercado"] for r in self.sem[0][0]}, {"spreads"})

    def test_odd_atrasada_depois_nao_segura(self):
        self.odd = (1.85, 1.95)
        self.volta(30)
        e._ODDS["resta"] = 5                                                 # daqui em diante não vem mais preço
        with mock.patch.object(e, "_casas", lambda *a: []):
            for d in (31, 32, 33, 34):
                self.volta(d)
        self.assertEqual(len(self.sem), 1)

    def test_com_preco_sem_valor_nao_sai(self):
        self.odd = (1.85, 1.95)
        for d in (30, 33, 35):
            self.volta(d)
        self.assertEqual(self.sem, [])

    def test_so_ele_gasta(self):
        with self.assertRaises(coletor.SemLeitura):
            fontes.cortar(f"{bot.API}/sports")
        with self.assertRaises(coletor.SemLeitura):
            fontes.cortar("https://site.api.espn.com/apis/x")
        self.assertTrue(self.cfg["aovivo_euroleague"])


if __name__ == "__main__":
    unittest.main()
