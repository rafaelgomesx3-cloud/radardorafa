"""Trava das 1.000 consultas por dia da PropLine: guarda a EuroLeague, desacelera a NBA e passa para a The Odds API (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import cota_propline as c
import el_vivo
import propline
import teste_propline as base

NOITE = datetime(2026, 12, 30, 0, 5, tzinfo=timezone.utc)          # 21h05 de Brasília, cota recém-virada
FAIXA = (6, 35, 44.02)
h = lambda *ms: [NOITE + timedelta(minutes=m) for m in ms]
CHEIA = h(0, 0, 30, 30, 60, 60, 90, 120, 150, 180, 210, 210)


def el(n, ini=NOITE + timedelta(hours=17, minutes=40)):
    return [(i, 2026, ini + timedelta(minutes=30 * i), "A", "B") for i in range(n)]


class Contas(unittest.TestCase):
    def test_guarda_so_a_euroleague_que_falta(self):
        self.assertEqual(c.guardado(el(5), set(), NOITE), 145)
        self.assertEqual(c.guardado(el(5), {(0, "fim")}, NOITE), 120)
        self.assertEqual(c.guardado(el(5, NOITE + timedelta(days=1)), set(), NOITE), 0)       # depois da virada: outra cota
        self.assertEqual(c.guardado(el(1, NOITE - timedelta(hours=5)), set(), NOITE), 0)

    def test_rodada_cheia_das_duas_cabe_no_ritmo_normal(self):
        self.assertEqual(c.passos(990, c.guardado(el(5), set(), NOITE), *c.falta(CHEIA, NOITE, *FAIXA)), (c.FORA, c.RETA))

    def test_aperta_primeiro_fora_da_reta(self):
        fora, reta = c.falta(CHEIA, NOITE, *FAIXA)
        a, b = c.passos(145 + 20 + reta * 3 + 30, 145, fora, reta)
        self.assertTrue(c.FORA < a <= c.FORA_MAX and b == c.RETA, (a, b))
        a, b = c.passos(145 + 20 + reta * 2, 145, fora, reta)
        self.assertTrue(a == c.FORA_MAX and c.RETA < b <= c.RETA_MAX, (a, b))
        self.assertIsNone(c.passos(165, 145, fora, reta))
        self.assertEqual(c.passos(None, 145, fora, reta), (c.FORA, c.RETA))

    def test_simulada_nunca_toca_na_parte_da_euroleague(self):
        for resta in (990, 700, 500, 300, 200):
            t, prox, usadas = NOITE, NOITE, resta
            while t < NOITE + timedelta(hours=8):
                p = c.passos(usadas, 145, *c.falta(CHEIA, t, *FAIXA))
                idades = [(t - i).total_seconds() / 60 for i in CHEIA]
                roda = [i for i in idades if c.relogio(6) <= i <= c.relogio(44.02)]
                if roda and p and t >= prox:
                    usadas -= 1
                    prox = t + timedelta(seconds=p[1 if any(i >= c.relogio(35) for i in roda) else 0])
                t += timedelta(seconds=20)
            self.assertGreaterEqual(usadas, 165, resta)


class Volta(unittest.TestCase):
    def test_erro_na_conta_nao_derruba(self):
        with mock.patch.object(c, "falta", side_effect=ValueError):
            self.assertEqual(c.nba([], {1: 30}, FAIXA), (c.FORA, c.RETA))

    def test_so_a_reta_final(self):
        self.assertEqual(c.passos(500, 0, 0, 60), (c.FORA, c.RETA))
        self.assertEqual(c.passos(120, 0, 0, 60), (c.FORA, 36))

    def test_jogo_no_intervalo_conta(self):
        ini = (NOITE - timedelta(minutes=65)).isoformat()
        with mock.patch.object(c, "_agora", lambda: NOITE), mock.patch.object(c, "passos", side_effect=lambda r, g, f, n: (f, n)):
            f, n = c.nba([{"id": 1, "datetime": ini, "status_state": "in"}, {"id": 2, "datetime": ini, "status_state": "post"}], {}, FAIXA)
        self.assertTrue(30 < f < 45 and 20 < n < 30, (f, n))


class NoMonitor(base.ComChave):
    """Sobrou só a parte da EuroLeague: a NBA larga a PropLine e usa 1 crédito da The Odds API."""
    for _n in [n for n in dir(base.ComChave) if n.startswith("test_")]:
        locals()[_n] = None

    def test_passa_para_a_the_odds_api(self):
        agora = datetime.now(timezone.utc)
        with mock.patch.dict(el_vivo._AGENDA, {"jogos": [(9, 2026, agora, "A", "B")], "t": 1e9}), mock.patch.object(c, "virada", lambda a: a + timedelta(hours=5)):
            propline._EST["resta"] = 60
            (a, _), = self.volta(42)
            self.assertEqual((self.pl, len(self.pagas), a["odd"]), ([], 1, 1.95))
            self.assertTrue(propline.ativa())                                  # para a EuroLeague ela segue ligada

    def test_com_folga_segue_na_propline(self):
        propline._EST["resta"] = 900
        self.assertEqual((len(self.volta(42)), len(self.pl), self.pagas), (1, 1, []))


if __name__ == "__main__":
    unittest.main()
