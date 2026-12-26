"""Campeonatos de férias (26/12/2026): a lista da Unibet só volta a ser pedida 1 dia antes do primeiro jogo."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import coletor
import ferias

K = "football/argentina/liga_profesional"
AGORA = datetime.now(timezone.utc)


def z(dias):
    return (AGORA + timedelta(days=dias)).strftime("%Y-%m-%dT%H:%MZ")


class Ferias(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.uni, self.espn, self.pedidas, self.datas = 404, [z(20)], [], 0
        for alvo, nome, v in ((ferias, "ARQ", Path(t.name) / "f.json"), (ferias, "GRAVA", [True]), (ferias, "ATIVO", [True]), (ferias, "_D", {}), (ferias, "_SEM", {}), (coletor, "_COM_JOGO", {}),
                              (coletor, "_LISTA_FALHOU", set()), (coletor, "kambi_eventos", self.kambi), (analista, "_get", self.get), (coletor, "AGENDA_LIGAS", Path(t.name) / "a.json")):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def kambi(self, k):
        self.pedidas.append(k)
        if self.uni == 404:
            raise urllib.error.HTTPError(k, 404, "", {}, None)
        if self.uni is None:
            raise OSError("rede")
        return [{"id": 1, "homeName": "A", "awayName": "B", "start": s} for s in self.uni]

    def get(self, url, timeout=0, headers=None):
        self.datas += 1
        if self.espn is None:
            raise OSError("rede")
        mes = url.rpartition("dates=")[2]
        return json.dumps({"events": [{"date": d, "status": {"type": {"state": "pre"}}} for d in self.espn if d[:7].replace("-", "") == mes]}).encode()

    def olhar(self):
        coletor._COM_JOGO.clear()  # como se o monitor tivesse religado
        return coletor.jogo_perto(K)

    def dorme(self, dias):
        return bool(ferias.dormindo(K, AGORA + timedelta(days=dias)))

    def test_dorme_ate_um_dia_antes(self):
        self.assertEqual([self.olhar(), self.olhar(), self.olhar()], [False] * 3)
        self.assertEqual(len(self.pedidas), 1)                          # religar não pede de novo
        self.assertTrue(self.dorme(18.9))
        self.assertFalse(self.dorme(19.1))
        self.assertEqual(coletor._LISTA_FALHOU, set())                  # a agenda ao vivo segue confiando

    def test_data_conferida_uma_vez_por_dia_e_pode_adiantar(self):
        self.olhar()
        n = self.datas
        self.dorme(0.0)
        self.assertEqual(self.datas, n)
        self.espn = [z(5)]
        self.assertTrue(self.dorme(2))
        self.assertGreater(self.datas, n)
        self.assertFalse(self.dorme(4.1))
        self.espn = None                                                # ESPN fora do ar no dia seguinte: lê a Unibet
        self.assertFalse(self.dorme(3))

    def test_jogo_da_unibet_antes_da_espn(self):
        self.uni = [z(10)]
        self.olhar()
        self.assertTrue(self.dorme(8.9))
        self.assertFalse(self.dorme(9.1))                               # a ESPN diz 20 dias, vale o da Unibet

    def test_nao_dorme(self):
        for uni, espn in (([z(3)], [z(3)]), (404, []), (404, None), (None, [z(20)]), (404, [z(0.5)])):
            self.uni, self.espn = uni, espn
            ferias._D.clear()
            ferias._SEM.clear()
            self.olhar()
            self.assertFalse(self.dorme(0), (uni, espn))

    def test_sem_data_pergunta_a_espn_uma_vez_por_dia(self):
        self.espn = []
        self.olhar()
        n = self.datas
        self.olhar()
        self.assertEqual((self.datas, len(self.pedidas)), (n, 2))       # a Unibet segue sendo lida

    def test_pre_jogo_respeita_e_so_le(self):
        self.olhar()
        self.pedidas.clear()
        ferias.GRAVA[0] = False
        lim = AGORA + timedelta(hours=12)
        self.assertIsNone(coletor.Listas({}, lim, False).ler(K))
        self.assertEqual(self.pedidas, [])
        self.assertRaises(urllib.error.HTTPError, coletor.Listas({"ferias_ligas": False}, lim, False).ler, K)
        self.assertFalse(self.dorme(4))                                 # monitor sem conferir há mais de 3 dias: não confia
        ferias.ATIVO[0] = False
        self.assertFalse(self.dorme(0))


if __name__ == "__main__":
    unittest.main()
