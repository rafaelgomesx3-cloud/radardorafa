"""Over de gols pela nossa conta, meio a meio com a odd da Unibet, nos jogos com pressão em que a Pinnacle não confirmou (pedido do usuário, 28/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from unittest import mock

import aovivo
import odd_propria
import teste_favorito_atras as base  # o módulo, para não repetir os testes dele aqui

CFG, MORNO = dict(base.CFG, futebol_under_vivo=True), base.MORNO   # o under ao vivo está desligado no ar; a regra dele segue testada

FORTE = dict(MORNO, chutes_c=4, chutes_f=0, gol_c=2)


class Lidos(dict):
    """Jogos que a volta já leu na Unibet (o monitor limpa a lista no começo de cada volta)."""
    def clear(self):
        pass


class OddPropriaFutebol(unittest.TestCase):
    def rodar(self, lidos=(7,), **k):
        with mock.patch.object(aovivo, "_K_VOLTA", Lidos.fromkeys(lidos)):
            return base.FavoritoAtras().rodar(**{"odd": 2.4, "placar": (1, 0), "pin": None, "mom": FORTE, "kambi": 1.88, **k})

    def test_alerta_e_marca(self):
        (x, m), = self.rodar()
        p = aovivo.chance_mais(1, 58, .55)
        self.assertEqual((x["selecao"], x["odd_propria"], x["sem_pinnacle"], x["stake"]), ("Over 1.5", True, True, 50.0))
        self.assertAlmostEqual(x["chance_propria"], p, places=3)
        self.assertLess(1 / x["odd_justa"], x["chance_propria"])                       # a chance usada é a mista, menor que a nossa sozinha
        self.assertGreaterEqual(x["ev"] if x["ev"] < 1 else x["ev"] / 100, .03)
        t = " ".join(a for a, _ in m)
        self.assertIn("junto com a odd da casa", t)
        self.assertNotIn("Unibet", t)
        self.assertGreater(p, .5)

    def test_nao_alerta(self):
        nada = lambda x: [a for a, _ in x if a.get("odd_propria")]
        for k in ({"cfg": dict(CFG, odd_propria_futebol=False)}, {"mom": MORNO}, {"mom": dict(FORTE, verm_f=1)}, {"mom": None}, {"placar": (3, 0)}, {"kambi": 1.52}, {"minuto": 81}, {"minuto": 9}, {"lidos": ()}):
            self.assertEqual(nada(self.rodar(**k)), [], k)

    def test_pinnacle_confirmando_segue_como_antes(self):
        a = self.rodar(pin=(1.75, 2.12), kambi=1.92)
        self.assertEqual([x.get("odd_propria") for x, _ in a], [None])

    def test_um_por_placar(self):
        av = []
        self.assertEqual([len(self.rodar(av=av)), len(self.rodar(av=av))], [1, 0])

    def under(self, **k):
        """Jogo morno, 1 a 0 aos 58', chance de Over 2.5 de 55% antes do jogo."""
        a = self.rodar(**{"cfg": CFG, "mom": MORNO, "kambi": 1.5, "mais": {1.5: {"Over": 1.42, "Under": 3.5}, 2.5: {"Over": 2.7, "Under": 1.72}}, **k})
        return [x for x, _ in a if x["selecao"].startswith("Under")]

    def test_under_sem_a_pinnacle(self):
        x, = self.under()
        self.assertEqual((x["selecao"], x["odd_propria"], x["stake"]), ("Under 2.5", True, 50.0))
        self.assertAlmostEqual(x["chance_propria"], 1 - aovivo.chance_mais(2, 58, .55), places=3)

    def test_under_nao_sai(self):
        for k in ({"cfg": dict(CFG, under_propria=False)}, {"mom": FORTE}, {"mom": dict(MORNO, verm_c=1)}, {"mom": None}, {"placar": (2, 0)}, {"lidos": ()},
                  {"mais": {2.5: {"Over": 2.5, "Under": 1.5}}}, {"av": ["7|gols|Over|1-0"]}, {"av": ["7|gols|Under|1-0"]}):
            self.assertEqual(self.under(**k), [], k)

    def test_under_da_pinnacle_so_anota(self):
        """O preço que antes alertava pela Pinnacle e que a nossa conta não aprova: vai só para as quase entradas."""
        def ver(cfg):
            t = base.FavoritoAtras()
            a = t.rodar(odd=2.4, placar=(1, 0), pin=(2.25, 1.70), kambi=1.92, mom=MORNO, cfg=cfg)
            return [x["selecao"] for x, _ in a], t.q
        self.assertEqual(ver(dict(CFG, under_propria=False)), (["Under 1.5"], []))                    # antes: alertava
        self.assertEqual(ver(CFG), ([], [("Under 1.5", "under pela Pinnacle: agora vale a nossa conta")]))

    def test_under_desligado_ao_vivo(self):
        """Pedido do usuário, 01/01/2027: under no futebol só no pré-jogo. Nem a nossa conta, nem a Pinnacle, nem a última porta; o over e o basquete seguem."""
        ar = dict(CFG, futebol_under_vivo=False)
        self.assertIs(base.CFG.get("futebol_under_vivo"), False)                               # é o que está no ar
        self.assertEqual(self.under(cfg=ar), [])
        for propria in (True, False):
            t = base.FavoritoAtras()
            a = t.rodar(odd=2.4, placar=(1, 0), pin=(2.25, 1.70), kambi=1.92, mom=MORNO, cfg=dict(ar, under_propria=propria))
            self.assertEqual(([x["selecao"] for x, _ in a], t.q), ([], []))
        self.assertEqual([x["selecao"] for x, _ in self.rodar(cfg=ar)], ["Over 1.5"])

    def test_ultima_porta(self):
        vistos = []
        def para(cfg, al):
            vistos.extend((x["esporte"], x["selecao"]) for x, _ in al)
            raise StopIteration
        al = [({"esporte": e, "selecao": s}, []) for e, s in (("Futebol", "Under 2.5"), ("Futebol", "Arsenal Under 4.5"), ("Futebol", "Over 2.5"), ("Basquete", "Under 210.5"))]
        with mock.patch.object(aovivo.odd_alta, "separar", para), self.assertRaises(StopIteration):
            aovivo.despachar(dict(CFG, futebol_under_vivo=False), al, [])
        self.assertEqual(vistos, [("Futebol", "Over 2.5"), ("Basquete", "Under 210.5")])

    def test_mista_mais_exigente_que_a_nossa(self):
        self.assertLess(odd_propria.mista(.6, 1.87, 1.87) * 1.87 - 1, .6 * 1.87 - 1)


if __name__ == "__main__":
    unittest.main()
