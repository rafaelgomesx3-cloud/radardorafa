"""Trava das 1.000 consultas por dia da PropLine: guarda a EuroLeague, desacelera a NBA e passa para a The Odds API (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import aovivo
import coletor
import cota_propline as c
import el_vivo
import fontes
import nba_creditos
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
        self.assertEqual((c.guardado_max(el(5), set(), NOITE), c.guardado_max(el(1) + el(1), set(), NOITE)), (295, 75))                          # mesmo horário: a mesma consulta serve aos dois
        self.assertEqual(c.guardado(el(5), {(0, "fim")}, NOITE), 120)
        self.assertEqual(c.guardado(el(5, NOITE + timedelta(days=1)), set(), NOITE), 0)       # depois da virada: outra cota
        self.assertEqual(c.guardado(el(1, NOITE - timedelta(hours=5)), set(), NOITE), 0)

    def test_rodada_cheia_das_duas_desce_um_degrau_de_cada_vez(self):
        self.assertEqual(c.passos(990, c.guardado(el(5), set(), NOITE), *c.falta(CHEIA, NOITE, *FAIXA), c.guardado_max(el(5), set(), NOITE)), (c.FORA, 20))                # 12 jogos + 5 da EuroLeague: ritmo normal
        self.assertEqual(c.passos(990, 20, *c.falta(CHEIA, NOITE, *FAIXA)), (30, 15))
        self.assertEqual(c.passos(990, 0, *c.falta(CHEIA[:6], NOITE, *FAIXA)), c.RAPIDO)            # noite comum: ritmo máximo

    def test_aperta_primeiro_fora_da_reta(self):
        fora, reta = c.falta(CHEIA, NOITE, *FAIXA)
        a, b = c.passos(145 + propline.RESERVA + reta * 3 + 30, 145, fora, reta)
        self.assertTrue(c.FORA < a <= c.FORA_MAX and b == c.RETA, (a, b))
        a, b = c.passos(145 + propline.RESERVA + reta * 2, 145, fora, reta)
        self.assertTrue(a == c.FORA_MAX and c.RETA < b <= c.RETA_MAX, (a, b))
        self.assertIsNone(c.passos(145 + propline.RESERVA, 145, fora, reta))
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
            self.assertGreaterEqual(usadas, 145 + propline.RESERVA, resta)


class Euroleague(unittest.TestCase):
    def test_maximo_enquanto_couber(self):
        with mock.patch.object(c, "_agora", lambda: NOITE):
            for resta, quer in ((None, 15), (900, 15), (275 + propline.RESERVA, 15), (270 + propline.RESERVA, 40)):
                with mock.patch.dict(propline._EST, {"resta": resta}):
                    self.assertEqual(c.ritmo_el(el(5), set()), quer, resta)


class Volta(unittest.TestCase):
    def test_erro_na_conta_nao_derruba(self):
        with mock.patch.object(c, "falta", side_effect=ValueError):
            self.assertEqual(c.nba([], {1: 30}, FAIXA), (c.FORA, c.RETA))

    def test_so_a_reta_final(self):
        self.assertEqual(c.passos(500, 0, 0, 60), c.RAPIDO)
        self.assertEqual(c.passos(185 + propline.RESERVA, 0, 0, 60), (c.FORA, c.RETA))
        self.assertEqual(c.passos(100 + propline.RESERVA, 0, 0, 60), (c.FORA, 36))

    def test_jogo_no_intervalo_conta(self):
        ini = (NOITE - timedelta(minutes=65)).isoformat()
        with mock.patch.object(c, "_agora", lambda: NOITE), mock.patch.object(c, "passos", side_effect=lambda r, g, f, n, m: (f, n)):
            f, n = c.nba([{"id": 1, "datetime": ini, "status_state": "in"}, {"id": 2, "datetime": ini, "status_state": "post"}], {}, FAIXA)
        self.assertTrue(30 < f < 45 and 20 < n < 30, (f, n))


class Pausa(unittest.TestCase):
    def test_volta_curta_so_com_a_nba_na_janela(self):
        cfg = {"aovivo_pausa_seg": 60, "aovivo_pausa_jogo_seg": 30, "nba_pausa_seg": 15}
        for liga, dec, quer in ((True, 30, 15), (True, 3, 30), (True, 46, 30), (False, 30, 30)):
            with mock.patch.dict(coletor.RITMO, {"jogos": 1, "falha": False}), mock.patch.object(fontes, "NBA_CREDITOS", [liga]), mock.patch.object(fontes, "janela_canto", lambda: False), \
                    mock.patch.object(nba_creditos, "VIVOS", [({"id": 1}, dec, 50, 50)]):
                self.assertEqual(aovivo.pausa(cfg), quer, (liga, dec))
        with mock.patch.dict(coletor.RITMO, {"jogos": 1, "falha": False}), mock.patch.object(el_vivo, "NA_JANELA", [time.monotonic()]), mock.patch.object(fontes, "janela_canto", lambda: False):
            self.assertEqual(aovivo.pausa(cfg), 15)                            # EuroLeague dos 30 aos 37 min
        with mock.patch.dict(coletor.RITMO, {"jogos": 1, "falha": True}), mock.patch.object(nba_creditos, "VIVOS", [({"id": 1}, 30, 50, 50)]):
            self.assertEqual(aovivo.pausa(cfg), 60)                            # fonte falhando: não insiste


class NoMonitor(base.ComChave):
    """Sobrou só a parte da EuroLeague: a NBA larga a PropLine e usa 1 crédito da The Odds API."""
    for _n in [n for n in dir(base.ComChave) if n.startswith("test_")]:
        locals()[_n] = None

    def test_passa_para_a_the_odds_api(self):
        agora = datetime.now(timezone.utc)
        with mock.patch.dict(el_vivo._AGENDA, {"jogos": [(9, 2026, agora, "A", "B")], "t": 1e9}), mock.patch.object(c, "virada", lambda a: a + timedelta(hours=5)):
            propline._EST["resta"] = 45 + propline.RESERVA
            (a, _), = self.volta(42)
            self.assertEqual((self.pl, len(self.pagas), a["odd"]), ([], 1, 1.95))
            self.assertTrue(propline.ativa())                                  # para a EuroLeague ela segue ligada

    def test_cota_nova_as_21h_volta_para_a_propline(self):
        h, mes = [datetime(2026, 12, 30, 23, 50, tzinfo=timezone.utc)], el_vivo._ODDS["resta"]
        self.addCleanup(lambda: (c._DIA.__setitem__(0, None), el_vivo._ODDS.update(resta=mes)))
        c._DIA[0] = None
        with mock.patch.object(c, "_agora", lambda: h[0]):
            propline._EST["resta"], el_vivo._ODDS["resta"] = 1, 17
            self.volta(42)
            self.assertEqual((self.pl, propline._EST["resta"]), ([], 1))       # cota no fim: não pergunta
            h[0] = datetime(2026, 12, 31, 0, 1, tzinfo=timezone.utc)
            c.renovar()
            self.assertEqual(propline._EST["resta"], 1)                        # folga de dois minutos
            h[0] = datetime(2026, 12, 31, 0, 3, tzinfo=timezone.utc)
            propline._EST["ate"] = time.monotonic() + 999
            c.renovar()
            self.assertTrue(propline.ativa())
            self.assertEqual((propline._EST["resta"], el_vivo._ODDS["resta"] is None), (None, False))
            self.volta(42)
            self.assertEqual(len(self.pl), 1)
            el_vivo._ODDS["resta"], h[0] = 17, datetime(2027, 1, 1, 0, 3, tzinfo=timezone.utc)
            c.renovar()
            self.assertIsNone(el_vivo._ODDS["resta"])                          # mês novo: créditos novos

    def test_com_folga_segue_na_propline(self):
        propline._EST["resta"] = 900
        self.assertEqual((len(self.volta(42)), len(self.pl), self.pagas), (1, 1, []))


if __name__ == "__main__":
    unittest.main()
