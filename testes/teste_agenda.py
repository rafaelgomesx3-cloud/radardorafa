"""Agenda do ao vivo: menos leituras da lista da Unibet sem jogo perto, e nenhum jogo começando com o monitor em ritmo lento."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import agenda
import aovivo
import aovivo_nba
import coletor
import sincronia
import tenis

CFG = json.load(open("config.json", encoding="utf-8"))
T0 = datetime(2027, 1, 5, 3, 0, tzinfo=timezone.utc)
z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
REL = [0.0]  # relógio do teste, em segundos desde T0


class Agora(datetime):
    @classmethod
    def now(cls, tz=None):
        return T0 + timedelta(seconds=REL[0])


class Base(unittest.TestCase):
    def setUp(self):
        for d in (agenda._LIDA, agenda._VIVO, agenda._INICIOS, agenda._RITMO, coletor._COM_JOGO, coletor._SAUDE, coletor._ESPORTE, sincronia._VAZIA):
            d.clear()
        agenda._TENIS.clear()
        coletor._LISTA_FALHOU.clear()
        coletor.CHEIOS.clear()
        REL[0] = 0.0
        tempo = SimpleNamespace(monotonic=lambda: 1e6 + REL[0])
        for alvo, nome, v in ((agenda, "time", tempo), (agenda, "datetime", Agora), (sincronia, "time", tempo)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def ligas(self, inicios=(), menos=0):
        """Agenda guardada de todas as ligas, renovada agora; `menos` ligas sem lista."""
        coletor._COM_JOGO.clear()
        todas = coletor.LIGAS + coletor.LIGAS_BASQ
        for x in todas[menos:]:
            coletor._COM_JOGO[x[2]] = (1e6 + REL[0], [])
        coletor._COM_JOGO[coletor.LIGAS[5][2]] = (1e6 + REL[0], [z(i) for i in inicios])

    def dia(self, inicios, dura=115, atraso=0, menos=0, horas=24):
        """Roda o dia minuto a minuto no futebol; devolve os minutos em que a lista foi lida."""
        lidas = []
        for m in range(horas * 60):
            REL[0] = m * 60.0
            agora = T0 + timedelta(minutes=m)
            if m % 180 == 0:  # como na vida real, a lista das ligas só tem jogo que ainda não começou
                self.ligas([i for i in inicios if i + timedelta(minutes=atraso) > agora], menos)
            if not agenda.pular_futebol(CFG):
                lidas.append(m)
                agenda.anotar("futebol", any(i + timedelta(minutes=atraso) <= agora < i + timedelta(minutes=atraso + dura) for i in inicios))
        return lidas


class Futebol(Base):
    def test_dia_sem_jogo(self):
        self.assertLessEqual(len(self.dia([])), 49)

    def test_ritmo_normal_do_inicio_ao_fim(self):  # todo horário possível de início, em relação às leituras de 30 min
        for x in range(200, 262, 3):
            self.setUp()
            lidas = set(self.dia([T0 + timedelta(minutes=x)], horas=9))
            self.assertEqual([m for m in range(x - 10, x + 115) if m not in lidas], [], f"início no minuto {x}")

    def test_inicio_atrasado(self):
        for atraso, demora in ((40, 1), (100, 5), (170, 5)):  # muito atrasado: percebido em até 5 min
            self.setUp()
            lidas = self.dia([T0 + timedelta(minutes=215)], atraso=atraso, horas=10)
            ini = 215 + atraso
            self.assertLess(min(m for m in lidas if m >= ini) - ini, demora)

    def test_agenda_incompleta(self):
        lidas = self.dia([], menos=1)
        self.assertEqual({b - a for a, b in zip(lidas, lidas[1:])}, {5})

    def test_lista_que_falhou_nao_vale(self):
        self.ligas()
        self.assertTrue(agenda.das_ligas(coletor.LIGAS)[1])
        with mock.patch.object(coletor, "kambi_eventos", mock.Mock(side_effect=OSError("rede"))):
            coletor._COM_JOGO.clear()
            coletor.jogo_perto(coletor.LIGAS[-1][2])
        self.assertIn(coletor.LIGAS[-1][2], coletor._LISTA_FALHOU)
        self.ligas()
        self.assertFalse(agenda.das_ligas(coletor.LIGAS)[1])

    def test_desligada(self):
        self.ligas()
        agenda.anotar("futebol", False)
        self.assertTrue(agenda.pular_futebol(CFG))
        self.assertFalse(agenda.pular_futebol({**CFG, "agenda": False}))

    def test_monitor_le_e_pula(self):
        n, ev = [], {"event": {"id": 7, "path": [{"termKey": x} for x in coletor.LIGAS[0][2].split("/")]}, "liveData": {}}
        self.ligas()
        for lista, quer in (([], 1), ([], 1), ([ev], 2), ([ev], 3)):
            with mock.patch.object(coletor, "_json", lambda u: n.append(u) or {"events": lista}):
                self.assertEqual(aovivo.checar(CFG, {}, []), [])
            self.assertEqual(len(n), quer)
            REL[0] += 1000 if quer == 1 else 60  # 2ª volta: 1000 s depois, ainda pula; 3ª: 2000 s, lê


class Basquete(Base):
    def test_perto_e_longe(self):
        n = []
        with mock.patch.object(coletor, "_json", lambda u: n.append(REL[0] / 60) or {"events": []}):
            for m in range(0, 600):
                REL[0] = m * 60.0
                if m % 180 == 0:
                    self.ligas()
                    coletor._COM_JOGO["basketball/nba"] = (1e6 + REL[0], [z(T0 + timedelta(minutes=400))] if m < 400 else [])
                aovivo_nba.checar(CFG, [], {})
        self.assertLessEqual(max(b - a for a, b in zip([x for x in n if 390 <= x <= 580], [x for x in n if 390 <= x <= 580][1:])), 5)
        self.assertLessEqual(len([x for x in n if x < 385]), 13)


class Tenis(Base):
    def lista(self, *evs):
        return {"events": [{"event": {"id": i, "name": n, "state": s, "start": z(t), "path": [{"englishName": "Tennis"}, {"englishName": tor}], "homeName": "A", "awayName": "B"}} for i, (n, s, t, tor) in enumerate(evs)]}

    def passo(self, lista):
        with mock.patch.object(coletor, "_json", lambda u: lista):
            tenis.kambi_tenis(ao_vivo=True)

    def test_ritmos(self):
        h = lambda x: T0 + timedelta(hours=x)
        casos = {"só ITF e exibição": ([("A - B", "STARTED", h(-1), "ITF Men"), ("A - B", "NOT_STARTED", h(0), "Exhibition")], 10800), "torneio hoje": ([("A - B", "NOT_STARTED", h(5), "ATP Miami")], 300),
                 "daqui a dias": ([("A - B", "NOT_STARTED", h(60), "ATP Miami")], 10800), "atrasado": ([("A - B", "NOT_STARTED", h(-3), "ATP Miami")], 0), "duplas": ([("A / C - B / D", "STARTED", h(-1), "ATP Miami")], 10800)}
        for nome, (evs, quer) in casos.items():
            self.passo(self.lista(*evs))
            self.assertEqual(agenda.intervalo(CFG, "tênis", agenda._TENIS, True, T0), quer, nome)
            self.assertEqual(agenda.pular_tenis(CFG), quer > 0, nome)
        self.passo(self.lista(("A - B", "STARTED", h(-1), "ATP Miami")))
        REL[0] = 19 * 60
        self.assertFalse(agenda.pular_tenis(CFG))

    def test_volta_1_dia_antes_do_torneio(self):
        """Dez dias de monitor: o jogo aparece na lista 3 dias antes. Até 24 h antes, só a olhada leve; daí em diante, a cada 5 min."""
        inicio, lidas = T0 + timedelta(days=9), []

        def lista(u):
            lidas.append(REL[0] / 3600)
            agora = T0 + timedelta(seconds=REL[0])
            evs = [("A - B", "NOT_STARTED", inicio, "ATP Miami")] if agora >= inicio - timedelta(days=3) else []
            return self.lista(*evs, ("C - D", "NOT_STARTED", agora + timedelta(hours=2), "ATP Brisbane"))
        with mock.patch.object(coletor, "_json", lista):
            for m in range(0, 9 * 24 * 60 - 30, 5):
                REL[0] = m * 60.0
                if not agenda.pular_tenis(CFG):
                    tenis.kambi_tenis(ao_vivo=True)
        volta = 8 * 24
        self.assertLessEqual(len([x for x in lidas if x < volta]), 8 * 8 + 1)      # no máximo 8 por dia
        self.assertLessEqual(min(x for x in lidas if x >= volta) - volta, 0.2)     # voltou na hora, 1 dia antes
        self.assertGreater(len([x for x in lidas if x >= volta]), 200)

    def test_falha_nao_conta_como_lida(self):
        with mock.patch.object(coletor, "_json", mock.Mock(side_effect=OSError("rede"))):
            tenis.kambi_tenis(ao_vivo=True)
        self.assertFalse(agenda.pular_tenis(CFG))


class Contagem(Base):
    def test_tipos(self):
        class R(io.BytesIO):
            headers = {}
        def ler(url, d):
            with mock.patch("urllib.request.urlopen", lambda *a, **k: R(json.dumps(d).encode())):
                coletor._json(url)
        jogo = lambda i: f"{coletor.KAMBI}/betoffer/event/{i}.json?lang=en_GB"
        ler(aovivo.KAMBI_LIVE, {"events": [{"event": {"id": 1}}]})
        ler(aovivo_nba.KAMBI_NBA, {"events": [{"event": {"id": 2}}, {"event": {"id": 3}}]})
        ler(f"{coletor.KAMBI}/listView/tennis.json?x=1", {"events": []})
        ler(f"{coletor.KAMBI}/listView/football/england/fa_cup.json?x=1", {"events": []})
        coletor.CHEIOS.add("3")
        for i in (1, 2, 3, 9):
            ler(jogo(i), {})
        with mock.patch.object(coletor, "RELENDO", [True]):
            ler(jogo(1), {})
        coletor.somar("alertas", "Basquete, preço novo")
        arq = Path(tempfile.mkdtemp()) / "s.json"
        c = coletor._SAUDE["Unibet (Kambi)"]
        self.assertEqual(c["ok"], sum(c["tipos"].values()))
        for _ in range(2):  # soma com o que já estava guardado
            coletor._SAUDE["Unibet (Kambi)"] = json.loads(json.dumps(c))
            coletor.guardar_saude(arq)
        d = next(iter(json.loads(arq.read_text(encoding="utf-8")).values()))["Unibet (Kambi)"]
        self.assertEqual(d["tipos"], {k: 2 for k in ("lista ao vivo futebol", "lista ao vivo basquete", "lista tênis", "agenda futebol", "odds futebol", "odds basquete", "odds basquete (vagas cheias)", "odds outro", "releitura antes do alerta")})
        self.assertEqual(d["alertas"], {"Basquete, preço novo": 2})


if __name__ == "__main__":
    unittest.main()
