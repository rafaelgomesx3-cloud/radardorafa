"""Troca de turno do monitor: sai na hora boa, nunca com jogo rolando, e só com o próximo turno na fila."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import agenda
import aovivo
import aovivo_nba
import coletor
import pausa
import turno

CFG = json.load(open("config.json", encoding="utf-8"))
T = [0.0]


class GitHub:
    """gh de mentira: guarda os pedidos e responde a lista de rodadas."""

    def __init__(self, *status, lista=0, pedido=0):
        self.status, self.rc, self.rp, self.pedidos = status, lista, pedido, 0

    def __call__(self, *a):
        if a[:3] == ("gh", "run", "list"):
            return SimpleNamespace(returncode=self.rc, stdout=json.dumps([{"status": s} for s in ("in_progress", *self.status)]), stderr="")
        assert a == ("gh", "workflow", "run", "aovivo.yml"), a
        self.pedidos += 1
        return SimpleNamespace(returncode=self.rp, stdout="", stderr="x")


class Turno(unittest.TestCase):
    def setUp(self):
        T[0] = 1e6
        turno._PARADO.clear()
        turno._ESTADO.update(falha=False, livre=None, pedido=-1e9)
        self.inicios = []
        for alvo, nome, v in ((turno, "time", SimpleNamespace(monotonic=lambda: T[0])), (agenda, "das_ligas", lambda l: (self.inicios, True)), (pausa, "ate_inicio", lambda *a: None)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def volta(self, jogos=(), gh=None, inicio=0, falha=False, passo=60, cfg=CFG):
        """Uma volta do monitor, um minuto depois da anterior. jogos: função que marca cada jogo."""
        T[0] += passo
        turno.comecar()
        coletor.RITMO.update(jogos=0, falha=False)
        for f in jogos:
            f()
        if falha:
            turno.falhou()
        return turno.trocar(cfg, (T[0] - 1e6) / 60 + inicio, gh or GitHub("pending"))

    def ate_trocar(self, jogos=(), inicio=0, voltas=400, **k):
        return next((i for i in range(1, voltas) if self.volta(jogos, inicio=inicio, **k)), None)

    def test_sem_jogo(self):
        self.assertEqual(self.ate_trocar(), 150)

    def test_jogo_rolando_nunca(self):
        for j in (lambda: turno.futebol(1, 30, True), lambda: turno.futebol(1, 30, False), lambda: turno.futebol(1, 90, True), lambda: turno.basquete(1, 20, True, 48), lambda: turno.basquete(1, 36, False, 48)):
            self.setUp()
            self.assertIsNone(self.ate_trocar([j]))

    def test_espera_o_jogo_acabar(self):
        for _ in range(200):
            self.assertFalse(self.volta([lambda: turno.futebol(1, 70, True)]))
        self.assertEqual(self.ate_trocar(), 3)  # 2 minutos seguidos sem jogo

    def test_lista_piscando_ou_falhando(self):
        for i in range(300):
            self.assertFalse(self.volta([lambda: turno.futebol(1, 70, True)] if i % 2 else [], inicio=200))
            self.assertFalse(self.volta(falha=True, inicio=200))

    def test_jogo_para_comecar(self):
        self.inicios = [(datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat()]
        self.assertIsNone(self.ate_trocar(inicio=200, voltas=20))
        self.inicios = [(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()]
        self.assertEqual(self.ate_trocar(inicio=200), 3)

    def test_intervalo(self):
        meio, rola = lambda: turno.futebol(1, 45, False), lambda: turno.futebol(2, 30, True)
        self.assertIsNone(self.ate_trocar([meio], inicio=170, voltas=15))  # cedo demais para usar o intervalo
        self.setUp()
        self.assertEqual(self.ate_trocar([meio], inicio=245), 3)
        self.setUp()
        self.assertIsNone(self.ate_trocar([meio, rola], inicio=245, voltas=15))  # outro jogo rolando
        for _ in range(3):
            self.volta([rola, meio], inicio=245)
        self.assertIsNone(self.ate_trocar([meio], inicio=245, voltas=15))  # intervalo já no fim
        self.setUp()
        self.assertEqual(self.ate_trocar([meio, lambda: turno.basquete(3, 24, False, 48), lambda: turno.basquete(4, 39, True, 40)], inicio=245), 3)
        self.setUp()
        self.volta([meio], inicio=245)
        self.volta([lambda: turno.futebol(1, 45, True)], inicio=245)  # era atendimento, o jogo voltou
        self.assertEqual(self.ate_trocar([meio], inicio=245), 3)

    def test_so_sai_com_o_proximo(self):
        g = GitHub("pending")
        self.assertTrue(self.ate_trocar(inicio=200, gh=g))
        self.assertEqual(g.pedidos, 0)  # o do cron já espera: pedir outro o cancelaria
        self.setUp()
        g = GitHub("completed")
        self.assertTrue(self.ate_trocar(inicio=200, gh=g))
        self.assertEqual(g.pedidos, 1)
        for ruim, vezes in ((GitHub(lista=1), 0), (GitHub(pedido=1), 3)):
            self.setUp()
            self.assertIsNone(self.ate_trocar(inicio=200, gh=ruim, voltas=31))
            self.assertEqual(ruim.pedidos, vezes)  # insiste só de 10 em 10 min

    def test_desligado_e_pausa(self):
        self.assertIsNone(self.ate_trocar(inicio=200, cfg=dict(CFG, turno_automatico=False)))
        self.assertFalse(turno.trocar(CFG, 300))  # no PC, sem GitHub
        with mock.patch.object(pausa, "ate_inicio", lambda *a: 1800):
            self.assertIsNone(self.ate_trocar(inicio=200))
        g = GitHub()
        turno.no_limite(CFG, g)
        self.assertEqual(g.pedidos, 1)

    def test_monitores_avisam(self):
        """Os dois monitores contam o jogo em andamento para a troca."""
        ev = {"event": {"id": 9, "homeName": "A", "awayName": "B", "start": "2027-01-05T14:00:00Z", "path": [{"termKey": x} for x in coletor.LIGAS[0][2].split("/")]},
              "liveData": {"matchClock": {"minute": 30, "second": 0, "running": True, "periodId": "FIRST_HALF"}, "score": {"home": "1", "away": "0"}}}
        with mock.patch.object(agenda, "pular", lambda *a: False), mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(aovivo, "pinnacle_ao_vivo", dict), \
                mock.patch.object(aovivo.acompanhar, "futebol", lambda *a: None), mock.patch.object(aovivo_nba, "pinnacle_nba", lambda *a: {}), mock.patch.object(aovivo_nba.sincronia, "lista_vazia", lambda u: False), \
                mock.patch.object(aovivo_nba.acompanhar, "basquete", lambda *a: None), mock.patch.object(aovivo, "registrar_momento", lambda *a: None), mock.patch.object(aovivo, "momento", lambda *a: None):
            turno.comecar()
            aovivo.checar(CFG, {}, [])
            self.assertEqual(turno.JOGOS, {9: False})
            turno.comecar()
            aovivo_nba.checar(CFG, [], {})
            self.assertEqual(turno.JOGOS, {9: False})


if __name__ == "__main__":
    unittest.main()
