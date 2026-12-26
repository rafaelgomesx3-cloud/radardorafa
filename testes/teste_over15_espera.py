"""Over 1.5 ao vivo: espera dos 40' ao intervalo e, dos 46 aos 65', só alerta se a odd pagar também a nossa conta."""
import json
import unittest
from unittest import mock

import apoio
import aovivo

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
LIGA = next(n for n, k in aovivo.SPORT.items() if k == "soccer_epl")
E = {"event": {"id": 1, "homeName": "A", "awayName": "B", "start": "2027-01-05T14:00:00Z"}}
K = {"gols": {1.5: {"Over": 1.85, "Under": 1.95}, 2.5: {"Over": 3.0, "Under": 1.4}}, "escanteios": {}}
P = {"gols": {1.5: {"over": 1.65, "under": 2.25}}, "h2h": {}}


class Over15(unittest.TestCase):
    def linhas(self, minuto, gc=1, gf=0, k=K, over25=0.55, cfg=CFG):
        q = []
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append((l["minuto"], m))):
            return 1.5 in aovivo._sem_over15(cfg, E, LIGA, gc, gf, minuto, k, P, None, [], over25)["gols"], q

    def test_equacao(self):
        c = aovivo.chance_over15
        for m, g, o, p in ((55, 1, .52, .71), (60, 1, .58, .70), (65, 1, .52, .61), (55, 0, .58, .37), (60, 0, .52, .27), (65, 0, .52, .22)):
            self.assertAlmostEqual(c(m, g, o), p, delta=0.012)
        self.assertGreater(c(60, 1, .65), c(60, 1, .45))
        self.assertEqual(c(60, 1, None), c(60, 1, .5))

    def test_janela(self):
        self.assertEqual([self.linhas(m)[0] for m in (39, 40, 45, 46, 55, 65, 75)], [True, False, False, True, True, True, True])
        self.assertEqual(self.linhas(45)[1], [(45, "Over 1.5 dos 40' ao intervalo: esperando")])
        self.assertIn(1.5, K["gols"])  # a leitura guardada não muda: o Under 1.5 continua valendo

    def test_preco(self):
        k = lambda o: {"gols": {1.5: {"Over": o, "Under": 2.0}}, "escanteios": {}}
        self.assertEqual([self.linhas(60, k=k(o))[0] for o in (1.50, 1.65)], [False, True])                # 1 gol: mínima perto de 1.54
        self.assertEqual([self.linhas(56, 0, 0, k(o), 0.65, dict(CFG, over15_zero_a_zero=True))[0] for o in (2.40, 2.75)], [False, True])      # 0 x 0 liberado: só com odd que pague
        self.assertEqual(self.linhas(66, 0, 0, k(9))[0], False)                                            # 0 x 0 depois dos 65': não
        self.assertEqual(self.linhas(60, 1, 1)[0], True)                                                   # já com 2 gols nada muda

    def test_zero_a_zero_nao_sai(self):
        k = {"gols": {1.5: {"Over": 9, "Under": 1.05}, 0.5: {"Over": 1.6, "Under": 2.3}}, "escanteios": {}}
        self.assertEqual([self.linhas(m, 0, 0, k)[0] for m in (39, 46, 55, 65, 66)], [True, False, False, False, False])
        self.assertEqual(self.linhas(55, 0, 0)[1], [(55, "Over 1.5 com 0 x 0 dos 46 aos 65': guarda a vez do over limite")])   # anota para medir
        with mock.patch.object(aovivo, "quase", lambda *a: None):
            self.assertEqual(set(aovivo._sem_over15(CFG, E, LIGA, 0, 0, 55, k, P, None, [])["gols"]), {0.5})                   # só a linha de 1.5 sai

    def test_stats_do_1t(self):
        c, foto = aovivo.chance_over15, lambda a, b: {1: [(44, {"gol_c": a, "gol_f": b}), (52, {"gol_c": 5, "gol_f": 5})]}
        self.assertLess(c(50, 1, .55, 1), c(50, 1, .55, 2))
        self.assertEqual(c(50, 1, .55, None), c(50, 1, .55, 4))
        k = {"gols": {1.5: {"Over": 1.62, "Under": 2.3}}, "escanteios": {}}
        for a, b, sai in ((3, 1, True), (1, 0, False)):  # a mesma odd vale com 4 chutes no gol e não vale com 1
            with mock.patch.object(aovivo, "HIST", foto(a, b)):
                self.assertEqual((aovivo.no_gol_1t(1), self.linhas(60, k=k)[0]), (a + b, sai))
        self.assertIsNone(aovivo.no_gol_1t(99))

    def test_mensagem(self):
        a = [({"selecao": "Over 1.5", "mercado": "totals"}, [("x", True)]), ({"selecao": "Over 2.5", "mercado": "totals"}, [("x", True)])]
        aovivo._conta_over15(CFG, a, 60, 1, 0.58)
        self.assertIn("não entre abaixo de 1.52", a[0][1][-1][0])
        self.assertAlmostEqual(a[0][0]["chance_propria"], 0.70, delta=0.01)
        self.assertEqual(len(a[1][1]), 1)

    def test_intervalo(self):
        q = []
        def faz(cfg):
            with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K), mock.patch.object(aovivo, "perfil_times", lambda *a: {"over": True, "over_txt": "x"}), \
                    mock.patch.object(aovivo, "HIST", {}), mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append(m)):
                return aovivo._intervalo(cfg, E, LIGA, "A", "B", 0, 0, P, {"casa": False, "fora": False}, False, None, None, None, [], "", 0.60)
        self.assertEqual((faz(CFG), q), ([], ["Over 1.5 dos 40' ao intervalo: esperando"]))
        self.assertEqual([x[0]["selecao"] for x in faz(dict(CFG, over15_espera_de=99))], ["Over 1.5"])  # desligada, volta a alertar


if __name__ == "__main__":
    unittest.main()
