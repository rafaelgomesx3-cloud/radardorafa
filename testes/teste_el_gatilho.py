"""EuroLeague, handicap pela nossa conta: alerta dos 30 aos 37 min, sem a Pinnacle, sem crédito e com o mínimo de leituras da Unibet."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import bot
import coletor
import economia
import el_gatilho as g
import linha_pre
import nba_perfil
import sincronia

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "el_gatilho": True}
CASA, FORA = "Real Madrid", "Olympiacos"
INI = (datetime.now(timezone.utc) - timedelta(minutes=75)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Gatilho(unittest.TestCase):
    def setUp(self):
        self.lidas, self.odds = [], {"home": 2.0, "away": 1.8}
        coletor.LIDAS.clear()
        g._LEU.clear()
        for m in (mock.patch.object(coletor, "kambi_ofertas", self.ofertas), mock.patch.object(linha_pre, "euroleague", lambda *a: (4.0, "Pinnacle")), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 20.0),
                  mock.patch.dict(economia._VISTO, {("real", "euroleague"): {"t": time.monotonic(), "jogos": {}}}), mock.patch.object(bot, "_get", side_effect=AssertionError("gastou crédito"))):
            m.start()
            self.addCleanup(m.stop)
        self.addCleanup(coletor.LIDAS.clear)

    def ofertas(self, e, url=None):
        self.lidas.append(url)
        return {"spreads": {-3.5: self.odds}, "totals": {}, "h2h": {}, "parciais": {}}

    def rodar(self, dec=31, casa=62, fora=56, av=None, plan=(), cfg=CFG, parado=False):
        ev = {"event": {"id": 5, "homeName": CASA, "awayName": FORA, "start": INI}, "liveData": {"matchClock": {"minute": int(dec), "second": round(dec % 1 * 60), "running": not parado, "periodId": "Q"},
              "score": {"home": str(casa), "away": str(fora)}}}
        return g.checar(cfg, [ev], [] if av is None else av, list(plan))

    def test_alerta(self):
        (p, msg), = self.rodar(30, parado=True)
        self.assertEqual((p["selecao"], p["mercado"], p["odd"], p["minuto"], p["conta_el"], p["resultado"]), (f"{CASA} -3.5", "spreads", 2.0, "fim do Q3", True, "pendente"))
        self.assertTrue(CFG["el_gatilho_ev"] <= p["ev"] <= CFG["ev_maximo"] and p["stake"] > 0)
        self.assertEqual(bot.tipo_basquete(p), "resultado")
        self.assertIn(f"➡️ {CASA} -3.5 @ 2.00", "\n".join(t for t, _ in msg))

    def test_fora_da_hora_nao_le(self):
        aposta = {"evento_id": "k5", "esporte": "Basquete", "selecao": f"{FORA} +3.5"}
        for x in ({"dec": 29}, {"dec": 37.5}, {"casa": 80}, {"plan": [aposta]}, {"cfg": {**CFG, "el_gatilho": False}}):
            self.assertEqual(self.rodar(**x), [], x)
        economia._VISTO[("real", "euroleague")]["t"] -= 40              # a lista não foi lida nesta volta: placar velho
        self.assertEqual(self.rodar(), [])
        self.assertEqual(self.lidas, [])
        economia._VISTO[("real", "euroleague")]["t"] += 40
        self.assertEqual(len(self.rodar(plan=[{**aposta, "selecao": "Over 160.5"}])), 1)          # a vaga de pontos é outra

    def test_uma_leitura_por_minuto(self):
        self.odds = {"home": 1.75, "away": 1.95}                        # sem valor
        self.rodar(), self.rodar()
        self.assertEqual(len(self.lidas), 1)
        coletor.LIDAS[sincronia.url_jogo(5)] = {}                       # o monitor já leu nesta volta: usa de graça
        self.rodar()
        self.assertEqual(len(self.lidas), 2)

    def test_nao_repete_e_erro_nao_atrapalha(self):
        av = []
        self.assertEqual(len(self.rodar(av=av)), 1)
        g._LEU.clear()
        self.assertEqual(self.rodar(av=av), [])
        g._LEU.clear()
        with mock.patch.object(coletor, "kambi_ofertas", side_effect=OSError):
            self.assertEqual(self.rodar(), [])
        with mock.patch.object(linha_pre, "euroleague", lambda *a: (None, None)):
            self.assertEqual(self.rodar(), [])

    def test_releitura(self):
        """Odd que sobe muito entre a conta e o envio: segura, e a próxima volta pode alertar."""
        av = []
        al = self.rodar(av=av)
        u = sincronia.url_jogo(5)
        for nova, sai in ((2.0, 1), (1.98, 1), (2.15, 0), (None, 0)):
            coletor.LIDAS[u] = {}
            with mock.patch.dict(coletor.QUANDO, {u: time.monotonic() - 10}), mock.patch.object(sincronia, "adiantar", lambda x: None), mock.patch.object(sincronia, "_odd_agora", lambda p: nova):
                ok, seg = sincronia.reconferir(CFG, al)
            self.assertEqual((len(ok), len(seg)), (sai, 1 - sai), nova)
        sincronia.liberar(av, 0, seg)
        self.assertEqual(av, [])


if __name__ == "__main__":
    unittest.main()
