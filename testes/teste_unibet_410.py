"""HTTP 410 da Unibet (26/12/2026): espera e tenta de novo, sem repetir consultas à toa."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
import urllib.error
from unittest import mock

import coletor

U = "Unibet (Kambi)"


class Resp:
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, *a):
        return b'{"events": []}'


class Unibet410(unittest.TestCase):
    def setUp(self):
        self.pedidas, self.dormiu, self.codigos, self.t = [], [], [], 1000.0
        for alvo, nome, v in ((coletor, "_FONTE", {}), (coletor, "_SAUDE", {}), (coletor, "_SEM_JOGOS", {}), (coletor, "ESPERAS_410", [20, 40, 60]),
                              (coletor, "DESCANSO_410", [1800]), (coletor, "ESPEROU", [0.0]), (coletor.urllib.request, "urlopen", self.abrir),
                              (coletor.time, "sleep", self.dormir), (coletor.time, "monotonic", lambda: self.t)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def dormir(self, s):
        self.dormiu.append(s)
        self.t += s

    def abrir(self, req, timeout=0):
        self.pedidas.append(req.full_url)
        c = self.codigos.pop(0) if len(self.codigos) > 1 else self.codigos[0]
        if c == 200:
            return Resp()
        raise urllib.error.HTTPError(req.full_url, c, "", {}, None)

    def ligas(self, n):
        erros = []
        for i in range(n):
            try:
                coletor.kambi_eventos(f"football/x/liga{i}")
            except Exception as e:
                erros.append(e)
        return erros

    def test_volta_na_segunda_tentativa_sem_perder_liga(self):
        self.codigos = [410, 410, 200]
        self.assertEqual(self.ligas(40), [])
        self.assertEqual((self.dormiu, len(self.pedidas), len(set(self.pedidas))), ([20, 40], 42, 40))
        self.assertEqual(coletor._SAUDE[U]["ok"], 40)
        self.assertEqual(coletor.ESPEROU[0], 60)

    def test_fora_do_ar_para_depois_de_4_consultas(self):
        self.codigos = [410]
        erros = self.ligas(66)
        self.assertEqual((len(erros), len(self.pedidas), self.dormiu), (66, 4, [20, 40, 60]))
        self.assertIsInstance(erros[-1], coletor.EmDescanso)
        self.assertEqual((coletor._SAUDE[U]["falhas"], coletor._SAUDE[U]["recusas"]), (4, 0))

    def test_410_de_uma_liga_so_nao_para_as_outras(self):
        self.codigos = [200, 410, 200]
        self.assertEqual(len(self.ligas(10)), 1)
        self.assertEqual((self.dormiu, len(self.pedidas)), ([], 10))

    def test_monitor_nao_dorme_e_volta_sozinho(self):
        coletor.ESPERAS_410[:], coletor.DESCANSO_410[0] = [], 180
        self.codigos = [410]
        self.ligas(20)
        self.assertEqual((self.dormiu, len(self.pedidas)), ([], 5))
        self.t += 181
        self.ligas(5)
        self.assertEqual(len(self.pedidas), 6)  # uma consulta só, e volta a descansar
        self.t += 181
        self.codigos = [200]
        self.assertEqual(self.ligas(5), [])

    def test_outro_erro_na_nova_tentativa_nao_insiste(self):
        self.codigos = [410, 500, 200]
        self.assertEqual(len(self.ligas(3)), 1)
        self.assertEqual(self.dormiu, [20])

    def test_liga_sem_jogos_nao_e_pedida_duas_vezes(self):
        self.codigos = [404]
        for _ in range(3):
            with self.assertRaises(urllib.error.HTTPError) as x:
                coletor.kambi_eventos("football/argentina/liga_profesional")
            self.assertEqual(x.exception.code, 404)
        self.assertEqual((len(self.pedidas), coletor._SAUDE[U]["falhas"]), (1, 1))
        self.t += 601
        self.ligas(0)
        with self.assertRaises(urllib.error.HTTPError):
            coletor.kambi_eventos("football/argentina/liga_profesional")
        self.assertEqual(len(self.pedidas), 2)


if __name__ == "__main__":
    unittest.main()
