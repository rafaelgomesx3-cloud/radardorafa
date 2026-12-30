"""Pinnacle como referência (pinnodds.com): só anota, no máximo 1 consulta por volta, respeita as 100 do dia e não usa quadro velho."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import coletor
import cota_propline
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
        p._PAR.clear()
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

    def test_nomes_da_euroleague(self):
        for nosso, deles in (("Armani Olimpia Milan", ("Olimpia Milano", "EA7 Emporio Armani Milano", "Milano", "Emporio Armani Milan", "Olimpia Milan")),
                             ("Crvena Zvezda Meridianbet Belgrade", ("Crvena Zvezda", "KK Crvena Zvezda", "Red Star Belgrade")), ("FC Bayern Munich", ("Bayern Munchen", "Bayern Munich"))):
            for x in deles:
                self.assertTrue(movi.mesmo_time(nosso, x), x)
        for nosso in movi.APELIDO:
            for x in ("Partizan Belgrade", "Virtus Bologna", "Paris Basketball", "Real Madrid", "Maccabi Tel Aviv", "Besiktas", "Olympiacos"):
                self.assertFalse(movi.mesmo_time(nosso, x), (nosso, x))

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

    def test_nao_pode_faltar(self):
        with mock.patch.object(cota_propline, "resta_hoje", lambda *a: (200, 100)):
            self.assertEqual(p._geral(), 360)                                  # 50 consultas para 5 h: uma a cada 6 min
            p.usadas(30)
            self.assertEqual(p._geral(), 900)
        p.usadas(p.DIA - p.POUCAS - 1 - 30)
        self.assertEqual([self.volta(300, [L]), self.volta(80), self.volta(18, [L])], [1, 0, 1])                # restam poucas: a 2ª cede a vez à 1ª do próximo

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


J = {**CFG, "pinn_junto": True, "movi_confirma": True, "movi_fonte": True}


class Junto(Pinn):
    """As mesmas regras valem com a sincronização ligada (os testes de cima rodam de novo), e as dela."""
    def volta(self, passa=18, enviadas=(), cfg=None):
        return super().volta(passa, enviadas, {**CFG, "pinn_junto": True} if cfg is None else cfg)

    def test_rotina_e_janela(self):
        self.assertEqual([self.volta(), self.volta(230), self.volta(80)], [1, 0, 1])                         # espera até 1 min por uma carona; sem ela, vai sozinha

    def par(self, alerta=True, cfg=J):
        p.junto(cfg, alerta)
        for x in [y for y in threading.enumerate() if y is not threading.main_thread()]:
            x.join(5)

    def test_uma_consulta_so_e_com_a_hora_certa(self):
        self.par()
        self.par()                                                                                         # segundo alerta na mesma volta: a mesma resposta
        self.agora = datetime(2026, 12, 31, 1, 0, 9, tzinfo=timezone.utc)                                    # anotada 9 s depois
        self.assertEqual((self.volta(9, [L, {**L, "selecao": "Under 249.5"}]), self.lidas, p.usadas()), (1, 1, 1))
        a = self.alertas()
        self.assertEqual([(r["vez"], r["junto"], r["lido"]) for r in a], [(1, True, "2026-12-31T01:00:00.000Z")] * 2)
        self.assertEqual([r["min"] for r in self.regs if r["tipo"] == "pinn"], [36.0, 36.0])
        self.assertEqual((self.volta(), self.volta(60), self.lidas), (0, 1, 2))                              # a 2ª, pouco mais de 1 min depois
        self.assertEqual([(r["vez"], r["junto"]) for r in self.alertas()[2:]], [(2, False)] * 2)

    def test_rotina_pega_carona(self):
        self.par(False)
        self.assertEqual((self.volta(1), self.lidas), (1, 1))
        self.t += 200
        self.par(False)
        self.assertEqual(self.lidas, 1)                                                                    # ainda não deu a hora
        self.t += 40
        self.par(False)
        self.assertEqual((self.volta(1), self.lidas), (1, 2))
        p.usadas(p.DIA - p.ALERTAS)
        self.t += 500
        self.par(False)
        self.assertEqual(self.lidas, 2)                                                                    # a parte dos alertas é só deles
        self.par()
        self.assertEqual(self.lidas, 3)

    def lenta(self):
        solta = threading.Event()
        self.addCleanup(solta.set)
        m = mock.patch.object(p, "_abrir", lambda: (solta.wait(5), self.abrir())[1])
        m.start()
        self.addCleanup(m.stop)
        return solta

    def test_alerta_nao_espera(self):
        solta, ini = self.lenta(), time.perf_counter()
        with mock.patch.object(movi, "_chave", lambda: "x"), mock.patch.object(movi, "_olhar", lambda *a: (True, .05)):
            msg = movi.confirmar(J, {**L}, [("alerta", True)])
        self.assertLess(time.perf_counter() - ini, 1)
        self.assertEqual((len(msg), self.lidas), (2, 0))                                                    # saiu inteiro, com a Pinnacle ainda sem responder
        self.assertEqual((self.volta(1, [L]), self.alertas()), (0, []))
        solta.set()
        for x in [y for y in threading.enumerate() if y is not threading.main_thread()]:
            x.join(5)
        self.assertEqual((self.volta(), len(self.alertas()), self.lidas), (1, 1, 1))                         # anotada na volta seguinte, sem repetir a consulta

    def test_nunca_respondeu(self):
        self.lenta()
        p.junto(J, True)
        self.assertEqual([self.volta(1, [L]), self.volta(18), self.volta(18)], [0, 0, 0])
        self.assertEqual((coletor._SAUDE[p.NOME]["falhas"], p._PAR, p.usadas()), (1, {}, 1))                 # desiste e descansa 1 min

    def test_erro_em_paralelo(self):
        self.resp, saida = urllib.error.HTTPError("https://x?key=segredo", 429, "não", {}, None), io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.par()
            self.assertEqual(self.volta(1, [L]), 0)
            self.t += 100
            self.par()
        self.assertEqual((self.lidas, "segredo" in saida.getvalue()), (1, False))

    def test_a_bet365_como_fonte_leva_a_pinnacle(self):
        import fonte365
        with mock.patch.dict(fonte365._LIDO, {}, clear=True), mock.patch.object(movi, "_chave", lambda: "x"), mock.patch.object(movi, "_ler", lambda *a, **k: None):
            fonte365.precos(J, "basketball_nba", 1, E["homeName"], E["awayName"], "totals", 40, .01)
        self.assertIn("x", p._PAR)

    def test_desligada(self):
        for cfg in ({**J, "pinn_junto": False}, {**J, "pinn_sombra": False}):
            self.par(cfg=cfg)
        self.assertEqual((self.lidas, p._PAR), (0, {}))


if __name__ == "__main__":
    unittest.main()
