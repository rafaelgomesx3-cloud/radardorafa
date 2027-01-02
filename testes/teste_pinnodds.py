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
from datetime import datetime, timedelta, timezone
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
        p._ULTIMO[:] = [-1e9, None]
        p._PEDIU.clear()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (mock.patch.object(movi, "ARQ", Path(d.name) / "c.json"), mock.patch.object(movi, "_agora", lambda: self.agora), mock.patch.dict(os.environ, {"PINNODDS_KEY": "segredo", "PINNAPI_KEY": "", "LINHAS_PASTA": "x"}),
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
        p.usadas(p._dia() - p.ALERTAS)
        self.assertEqual((self.volta(), self.volta(enviadas=[L])), (0, 1))     # a rotina para antes; o alerta ainda tem a parte dele
        p.usadas(p._dia())
        self.assertEqual(self.volta(300, [L]), 0)
        self.agora = datetime(2027, 1, 1, 0, 1, tzinfo=timezone.utc)           # vira à meia-noite UTC
        self.assertEqual(p.usadas(), 0)

    def test_nao_pode_faltar(self):
        with mock.patch.object(cota_propline, "resta_hoje", lambda *a: (200, 100)):
            precisa = 200 * 60 / 420 + 100 * 60 / 135
            self.assertAlmostEqual(p._geral(), 135 * precisa / 50)             # 50 consultas não dão no ritmo garantido: espaça por igual
            p.usadas(30)
            self.assertAlmostEqual(p._geral(), 135 * precisa / 20)
        p.usadas(p._dia() - p.POUCAS - 1 - 30)
        self.assertEqual([self.volta(300, [L]), self.volta(80), self.volta(18, [L])], [1, 0, 1])                # restam poucas: a 2ª cede a vez à 1ª do próximo

    def test_pinnapi_entra_no_lugar(self):
        with mock.patch.dict(os.environ, {"PINNAPI_KEY": "outra"}):
            self.assertEqual(p._site(), ("outra", "https://pinnapi.com", 145))
            p.usadas(144)
            self.assertEqual((p._pode(0, p._dia()), p.usadas(1), p._pode(0, p._dia())), (True, 145, False))      # as duas cotas não se somam
        self.assertEqual(p._site()[1:], ("https://pinnodds.com", 95))

    def test_idade_nos_dois_formatos(self):
        for d, cab, quer in (({}, {"X-Data-Status": "fresh", "X-Data-Age-Ms": "9"}, ("fresh", "9")), ({"stale": False}, {}, ("fresh", None)), ({"stale": True}, {}, ("stale", None)), ({}, {}, (None, None))):
            self.assertEqual(p.estado(d, cab)[1:], quer)
        self.resp = p.estado({**quadro(), "stale": False}, {})
        self.assertEqual(self.volta(enviadas=[L]), 1)
        self.assertGreater(self.alertas()[0]["valor"], .03)

    def test_so_onde_falta_odd(self):
        import propline
        with mock.patch.object(propline, "ativa", lambda: True), mock.patch.object(nba_creditos, "VALE", [15]):
            for dec, quer in ((30.0, 0), (36.0, 1)):                           # antes da reta final a PropLine já cobre
                with mock.patch.object(nba_creditos, "VIVOS", [(E, dec, 90, 88)]):
                    self.assertEqual(self.volta(500), quer, dec)
            with mock.patch.object(nba_creditos, "VIVOS", [(E, 30.0, 90, 88)]):
                self.assertEqual(self.volta(500, [L]), 1)                      # o alerta é conferido em qualquer minuto
                nba_creditos.VALE[0] = None                                    # a cota da PropLine acabou: o handicap fica sem odd
                self.assertEqual(self.volta(500), 1)

    def test_pontos_de_um_time(self):
        q = quadro()
        lado = lambda l: {str(x): {"points": x, "over": o, "under": u} for x, o, u in ((l, 1.9, 1.83), (l + 1, 2.06, 1.7))}
        q["events"][0]["periods"]["num_0"]["team_totals"] = {"home": lado(125.5), "away": lado(110.5)}
        self.resp = (q, "fresh", "0")
        self.volta()
        self.assertEqual({r["merc"]: [r["linha"], r["odds"]] for r in self.regs if r["merc"].startswith("time")}, {"time_casa": [125.5, [1.9, 1.83]], "time_fora": [110.5, [1.9, 1.83]]})

    def test_time_fechado_sai_do_total_e_do_handicap(self):
        """Pistons x Magic, 01/01/2027, faltando 6:00: as odds de verdade da Pinnacle, já sem os pontos de um time."""
        jogo = lambda **m: [({"home": "Detroit Pistons", "away": "Orlando Magic"}, m, 0)]
        conta = lambda **m: p._centros(jogo(**m), "Detroit Pistons", "Orlando Magic", 42)
        t, h = [227.5, 1.819, 1.917], [-11.5, 1.909, 1.833]
        casa, fora = conta(totals=t, spreads=h)
        self.assertAlmostEqual(casa, 119.5, delta=.1)
        self.assertAlmostEqual(fora, 108.2, delta=.1)
        self.assertAlmostEqual(conta(totals=t, spreads=[11.5, 1.833, 1.909])[1], casa, places=6)            # o visitante na frente: o espelho
        self.assertEqual((conta(totals=t), conta(spreads=h), conta()), (None, None, None))
        self.assertAlmostEqual(conta(totals=t, spreads=h, time_casa=[118.5, 1.9, 1.9], time_fora=[109.5, 1.9, 1.9])[0], 118.5)      # havendo a linha dela, vale a linha

    def test_rodada_cheia_chega_ao_ultimo_jogo(self):
        """12 jogos em 7 horários, uma volta do monitor a cada 18 s, com e sem alertas: nenhum jogo fica sem leitura na reta final."""
        ini = datetime(2026, 12, 30, 0, 5, tzinfo=timezone.utc)
        jogos = [ini + timedelta(minutes=m) for m in (0, 0, 30, 30, 60, 60, 90, 120, 150, 180, 210, 210)]
        relogio = lambda m: next((d / 10 for d in range(0, 481) if cota_propline.relogio(d / 10) >= m), 48.1)
        for alertas in (0, 20):
            p._EST.update(t=-1e9, ate=0.0)
            movi.ARQ.unlink(missing_ok=True)
            vistos, n = {}, 0
            self.agora = ini
            with mock.patch.dict(os.environ, {"PINNAPI_KEY": "outra"}), mock.patch.object(p, "_vivos", lambda: vivos), \
                    mock.patch.object(cota_propline, "resta_hoje", lambda faixa: cota_propline.falta([j for j in jogos if (self.agora - j).total_seconds() < 9600], self.agora, *faixa)):
                while self.agora < ini + timedelta(hours=6, minutes=10):
                    decs = [(i, relogio((self.agora - j).total_seconds() / 60)) for i, j in enumerate(jogos) if self.agora >= j]
                    vivos = [(i, "a", "b", d, 0, 0) for i, d in decs if 6 <= d <= 44.02]
                    manda = [L] if alertas and n % (1230 // alertas) == 7 and vivos else []
                    antes = self.lidas
                    self.volta(18, manda)
                    if self.lidas > antes:
                        for v in vivos:
                            if v[3] >= 36:
                                vistos[v[0]] = vistos.get(v[0], 0) + 1
                    self.agora += timedelta(seconds=18)
                    n += 1
                usadas = p.usadas()
            self.assertEqual(len(vistos), 12, (alertas, vistos))
            self.assertGreaterEqual(min(vistos.values()), 5, (alertas, vistos))
            self.assertLessEqual(usadas, 145)

    def test_demonstracao_acaba_sozinha(self):
        cfg = {**CFG, "pinn_demo_ate": "2027-01-02T01:00:00Z"}
        p.usadas(p._dia())
        self.assertEqual([self.volta(cfg=cfg) for _ in range(3)], [1, 1, 1])   # a cada volta, passando das 100
        self.agora = datetime(2027, 1, 2, 1, 0, 1, tzinfo=timezone.utc)
        self.assertEqual([self.volta(cfg=cfg), self.volta(240, cfg=cfg), self.volta(cfg=cfg)], [0, 1, 0])   # acabou: ritmo de 4 min
        p.usadas(p._dia())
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
        with mock.patch.object(nba_creditos, "VIVOS", [(E, 30.0, 90, 88)]):
            self.assertEqual([self.volta(), self.volta(230), self.volta(80)], [1, 0, 1])                     # espera até 1 min por uma carona; sem ela, vai sozinha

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
        nba_creditos.VIVOS[:] = [(E, 30.0, 90, 88)]
        self.par(False)
        self.assertEqual((self.volta(1), self.lidas), (1, 1))
        self.t += 200
        self.par(False)
        self.assertEqual(self.lidas, 1)                                                                    # ainda não deu a hora
        self.t += 40
        self.par(False)
        self.assertEqual((self.volta(1), self.lidas), (1, 2))
        p.usadas(p._dia() - p.ALERTAS)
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

    def alerta(self, cfg=None, **k):
        linha = {**L, **k}
        with mock.patch.object(movi, "_chave", lambda: "x"), mock.patch.object(movi, "_olhar", lambda *a: (True, .05)):
            return linha, movi.confirmar({**J, "pinn_alerta": True} if cfg is None else cfg, linha, [("alerta", True)])

    def test_opina_no_alerta(self):
        linha, msg = self.alerta()
        self.assertEqual(([t for t, _ in msg][1:], linha["pinn"]), (["✅ A bet365 confirma o valor", "✅ A Pinnacle confirma o valor"], {"confirma": True}))
        self.assertEqual((self.volta(1, [L]), self.lidas, len(self.alertas()), coletor._SAUDE[p.NOME]["ok"]), (1, 1, 1, 1))       # a anotação usa a mesma resposta
        self.t, self.resp = self.t + 100, (quadro(252.5), "fresh", "0")
        linha, msg = self.alerta()
        self.assertEqual((msg[-1][0], linha["pinn"]["confirma"], len(msg)), ("⚠️ A Pinnacle não confirma o valor", False, 3))      # avisa, não barra

    def test_sem_opiniao_o_alerta_sai_igual(self):
        for resp in ((quadro(casa="Utah Jazz"), "fresh", "0"), (quadro(), "stale", None), (quadro(status="closed"), "fresh", "0"), OSError("fora")):
            self.t += 100
            self.resp = resp
            p._PAR.clear()
            with contextlib.redirect_stdout(io.StringIO()):
                linha, msg = self.alerta()
            self.assertEqual((len(msg), "pinn" in linha), (2, False), resp)
        self.t += 100
        p._PAR.clear()
        linha, msg = self.alerta(J)
        self.assertEqual((len(msg), "pinn" in linha), (2, False))                                            # desligada: só anota

    def quadro_time(self, casa, fora=100.5):
        q, lado = quadro(), lambda l: {str(l): {"points": l, "over": 1.9, "under": 1.9}}
        q["events"][0]["periods"]["num_0"]["team_totals"] = {"home": lado(casa), "away": lado(fora)}
        return q, "fresh", "0"

    def time(self, proj=(122, 100), of=True, casas=None, cfg=None, dec=38):
        import aovivo_nba
        cfg, saiu = {**J, "pinn_time": True, "nba_time_over": [36, 44]} if cfg is None else cfg, []
        of = {"totals": {220.0: {"Over": 1.9, "Under": 1.9}}, "spreads": {-12.0: {"home": 1.9, "away": 1.9}}} if of else None      # estimada: 116 x 104
        with mock.patch.object(aovivo_nba.sem_preco, "ja", lambda *a: False):
            aovivo_nba._time_sem_preco(cfg, {**E, "start": "2026-12-31T00:00:00Z"}, "NBA", "basketball_nba", of, dec, 90, 80, proj, 48, "Q4", lambda c, r, m: saiu.append((r, m)) or True, casas,
                                       lambda: p.time_agora(cfg, E["id"], E["homeName"], E["awayName"], dec, not casas))
        return saiu

    def limpa(self):
        p._ULTIMO[:] = [-1e9, None]
        p._PEDIU.clear()
        p._PAR.clear()
        self.t += 1000

    def test_a_linha_real_dela_entra_na_conta(self):
        self.limpa()
        (r, _), = self.time(cfg={**J, "nba_time_over": [36, 44]})
        self.assertEqual((r["selecao"], self.lidas), (f"{E['homeName']} Over 116.5", 0))              # desligada: a estimada de sempre
        for dela, quer in ((114.5, "Over 114.5"), (121.5, None)):                                     # ela espera menos: linha certa; ela já está na nossa projeção: não há valor
            self.limpa()
            self.resp = self.quadro_time(dela)
            saiu = self.time()
            self.assertEqual([r["selecao"][-10:] for r, _ in saiu], [quer] if quer else [])
            self.assertFalse(any("Pinnacle" in x for _, m in saiu for x, _ in m))                     # sem aviso na mensagem

    def test_sem_valor_nela_nao_gasta_uma_por_volta(self):
        self.limpa()
        self.resp = self.quadro_time(121.5)
        for passa, quer in ((0, 1), (25, 1), (25, 1), (25, 2)):
            self.t += passa
            self.assertEqual((self.time(), self.lidas), ([], quer))

    def test_sem_resposta_vale_a_estimada(self):
        so_total = quadro()
        del so_total["events"][0]["periods"]["num_0"]["spreads"]
        for resp in (OSError("fora"), (so_total, "fresh", "0"), (quadro(), "stale", None)):
            self.limpa()
            p._EST["ate"] = 0.0
            self.resp = resp
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(len(self.time()), 1, resp)
                self.limpa()
                p._EST["ate"] = 0.0
                self.assertEqual(self.time(of=False, casas=(116, 104)), [])                           # só com leitura antiga dela, sem a nova não sai

    def test_linha_do_time_fechada_vale_o_total_e_o_handicap_dela(self):
        self.limpa()
        self.resp = (quadro(), "fresh", "0")                                                          # 246,5 e -10,5: ela espera 128,5; nós, 122; a estimada dizia 116
        self.assertEqual((self.time(), self.lidas), ([], 1))

    def test_sem_a_propline_ela_acha_sozinha(self):
        self.limpa()
        self.resp = self.quadro_time(114.5)
        p._tratar({"r": self.resp, "em": self.agora, "t": self.t})
        self.t += 100
        c = p.time_antes(E["homeName"], E["awayName"], 38)
        self.assertEqual([round(x, 1) for x in c], [114.5, 100.5])
        self.assertEqual((len(self.time(of=False, casas=c)), self.lidas), (1, 1))                     # confirmada com uma leitura nova
        self.t += 200
        self.assertIsNone(p.time_antes(E["homeName"], E["awayName"], 38))

    def test_lenta_segura_no_maximo_um_segundo(self):
        self.lenta()
        ini = time.perf_counter()
        linha, msg = self.alerta()
        self.assertTrue(.9 < time.perf_counter() - ini < 2)
        self.assertEqual((len(msg), "pinn" in linha), (2, False))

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
