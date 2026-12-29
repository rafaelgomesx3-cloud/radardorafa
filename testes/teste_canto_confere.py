"""Teste silencioso do canto limite na The Odds API: só com odd estimada no fim do jogo, com teto e reserva, e sem mexer no alerta."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import canto_confere as cc
import nba_creditos
import nba_pre

P = {"evento_id": "k1", "jogo": "Stoke x Hull", "casa_time": "Stoke", "fora_time": "Hull", "liga": "Championship", "sport_key": "soccer_efl_champ", "minuto": 85,
     "selecao": "Over 9.5", "mercado": "escanteios", "odd": 1.7, "odd_origem": "3 opções", "odd_lida": None}
CFG = {"canto_confere": True, "canto_confere_creditos": 2}
CASA = {"bookmakers": [{"key": "unibet_nl", "markets": [{"key": cc.MERCADO, "last_update": "2026-12-29T20:00:00Z", "outcomes": [{"name": "Over", "point": 9.5, "price": 1.72}]}]}]}


class Confere(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.saldo, self.resp, self.rotas = 60, CASA, []
        for m in (mock.patch.object(cc, "ARQ", Path(t.name) / "c.json"), mock.patch.object(cc, "_pegar", self.pegar), mock.patch.object(nba_pre, "_chave", lambda: "x"),
                  mock.patch.object(nba_creditos, "guardar", lambda: 23)):
            m.start()
            self.addCleanup(m.stop)

    def pegar(self, rota, **p):
        self.rotas.append(rota)
        if rota.endswith("/events"):
            return [{"id": "a", "home_team": "Stoke City", "away_team": "Hull City"}], self.saldo
        if isinstance(self.resp, Exception):
            raise self.resp
        self.saldo -= bool(self.resp.get("bookmakers"))
        return self.resp, self.saldo

    def test_so_na_duvida_e_no_fim_do_jogo(self):
        for p in (dict(P, odd_origem=None), dict(P, mercado="escanteios_1t")):
            self.assertEqual(cc.conferir(CFG, [p]), 0)
        self.assertEqual(cc.conferir({}, [P]), 0)
        self.assertEqual(self.rotas, [])

    def test_anota_uma_vez_por_jogo_e_respeita_o_teto(self):
        copia = dict(P)
        self.assertEqual([cc.conferir(CFG, [P]), cc.conferir(CFG, [P])], [1, 0])
        r = cc.ler()[0]
        self.assertEqual((r["fim"], r["gasto"], r["casas"]["unibet_nl"][0]), ("com a linha", 1, 1.72))
        self.assertEqual(P, copia)                                    # não toca no alerta
        self.assertEqual([cc.conferir(CFG, [dict(P, evento_id=k)]) for k in ("k2", "k3")], [1, 0])

    def test_vazia_nao_gasta_e_falha_nao_derruba(self):
        self.resp = {"bookmakers": []}
        cc.conferir(CFG, [P])
        self.resp = OSError("https://x?apiKey=segredo")
        cc.conferir(CFG, [dict(P, evento_id="k2")])
        self.assertEqual([(r["fim"], r["gasto"]) for r in cc.ler()], [("vazia", 0), ("falha: OSError", 0)])
        self.assertNotIn("segredo", cc.ARQ.read_text(encoding="utf-8"))

    def test_reserva_da_nba(self):
        self.saldo = 28
        self.assertEqual(cc.conferir(CFG, [P]), 0)
        self.assertEqual(len(self.rotas), 1)                          # só a lista, que é grátis


if __name__ == "__main__":
    unittest.main()
