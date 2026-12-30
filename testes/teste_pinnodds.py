"""Pinnacle como referência (pinnodds.com): só anota, no máximo 1 consulta por volta, respeita as 100 do dia e não usa quadro velho."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import coletor
import el_vivo
import fluxo
import movi
import nba_creditos
import pinnodds as p
import teste_movi

E = {"id": 7, "homeName": "Portland Trail Blazers", "awayName": "Brooklyn Nets"}
L = {**teste_movi.L, "jogo": "POR x BKN"}                       # Under 248.5 @ 1.847
CFG = {"pinn_sombra": True}


def quadro(total=246.5, status="open", casa=E["homeName"]):
    """No formato da documentação deles (/docs, lida em 30/12/2026)."""
    tot = {str(l): {"points": l, "over": o, "under": u, "max": 500} for l, o, u in ((total, 1.9, 1.9), (total + 5, 2.4, 1.55))}
    return {"sport_id": 3, "sport_name": "Basketball", "last": 1, "events": [{"event_id": 1, "league_name": "NBA", "home": casa, "away": E["awayName"], "event_type": "live", "updated_at": 1000,
            "periods": {"num_0": {"number": 0, "status": status, "totals": tot, "spreads": {"-10.5": {"hdp": -10.5, "home": 1.9, "away": 1.9}}}}}]}


class Pinn(unittest.TestCase):
    def setUp(self):
        self.t, self.regs, self.lidas, self.resp, self.agora = 1000.0, [], 0, (quadro(), "fresh", "2000"), datetime(2026, 12, 31, 1, 0, tzinfo=timezone.utc)
        p._EST.update(ate=0.0, t=-1e9)
        p._FILA.clear()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (mock.patch.object(movi, "ARQ", Path(d.name) / "c.json"), mock.patch.object(movi, "_agora", lambda: self.agora), mock.patch.dict(os.environ, {"PINNODDS_KEY": "segredo", "LINHAS_PASTA": "x"}),
                  mock.patch.object(p, "_abrir", self.abrir), mock.patch.object(p.time, "monotonic", lambda: self.t), mock.patch.object(fluxo, "_gravar", self.regs.extend), mock.patch.dict(coletor._SAUDE, {}, clear=True),
                  mock.patch.object(nba_creditos, "VIVOS", [(E, 36.0, 90, 88)]), mock.patch.dict(el_vivo._AGENDA, {"jogos": []})):
            m.start()
            self.addCleanup(m.stop)

    def abrir(self):
        self.lidas += 1
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp

    def volta(self, passa=18, enviadas=(), cfg=CFG):
        self.t += passa
        return p.rodar(cfg, enviadas)

    def alertas(self):
        return [r for r in self.regs if r["tipo"] == "pinn_alerta"]

    def test_julga_o_alerta_duas_vezes(self):
        self.assertEqual([self.volta(enviadas=[L]), self.volta(), self.volta(60), self.volta()], [1, 0, 1, 0])
        a, b = self.alertas()
        self.assertEqual((a["vez"], b["vez"], a["preco"], self.lidas), (1, 2, [246.5, 1.9, 1.9], 2))         # a linha principal, não a alternativa
        self.assertGreater(a["valor"], .03)
        self.assertEqual({(r["merc"], r["linha"]) for r in self.regs if r["tipo"] == "pinn"}, {("totals", 246.5), ("spreads", -10.5)})

    def test_mesma_conta_das_outras_referencias(self):
        self.volta(enviadas=[L])
        self.assertAlmostEqual(self.alertas()[0]["valor"], movi.valor(movi.centro((246.5, 1.9, 1.9), L), L), places=3)

    def test_rotina_e_janela(self):
        self.assertEqual([self.volta(), self.volta(), self.volta(230)], [1, 0, 1])
        with mock.patch.object(nba_creditos, "VIVOS", [(E, 3.0, 9, 8)]):
            self.assertEqual(self.volta(500), 0)                               # começo do jogo: não gasta

    def test_cem_por_dia(self):
        p.usadas(p.DIA - p.ALERTAS)
        self.assertEqual((self.volta(), self.volta(enviadas=[L])), (0, 1))     # a rotina para antes; o alerta ainda tem a parte dele
        p.usadas(p.DIA)
        self.assertEqual(self.volta(300, [L]), 0)
        self.agora = datetime(2027, 1, 1, 0, 1, tzinfo=timezone.utc)           # vira à meia-noite UTC
        self.assertEqual(p.usadas(), 0)

    def test_demonstracao_acaba_sozinha(self):
        cfg = {**CFG, "pinn_demo_ate": "2027-01-02T01:00:00Z"}
        p.usadas(p.DIA)
        self.assertEqual([self.volta(cfg=cfg) for _ in range(3)], [1, 1, 1])   # a cada volta, passando das 100
        self.agora = datetime(2027, 1, 2, 1, 0, 1, tzinfo=timezone.utc)
        self.assertEqual([self.volta(cfg=cfg), self.volta(240, cfg=cfg), self.volta(cfg=cfg)], [0, 1, 0])   # acabou: ritmo de 4 min
        p.usadas(p.DIA)
        self.assertEqual(self.volta(300, [L], cfg), 0)
        for ruim in (None, "amanhã", 5):
            self.assertFalse(p.demo({"pinn_demo_ate": ruim}))

    def test_quadro_velho_ou_fechado_nao_vale(self):
        for resp in ((quadro(), "stale", None), (quadro(), "fresh", "61000"), (quadro(status="closed"), "fresh", "0"), (quadro(casa="Utah Jazz"), "fresh", "0")):
            self.resp = resp
            self.regs.clear()
            p._FILA.clear()
            self.volta(enviadas=[L])
            self.assertEqual(([r["valor"] for r in self.alertas()], len(self.regs)), ([None], 1))

    def test_erro_nao_derruba_nem_mostra_a_chave(self):
        self.resp, saida = urllib.error.HTTPError("https://x?key=segredo", 429, "não", {}, None), io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.assertEqual([self.volta(enviadas=[L]), self.volta(enviadas=[L])], [0, 0])
        self.assertEqual((self.lidas, "segredo" in saida.getvalue()), (1, False))                            # recusa: 30 min sem insistir

    def test_sem_chave_ou_desligada_nada(self):
        self.assertEqual(self.volta(enviadas=[L], cfg={}), 0)
        with mock.patch.dict(os.environ, {"PINNODDS_KEY": ""}):
            self.assertEqual(self.volta(enviadas=[L]), 0)
        self.assertEqual((self.lidas, self.regs), (0, []))

    def test_odd_da_bet365_so_no_privado(self):
        import fonte365
        with mock.patch.dict(fonte365._REAL, {(L["evento_id"], L["mercado"], L["selecao"]): 1.99}):
            self.volta(enviadas=[{**L, "odd": 1.8, "odd_minima": True}])
        self.assertEqual(self.alertas()[0]["odd"], 1.99)                       # a conta usa a odd de verdade
        self.assertNotIn("1.99", movi.ARQ.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(movi.ARQ.read_text(encoding="utf-8"))["pinn"], {"dia": "2026-12-31", "n": 1})


if __name__ == "__main__":
    unittest.main()
