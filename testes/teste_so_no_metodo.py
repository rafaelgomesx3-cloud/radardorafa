"""Odds por jogo só dentro do método (27/12/2026): 3+ gols ou expulsão não consulta; favorito com jogador a mais e sem vencer, sempre."""
import unittest
from unittest import mock

import apoio  # noqa: F401
import aovivo
import teste_favorito_atras as base

CFG = dict(base.CFG, economia_ligada=True)


def fora(gc, gf, verm=(0, 0), fav="casa", igual=False, cfg=CFG):
    with mock.patch.dict(aovivo.HIST, {7: [(50, {"verm_c": verm[0], "verm_f": verm[1]})]}, clear=True):
        return aovivo.fora_do_metodo(cfg, 7, gc, gf, fav, igual)


class Metodo(unittest.TestCase):
    def test_placar(self):
        self.assertEqual([fora(*p) for p in ((0, 0), (0, 1), (0, 2), (2, 0), (3, 0), (0, 3), (4, 1))], [False] * 4 + [True] * 3)

    def test_favorito_com_jogador_a_mais_nunca_corta(self):
        for verm in ((0, 1), (0, 2), (0, 3), (1, 2)):                      # um ou mais a menos no adversário
            for p in ((0, 0), (1, 1), (0, 1), (0, 2), (1, 2)):
                self.assertFalse(fora(*p, verm=verm), (verm, p))
                self.assertFalse(fora(p[1], p[0], verm=verm[::-1], fav="fora"), (verm, p))

    def test_outras_expulsoes_cortam(self):
        self.assertTrue(fora(0, 1, (1, 0)))                               # favorito com um a menos
        self.assertTrue(fora(0, 0, (1, 1)))                               # iguais em campo
        self.assertTrue(fora(1, 0, (0, 1)))                               # favorito já vence
        self.assertTrue(fora(0, 0, (0, 1), None))                         # sem favorito
        self.assertTrue(fora(0, 0, (0, 1), "casa", True))                 # jogo equilibrado
        self.assertTrue(fora(0, 3, (0, 1)))                               # perdendo por 3

    def test_botao(self):
        self.assertFalse(fora(5, 0, cfg=dict(CFG, economia_ligada=False)))

    def test_monitor_so_pula_as_odds_do_jogo(self):
        """Com 3+ gols não lê as odds do jogo; perdendo por 1 lê. O jogo segue nas outras regras."""
        for placar, minimo in (((0, 3), 0), ((0, 1), 1)):
            lidas, real = [], aovivo.checar
            t = base.FavoritoAtras()

            def checar(cfg, fav, av):
                K = aovivo.kambi_totais_ao_vivo
                with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: lidas.append(i) or K(i)), mock.patch.object(aovivo, "lado_favorito", wraps=aovivo.lado_favorito) as lf:
                    r = real(cfg, fav, av)
                    self.assertGreaterEqual(lf.call_count, 2)              # chegou à regra do favorito, depois da consulta
                    return r
            with mock.patch.object(aovivo, "checar", checar):
                a = t.rodar(placar=placar, idade=600, cfg=dict(CFG, sem_pinnacle=False))
            self.assertEqual((len(lidas) >= 1, a), (bool(minimo), []), placar)


if __name__ == "__main__":
    unittest.main()
