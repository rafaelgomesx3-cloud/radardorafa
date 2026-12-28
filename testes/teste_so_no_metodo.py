"""Odds por jogo só dentro do método (27/12/2026): 3+ gols ou expulsão não consulta; favorito com jogador a mais e sem vencer, sempre."""
import unittest
from unittest import mock

import apoio  # noqa: F401
import aovivo
import teste_escanteio_time as esc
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

class JogadorAMais(esc.Escanteio):
    """Escanteios do favorito com o adversário desfalcado: só anota."""
    def ver(self, verm, placar=(0, 1), sombra=False, **k):
        self.q.clear()
        self.linhas = {5.5: {"Over": 1.9, "Under": 1.85}}
        self.st.update(verm_c=verm[0], verm_f=verm[1])
        with mock.patch.dict(esc.CFG, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9, escanteio_time_sombra=sombra):
            return len(self.rodar(*placar, **k)), [m for _, m in self.q]

    def test_so_anota_e_nunca_alerta(self):
        certo = (0, [esc.et.FILTRO_A_MAIS])
        for sombra, so in ((True, False), (False, False), (True, True), (False, True)):   # nem fora da sombra; e segue anotando com ela encerrada
            with mock.patch.dict(esc.CFG, escanteio_time_so_a_mais=so):
                for verm in ((0, 1), (0, 2), (1, 2)):
                    self.assertEqual(self.ver(verm, sombra=sombra), certo, verm)
        self.assertEqual(self.ver((0, 1), (0, 0)), certo)                  # favorito empatando
        self.assertEqual(self.ver((0, 1), av=["q|1|escanteios_time|2t|a_mais"]), (0, []))   # uma por tempo

    def test_outras_expulsoes_seguem_fora(self):
        for verm, placar in (((1, 0), (0, 1)), ((1, 1), (0, 1)), ((0, 1), (1, 0)), ((0, 1), (0, 3))):
            self.assertEqual(self.ver(verm, placar), (0, []), (verm, placar))

    def test_sem_expulsao_nada_muda(self):
        n, q = self.ver((0, 0))
        self.assertEqual((n, q), (1, []))


for _n in [x for x in dir(esc.Escanteio) if x.startswith("test_")]:
    setattr(JogadorAMais, _n, None)                                        # os testes herdados já rodam no arquivo deles

if __name__ == "__main__":
    unittest.main()
