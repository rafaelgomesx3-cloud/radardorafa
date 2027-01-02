"""PinnRadar: preço fresco da Pinnacle antes do jogo (fechamento e logo depois do alerta). Só mede, respeita a cota e nunca apaga a captura de antes."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import copy
import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aovivo
import bot
import coletor
import pinnradar as p

AGORA = datetime(2027, 1, 2, 15, 0, tzinfo=timezone.utc)
Z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
SK, PID = next((l[3], l[1]) for l in coletor.LIGAS)
INI = AGORA + timedelta(minutes=4)
A = {"evento_id": "k7", "sport_key": SK, "esporte": "Futebol", "mercado": "totals", "selecao": "Over 2.5", "casa_time": "Arsenal", "fora_time": "Chelsea",
     "inicio": Z(INI), "resultado": "pendente", "odd": 2.2, "odd_justa": 2.1, "registrada": Z(AGORA - timedelta(minutes=10))}
C = {**A, "mercado": "escanteios", "selecao": "Over 10.5"}
CH = "k7|totals|Over 2.5"


def per(n, tot, **mais):
    return {"number": n, "status": "open", "totals": {str(l): {"points": l, "over": o, "under": u} for l, o, u in tot}, **mais}


def evento(i, casa, fora, liga, nome, pai=None, **ps):
    return {"event_id": i, "parent_id": pai, "league_id": liga, "league_name": nome, "starts": Z(INI), "home": casa, "away": fora, "event_type": "prematch", "periods": ps}


EV = [evento(8, "Arsenal (Corners)", "Chelsea (Corners)", 99, "England - Premier League Corners", 1, num_0=per(0, [(10.5, 1.9, 1.9)])),
      evento(9, "Arsenal (Bookings)", "Chelsea (Bookings)", 98, "England - Premier League Bookings", 1, num_0=per(0, [(10.5, 5, 1.1)])),
      evento(1, "Arsenal", "Chelsea", PID, "x", num_0=per(0, [(2.5, 1.95, 1.95)], spreads={"-0.5": {"hdp": -.5, "home": 1.9, "away": 2}}, money_line={"home": 1.9, "draw": 3.5, "away": 4},
                                                          team_totals={"home": {"1.5": {"points": 1.5, "over": 2, "under": 1.8}}, "away": {}}), num_1=per(1, [(1, 2, 1.8)], spreads={}, money_line=None)),
      evento(2, "Arsenal", "Chelsea", PID + 100000, "outra liga", num_0=per(0, [(2.5, 9, 1.05)]))]


class Radar(unittest.TestCase):
    def setUp(self):
        self.lidas, self.resp, self.agora, self.t = [], (EV, "fresh", "6000"), AGORA, 100.0
        p._ATE[0] = 0.0
        p._VIVO[:] = [-1e9, None]
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (mock.patch.object(p, "ARQ", Path(d.name) / "r.json"), mock.patch.object(bot, "FECHAMENTO", Path(d.name) / "f.json"), mock.patch.object(p, "_agora", lambda: self.agora),
                  mock.patch.object(p, "_abrir", self.abrir), mock.patch.dict(os.environ, {"PINNRADAR_KEY": "segredo"}), mock.patch.object(p.time, "monotonic", lambda: self.t)):
            m.start()
            self.addCleanup(m.stop)
        self.log = io.StringIO()
        c = contextlib.redirect_stdout(self.log)
        c.__enter__()
        self.addCleanup(c.__exit__, None, None, None)

    def abrir(self, esporte, vivo=False):
        self.lidas.append("vivo" if vivo else esporte)
        if isinstance(self.resp, Exception):
            raise self.resp
        ev, s, i = self.resp
        return {"events": copy.deepcopy(ev)}, s, i

    def test_quadro_no_formato_de_casa(self):
        j = p.quadro(EV, "x")[PID][1]
        self.assertEqual((j["totals"], j["escanteios"], j["spreads"]), ({2.5: {"over": 1.95, "under": 1.95}}, {10.5: {"over": 1.9, "under": 1.9}}, {-.5: {"home": 1.9, "away": 2}}))
        self.assertEqual((j["h2h"]["draw"], j["h2h_1t"], j["parciais"]), (3.5, {}, {(0, "home"): {1.5: {"over": 2, "under": 1.8}}, (1, None): {1.0: {"over": 2, "under": 1.8}}}))

    def test_mercado_fechado_fica_de_fora(self):
        ev = copy.deepcopy(EV)
        ev[0]["periods"]["num_0"]["status"] = ev[2]["periods"]["num_0"]["status"] = "closed"
        j = p.quadro(ev, "x")[PID][1]
        self.assertEqual((j["totals"], j["escanteios"], j["h2h"]), ({}, {}, {}))

    def test_fechamento_uma_consulta_para_todas(self):
        f = p.fechamento([A, C], AGORA)
        self.assertEqual(({k: v["odd_justa"] for k, v in f.items()}, self.lidas), ({CH: 2.0, "k7|escanteios|Over 10.5": 2.0}, [1]))
        self.assertTrue(all(bot.fechamento_vale(x, f[bot.chave_fech(x)]) for x in (A, C)))      # a hora do preço vai junto

    def test_so_perto_do_jogo(self):
        for m in (-1, 0, 7, 300):
            self.assertEqual(p.fechamento([{**A, "inicio": Z(AGORA + timedelta(minutes=m))}], AGORA), {})
        self.assertEqual(self.lidas, [])

    def test_sem_chave_nada(self):
        with mock.patch.dict(os.environ, {"PINNRADAR_KEY": ""}):
            self.assertEqual((p.fechamento([A], AGORA), p.no_alerta([A], AGORA), self.lidas, p.ARQ.exists()), ({}, 0, [], False))

    def test_cota_reserva_o_fechamento_e_vira_no_dia(self):
        for n, alerta, fech in ((59, 1, 1), (60, 0, 1), (94, 0, 1), (95, 0, 0)):
            p.ARQ.write_text(json.dumps({"dia": "2027-01-02", "n": n}))
            self.assertEqual(p.no_alerta([A], AGORA), alerta, n)
            p.ARQ.write_text(json.dumps({"dia": "2027-01-02", "n": n}))
            self.assertEqual(len(p.fechamento([A], AGORA)), fech, n)
        p.ARQ.write_text(json.dumps({"dia": "2027-01-01", "n": 95}))
        self.assertEqual(len(p.fechamento([A], AGORA)), 1)
        self.assertEqual(json.loads(p.ARQ.read_text())["n"], 1)

    def test_velho_recusa_e_resposta_torta(self):
        for r in ((EV, "stale", "1"), (EV, "fresh", "400000"), (EV, None, None), (None, "fresh", "1"), TimeoutError()):
            self.resp, p._ATE[0] = r, 0.0
            self.assertEqual(p.fechamento([A], AGORA), {})
        self.assertEqual(json.loads(p.ARQ.read_text())["n"], 5)                                  # a que falha também conta
        self.resp = urllib.error.HTTPError("https://x/?k=segredo", 429, "x", {}, None)
        p.fechamento([A], AGORA)
        n = len(self.lidas)
        p.fechamento([A], AGORA)
        self.assertEqual(len(self.lidas), n)                                                     # recusou: para por 1 hora
        self.t += 3601
        p.fechamento([A], AGORA)
        self.assertEqual(len(self.lidas), n + 1)
        self.assertNotIn("segredo", self.log.getvalue())

    def test_no_alerta_mede_uma_vez(self):
        self.assertEqual((p.no_alerta([A], AGORA), p.no_alerta([A], AGORA), len(self.lidas)), (1, 0, 1))
        a = json.loads(p.ARQ.read_text())["alertas"][CH]
        self.assertEqual((a["justa_alerta"], a["justa_agora"], a["ev_agora"], a["min"]), (2.1, 2.0, .1, 10))
        self.assertEqual(p.no_alerta([{**A, "registrada": Z(AGORA)}], AGORA), 1)                  # saiu e voltou: mede de novo

    def test_no_alerta_desiste(self):
        x = {**A, "casa_time": "Outro Time", "fora_time": "Mais Um"}
        for _ in range(4):
            self.assertEqual(p.no_alerta([x], AGORA), 0)
        self.assertEqual(len(self.lidas), p.TENTATIVAS)
        for r in (None, Z(AGORA - timedelta(minutes=26))):
            p.no_alerta([{**A, "registrada": r}], AGORA)
        self.assertEqual(len(self.lidas), p.TENTATIVAS)

    def capturar(self, antes):
        ini = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=4)
        ev = [{**e, "starts": Z(ini)} for e in EV]
        if not isinstance(self.resp, Exception):
            self.resp = (ev, "fresh", "0")
        with mock.patch.object(aovivo, "_planilha_pre", lambda: [{**A, "inicio": Z(ini)}]), mock.patch.object(coletor, "pinnacle", lambda i: antes):
            aovivo.capturar_fechamento()
        return json.loads(bot.FECHAMENTO.read_text()) if bot.FECHAMENTO.exists() else {}

    def test_no_monitor_vale_o_preco_fresco_e_o_erro_nao_atrapalha(self):
        velho = {7: {"casa": "Arsenal", "fora": "Chelsea", "inicio": Z(datetime.now(timezone.utc) + timedelta(minutes=4)), "totals": {2.5: {"over": 1.5, "under": 2.7}}, "spreads": {}, "parciais": {}}}
        self.assertEqual(self.capturar(velho)[CH]["odd_justa"], 2.0)
        bot.FECHAMENTO.unlink()
        self.resp = TimeoutError()
        self.assertGreater(1.7, self.capturar(velho)[CH]["odd_justa"])                            # fica a captura de antes

    # ---- alerta de gols ao vivo (usuário, 02/01/2027): a Pinnacle confirma? só opina
    G = {**A, "inicio": Z(AGORA - timedelta(hours=1)), "selecao": "Over 3.5", "odd": 2.1, "placar_alerta": "1 x 1"}
    MSG = [("Over 3.5 gols @ 2.10", True), ("⚠️ Sem a Pinnacle: ela não confirmou o valor; vale a nossa conta", False)]

    def vivo(self, over=2.0, under=2.0, placar=(1, 1), linha=None, estado="open", periodo="num_0", **ev):
        e = {**evento(50, "Arsenal", "Chelsea", PID, "x", 1, **{periodo: {**per(0, [(3.5, over, under), (2.5, 1.2, 4.5)]), "status": estado}}), "starts": Z(AGORA - timedelta(hours=1)),
             "event_type": "live", "state": {"home": {"score": placar[0]}, "away": {"score": placar[1]}}, **ev}
        canto = {**e, "event_id": 51, "home": "Arsenal (Corners)", "away": "Chelsea (Corners)"}
        if not isinstance(self.resp, Exception):
            self.resp = ([canto, e], "fresh", "0")
        p._VIVO[:] = [-1e9, None]
        x = dict(linha or self.G)
        return x, p.confirma_gols({"pinn_gols": True}, x, list(self.MSG))

    def test_gols_confirma_e_nega(self):
        x, m = self.vivo()
        self.assertEqual((x["pinn_vivo"]["confirma"], x["pinn_vivo"]["ev"], m[-1][0]), (True, .05, "✅ A Pinnacle confirma o valor (odd justa dela 2.00)"))
        self.assertEqual(len(m), 2)                                                              # o aviso antigo dá lugar à resposta
        x, m = self.vivo(2.3, 1.7)
        self.assertFalse(x["pinn_vivo"]["confirma"])
        self.assertTrue(m[-1][0].startswith("⚠️ A Pinnacle não confirma o valor"))
        x, _ = self.vivo(linha={**self.G, "mercado": "gols_1t"}, periodo="num_1")
        self.assertTrue(x["pinn_vivo"]["confirma"])

    def test_gols_sem_resposta_util_a_mensagem_nao_muda(self):
        outro = {**self.G, "casa_time": "Outro Time", "fora_time": "Mais Um"}
        for k, motivo in (({"placar": (2, 1)}, "placar diferente"), ({"estado": "closed"}, "mercado fechado"), ({"linha": {**self.G, "selecao": "Over 4.5"}}, "sem a linha"),
                          ({"linha": outro}, "sem o jogo"), ({"starts": Z(AGORA - timedelta(hours=5))}, "sem o jogo")):
            x, m = self.vivo(**k)
            self.assertEqual((x["pinn_vivo"], m), ({"motivo": motivo}, self.MSG))
        for r in (TimeoutError(), ValueError()):
            self.resp = r
            x, m = self.vivo()
            self.assertEqual((x["pinn_vivo"], m), ({"motivo": "sem resposta"}, self.MSG))

    def test_gols_velho_cota_e_uma_consulta_por_volta(self):
        self.vivo()
        n = len(self.lidas)
        p.confirma_gols({"pinn_gols": True}, dict(self.G), [])
        self.assertEqual(len(self.lidas), n)                                                     # 2º alerta da mesma volta: a mesma resposta
        self.t += p.SERVE + 1
        p.confirma_gols({"pinn_gols": True}, dict(self.G), [])
        self.assertEqual((len(self.lidas), self.lidas[-1]), (n + 1, "vivo"))
        self.t += p.SERVE + 1
        self.resp = (self.resp[0], "fresh", "30000")
        x = dict(self.G)
        self.assertEqual((p.confirma_gols({"pinn_gols": True}, x, self.MSG), x["pinn_vivo"]), (self.MSG, {"motivo": "sem resposta"}))
        self.t += p.SERVE + 1
        p.ARQ.write_text(json.dumps({"dia": "2027-01-02", "n": p.TETO_VIVO}))
        n = len(self.lidas)
        p.confirma_gols({"pinn_gols": True}, dict(self.G), self.MSG)
        self.assertEqual(len(self.lidas), n)                                                     # o resto do dia fica para o fechamento

    def test_gols_so_over_do_futebol_e_ligado(self):
        for k, cfg in (({"esporte": "Basquete"}, True), ({"mercado": "escanteios"}, True), ({"selecao": "Under 3.5"}, True), ({}, False)):
            x = {**self.G, **k}
            self.assertEqual(p.confirma_gols({"pinn_gols": cfg}, x, self.MSG), self.MSG)
            self.assertNotIn("pinn_vivo", x)
        self.assertEqual(self.lidas, [])


if __name__ == "__main__":
    unittest.main()
