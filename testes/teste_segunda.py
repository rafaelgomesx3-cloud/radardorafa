"""Segunda chance do handicap da NBA: só se a primeira não deu para pegar, só o mesmo time, no máximo 3 mensagens, e nada a mais na planilha."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import bot
import movi
import segunda
import teste_propline as tp
from teste_nba_creditos import C, F

_VIVO = [next(v for v in vars(tp).values() if isinstance(v, type) and hasattr(v, "test_handicap_o_jogo_todo"))]          # numa lista: o unittest não roda de novo os testes dela


class Segunda(_VIVO[0]):
    for _n in [x for x in dir(_VIVO[0]) if x.startswith("test_")]:
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.cfg = {**self.cfg, "nba_segunda_chance": True}                    # desligada no config; aqui só para testar o código
        segunda._J.clear()
        self.addCleanup(segunda._J.clear)
        self.msgs = []
        for m in (mock.patch.object(bot, "enviar", lambda c, l, push=None: self.msgs.append(l)), mock.patch.object(movi, "confirmar", lambda c, p, l: l)):
            m.start()
            self.addCleanup(m.stop)

    def primeiro(self):
        """O alerta normal, já enviado."""
        self.dois(-4.5, (100, -120))
        (a, self.msg1), = self.joga(20, 50, 46)
        segunda.anotar(self.cfg, [a])
        return a

    def depois(self, hcp=-4.5, preco=(100, -120), dec=20.5, pc=50, pf=46, viu=None, passa=100):
        """Uma volta do monitor `passa` segundos depois. viu = o que se sabe da primeira (senão, o preço desta volta decide)."""
        x = segunda._J[1]
        if viu is not None:
            x.update(viu)
            x["h"] = datetime.now(timezone.utc) + timedelta(hours=1)           # o preço desta volta não fala mais da primeira
        else:
            x["h"] = datetime.now(timezone.utc) - timedelta(seconds=30)
        x["t"] = self.t + 60 - passa                                            # joga() anda 60 s
        self.dois(hcp, preco)
        self.assertEqual(self.joga(dec, pc, pf), [])                           # o caminho normal não repete
        with contextlib.redirect_stdout(io.StringIO()):
            return segunda.rodada(self.cfg, self.av)

    SUMIU = {"viu": True, "pagou": False}

    def test_sai_quando_a_primeira_sumiu(self):
        a = self.primeiro()
        self.assertEqual(self.depois(viu=self.SUMIU), [a])
        txt = "\n".join(t for t, _ in self.msgs[-1])
        self.assertIn("🔁 🏀 Segunda chance · Handicap", txt)
        self.assertEqual(len(self.msgs[-1]), len(self.msg1))                   # o mesmo modelo do alerta, sem linha a mais
        self.assertNotIn("🔴", txt)
        self.assertEqual([(s["selecao"], s["odd"]) for s in a["segunda"]], [(f"{C} -4.5", 2.0)])        # na planilha, dentro da primeira

    def test_cala_se_deu_para_pegar(self):
        self.primeiro()
        self.assertEqual((self.depois(), segunda._J[1]["pagou"], self.msgs), ([], True, []))             # a casa seguiu pagando
        self.assertEqual(self.depois(viu={}), [])                                                          # e cala no resto do jogo

    def test_preco_que_caiu_nao_conta_como_pego(self):
        self.primeiro()
        self.depois(preco=(-140, 115))
        self.assertEqual((segunda._J[1]["viu"], segunda._J[1]["pagou"]), (True, False))
        self.depois(hcp=-7.5, preco=(-110, -110))                                                          # a linha andou: vale o preço convertido
        self.assertFalse(segunda._J[1]["pagou"])

    def test_outra_linha_que_ainda_paga(self):
        self.primeiro()
        self.depois(hcp=-3.5, preco=(-105, -115))                                                          # linha mais fácil a quase o mesmo preço: a -4.5 pagava mais
        self.assertTrue(segunda._J[1]["pagou"])

    def test_sem_saber_cala(self):
        self.primeiro()
        self.assertEqual(self.depois(viu={}), [])
        self.assertFalse(segunda._J[1]["mudou"])
        self.assertEqual(len(self.depois(viu={}, pc=51)), 1)                                               # o placar mudou: a primeira já não valia

    def test_espera(self):
        self.primeiro()
        self.assertEqual(self.depois(viu=self.SUMIU, passa=60), [])
        self.assertEqual(len(self.depois(viu=self.SUMIU, passa=97)), 1)

    def test_no_maximo_tres(self):
        a = self.primeiro()
        n = [len(self.depois(viu=self.SUMIU, dec=20 + i / 2)) for i in range(1, 6)]
        self.assertEqual((sum(n), len(self.msgs), len(a["segunda"])), (2, 2, 2))

    def test_sem_valor_nao_sai(self):
        self.primeiro()
        self.assertEqual(self.depois(preco=(-125, 105), viu=self.SUMIU), [])

    def test_so_o_mesmo_time(self):
        self.primeiro()
        segunda._J[1]["p"] = {**segunda._J[1]["p"], "selecao": f"{F} -4.5"}
        self.assertEqual((self.depois(viu=self.SUMIU), self.msgs), ([], []))

    def test_stake_nunca_maior(self):
        a = self.primeiro()
        a["stake"] = 50
        self.depois(viu=self.SUMIU)
        self.assertIn("0.5 un = R$ 50", "\n".join(t for t, _ in self.msgs[-1]))

    def test_so_handicap_da_nba_e_ligada(self):
        a = self.primeiro()
        for troca, cfg in (({"mercado": "totals"}, {}), ({"sport_key": "basketball_euroleague"}, {}), ({}, {"nba_segunda_chance": False})):
            segunda._J.clear()
            segunda.anotar({**self.cfg, **cfg}, [{**a, **troca}])
            self.assertEqual(segunda._J, {})

    def test_erro_nao_derruba(self):
        self.primeiro()
        with mock.patch.object(segunda, "_olhar", side_effect=KeyError), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(segunda.rodada(self.cfg, self.av), [])


if __name__ == "__main__":
    unittest.main()
