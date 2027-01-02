"""Pontos de um time: a linha que as casas esperam sai do meio de várias casas, não da primeira da lista (01/01/2027, Pistons Over 116.5)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import aovivo_nba
import nba_creditos as n
import pinnodds
import propline


def casa(t, h, ot=(1.9, 1.9), oh=(1.9, 1.9), idade=0):
    hora = datetime.now(timezone.utc) - timedelta(seconds=idade)
    return {"totals": {t: {"over": ot[0], "under": ot[1]}}, "spreads": {h: {"home": oh[0], "away": oh[1]}}, "horas": {("totals", t): hora, ("spreads", h): hora}}


BOA, TORTA = casa(227.5, -11.5), casa(223.5, 3.5, (2.26, 1.481), (6.4, 1.04))      # a torta é a da Betfair em Pelicans x Lakers, 31/12/2026


class Time(unittest.TestCase):
    def test_o_meio_das_casas(self):
        cs, k = n.pontos_pelas_casas([TORTA, casa(227.5, -5.5), BOA, casa(228.5, -11.5), BOA], 42)
        self.assertEqual(k, 4)                                                       # a torta não conta; a que destoa (116,5) não manda
        self.assertAlmostEqual(cs[0], 119.5, delta=.01)
        self.assertAlmostEqual(cs[1], 108, delta=.3)

    def test_as_odds_contam(self):
        self.assertGreater(n.pontos_pelas_casas([casa(227.5, -11.5, (1.8, 2.0))], 42)[0][0], 119.6)

    def test_sem_casa_que_sirva(self):
        sem = {"totals": {220.5: {"over": 1.9, "under": 1.9}}, "spreads": {}, "horas": {}}
        for g in ([], [TORTA], [casa(227.5, -11.5, idade=propline.NOVA + 5)], [sem]):
            self.assertEqual(n.pontos_pelas_casas(g, 42), ([], 0))

    def alerta(self, casas, pinn):
        """O jogo de 01/01: 108x93, nossa projeção de 120 pontos para o Pistons. pinn = o que a Pinnacle responde, ou None sem resposta."""
        saiu = []
        cfg = {"nba_time_over": [36, 44], "nba_relogio_parado": 0}
        agora = lambda cfg, i, c, f, dec, bastam: pinn or (None if bastam else False)
        with mock.patch.object(n.el_vivo, "precos", lambda *a, **k: [("x", g) for g in casas]), mock.patch.object(propline, "ativa", lambda: True), mock.patch.object(propline, "parado_ha", lambda i: 60), \
                mock.patch.object(pinnodds, "time_agora", agora), mock.patch.object(pinnodds, "time_antes", lambda *a: None), mock.patch.object(aovivo_nba.sem_preco, "ja", lambda *a: False), \
                mock.patch.object(n.sem_preco, "enviar", lambda c, r, m: saiu.append(r["selecao"]) or True):
            n.pontos_de_um_time(cfg, {"id": 1, "homeName": "Detroit Pistons", "awayName": "Orlando Magic", "start": "2027-01-02T00:30:00Z"}, 42.35, 108, 93, (120, 105), 60)
        return saiu

    def test_o_alerta_do_pistons_nao_sai_mais(self):
        errada = casa(227.5, -5.5)                                                   # só ela: 116,5
        self.assertEqual(self.alerta([errada], None), [])                            # uma casa só, sem a Pinnacle: não sai
        self.assertEqual(self.alerta([errada, BOA, BOA], None), [])                  # o meio diz 119,5: não há valor
        self.assertEqual(self.alerta([errada] * 3, (119.5, 108.2)), [])              # a Pinnacle manda
        self.assertEqual(self.alerta([errada], (116.5, 110)), ["Detroit Pistons Over 116.5"])
        self.assertEqual(self.alerta([errada] * 3, None), ["Detroit Pistons Over 116.5"])    # várias casas de acordo: o valor de verdade continua saindo


if __name__ == "__main__":
    unittest.main()
