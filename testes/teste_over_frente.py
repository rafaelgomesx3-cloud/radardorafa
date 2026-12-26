"""Over à frente (mais 2 ou mais 3 gols) no intervalo: só em jogo bom, com valor na Pinnacle e aposta reduzida."""
import json
import unittest
from unittest import mock

import apoio
import aovivo
import odd_alta

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
LIGA = next(n for n, k in aovivo.SPORT.items() if k == "soccer_epl")


class OverFrente(unittest.TestCase):
    def rodar(self, over25, uni, pin, gc=2, gf=1, av=None):
        e = {"event": {"id": 1, "homeName": "A", "awayName": "B", "start": "2027-01-05T14:00:00Z"}}
        P = {"gols": {l: {"over": a, "under": b} for l, (a, b) in pin.items()}, "h2h": {}}
        K = {"gols": {l: {"Over": a, "Under": b} for l, (a, b) in uni.items()}, "escanteios": {}}
        with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K), mock.patch.object(aovivo, "perfil_times", lambda *a: None), mock.patch.object(aovivo, "HIST", {}):
            return aovivo._intervalo(CFG, e, LIGA, "A", "B", gc, gf, P, {"casa": False, "fora": False}, False, None, None, None, [] if av is None else av, "", over25)

    MAIS2 = ({4.5: (1.85, 1.95)}, {4.5: (1.65, 2.25)})
    MAIS3 = ({5.5: (3.2, 1.33)}, {5.5: (2.8, 1.46)})

    def test_mais_2_so_em_jogo_bom(self):
        r = self.rodar(0.60, *self.MAIS2)
        self.assertEqual([(x[0]["selecao"], x[0]["tipo"], x[0]["gols_a_frente"]) for x in r], [("Over 4.5", "Over à frente", 2)])
        self.assertLessEqual(r[0][0]["stake_pct"], 0.01)
        self.assertEqual([self.rodar(o, *self.MAIS2) for o in (0.57, None)], [[], []])

    def test_mais_3_so_nos_melhores_e_com_a_menor_aposta(self):
        r = self.rodar(0.70, *self.MAIS3)
        self.assertEqual([(x[0]["selecao"], x[0]["gols_a_frente"]) for x in r], [("Over 5.5", 3)])
        self.assertLessEqual(r[0][0]["stake_pct"], 0.005)
        self.assertFalse(odd_alta.barrada(CFG, r[0][0]))      # a odd passa de 2.30, mas o contexto justifica
        self.assertEqual(self.rodar(0.64, *self.MAIS3), [])

    def test_mais_3_e_excecao(self):
        q = []
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append((l["selecao"], m))):
            self.assertEqual(self.rodar(0.65, {5.5: (2.9, 1.38)}, {5.5: (2.6, 1.52)}), [])        # valor bom na Pinnacle, mas não na nossa conta
            self.assertEqual(self.rodar(0.70, {5.5: (3.2, 1.33)}, {5.5: (2.905, 1.432)}), [])       # odd paga, valor abaixo de 6%
        self.assertEqual(q, [("Over 5.5", "over à frente: mais 3 gols sem risco x retorno")] * 2)

    def test_travas(self):
        self.assertEqual(self.rodar(0.70, *self.MAIS2, gc=3, gf=0), [])                         # 3 gols de diferença
        self.assertEqual(self.rodar(0.70, {4.5: (1.70, 2.1)}, {4.5: (1.72, 2.12)}), [])          # sem valor
        self.assertEqual(self.rodar(0.70, {4.5: (1.85, 1.95)}, {}), [])                          # sem Pinnacle
        av = []
        self.assertEqual(len(self.rodar(0.60, *self.MAIS2, av=av)), 1)
        self.assertEqual(self.rodar(0.60, *self.MAIS2, av=av), [])                               # um por jogo

    def test_mais_3_rolando(self):
        self.assertAlmostEqual(aovivo.chance_mais(3, 30, 0.70), 0.49, delta=0.01)
        self.assertGreater(aovivo.chance_mais(3, 30, 0.70), aovivo.chance_mais(3, 30, 0.70, 2))      # jogo parado: chance menor
        mom = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 3, "chutes_f": 2, "gol_c": 1, "gol_f": 1, "cantos_c": 1, "cantos_f": 0}
        e, q = {"event": {"id": 1, "homeName": "A", "awayName": "B", "start": "2027-01-05T14:00:00Z"}}, []
        def faz(minuto=30, over25=0.70, uni=(2.4, 1.58), pin=(2.1, 1.75), gc=1, gf=0, m=mom, av=None):
            K, P = {"gols": {3.5: {"Over": uni[0], "Under": uni[1]}}}, {"gols": {3.5: {"over": pin[0], "under": pin[1]}}}
            with mock.patch.object(aovivo, "quase", lambda av, ch, l, f: q.append(f)):
                return aovivo._mais3(CFG, e, LIGA, "A", "B", gc, gf, minuto, K, P, m, over25, [] if av is None else av)
        r = faz()
        self.assertEqual([(x[0]["selecao"], x[0]["gols_a_frente"]) for x in r], [("Over 3.5", 3)])
        self.assertLessEqual(r[0][0]["stake_pct"], 0.005)
        self.assertFalse(odd_alta.barrada(CFG, r[0][0]))
        self.assertEqual([faz(19), faz(61), faz(over25=0.57), faz(over25=None), faz(m=None), faz(m=dict(mom, verm_c=1))], [[]] * 6)
        self.assertEqual(q, [])
        self.assertEqual(faz(55), [])                                   # mais tarde a mesma odd não paga mais o risco
        self.assertEqual(q, ["over à frente: mais 3 gols sem risco x retorno"])
        r = faz(50, 0.70, (4.6, 1.2), (3.95, 1.31))                     # depois do intervalo a odd pode passar de 3.50
        self.assertEqual([x[0]["odd"] for x in r], [4.6])
        self.assertLessEqual(r[0][0]["stake_pct"], 0.0025)
        self.assertEqual([faz(50, 0.70, (4.2, 1.23), (3.75, 1.29)), faz(58, 0.70, (6.4, 1.11), (5.5, 1.15))], [[], []])  # folga menor que 10%; acima de 6.00
        av = []
        faz(av=av)
        self.assertEqual((faz(av=av), av), ([], ["1|mais3"]))           # um por jogo, sem gastar a vez dos outros alertas

    def test_guarda_a_chance_antes_do_jogo(self):
        self.assertAlmostEqual(aovivo._over25({"totals": {2.5: {"over": 1.5, "under": 2.7}}}), 0.64, delta=0.02)
        self.assertIsNone(aovivo._over25({"totals": {3.5: {"over": 1.5, "under": 2.7}}}))
        self.assertIsNone(aovivo._over25({}))


if __name__ == "__main__":
    unittest.main()
