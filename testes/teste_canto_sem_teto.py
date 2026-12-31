"""Canto limite: no fim do jogo o valor acima de 25% alerta, com aviso; no 1º tempo, só com odd até 2,20."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aovivo  # noqa: E402
import canto_limite as cl  # noqa: E402

CFG = json.loads((Path(__file__).resolve().parents[1] / "config.json").read_text(encoding="utf-8"))
LIGA = next(iter(cl.SPORT))


class SemTeto(unittest.TestCase):
    def avaliar(self, tempo, odd, prob=.5, acr=5.2, **cfg):
        per = next(k for k, v in cl.PERIODO.items() if v == tempo)
        v = {"id": 7, "per": per, "min": 40 if tempo == "1T" else 86, "corre": True, "cantos": [3, 6], "verm": [0, 0], "placar": [1, 1], "jogo": "A x B", "liga": LIGA,
             "inicio": "2026-12-30T20:00:00Z", "fav": None}
        with mock.patch.object(cl, "acrescimo", lambda *a: (acr, "previsto")), mock.patch.object(cl, "chance", lambda *a: (prob, "acréscimo")), \
                mock.patch.object(cl, "na_janela", lambda v: tempo), mock.patch.object(cl, "odd_agora", lambda *a: (odd, odd, None)):
            return cl.avaliar(dict(CFG, **cfg), v, {"x": 1}, None, [])

    def test_fim_do_jogo_acima_do_teto_alerta(self):
        a = self.avaliar("FT", 2.67)
        self.assertTrue(a["boa"] and a["ev_alto"])

    def test_primeiro_tempo_acima_do_teto_so_com_odd_ate_220(self):
        for odd, prob, boa in ((2.05, .65, True), (2.2, .6, True), (2.25, .6, False), (2.67, .5, False)):
            a = self.avaliar("1T", odd, prob)
            self.assertTrue(a["ev_alto"])
            self.assertEqual(a["boa"], boa, odd)
        self.assertFalse(self.avaliar("1T", 2.05, .65, acr=2.9)["boa"])          # acréscimo curto
        self.assertFalse(self.avaliar("1T", 2.05, .65, canto_1t_sem_teto_odd_max=0)["boa"])

    def test_limites_que_continuam(self):
        self.assertIsNone(self.avaliar("FT", 3.6))                              # odd acima de 3,50
        self.assertTrue(self.avaliar("FT", 2.67, acr=4.0)["boa"])               # mínimo de 4 no fim (decisão do usuário, 31/12/2026)
        self.assertFalse(self.avaliar("FT", 2.67, acr=3.9)["boa"])              # acréscimo curto
        self.assertFalse(self.avaliar("FT", 2.67, canto_fim_sem_teto=False)["boa"])

    def test_mensagem_avisa_so_quando_o_valor_e_alto(self):
        for odd, alto in ((2.67, True), (2.2, False)):
            cl.FILA[:] = [(self.avaliar("FT", odd), None)]
            (linha, msg), = cl.alertas(CFG, aovivo._msg)
            self.assertEqual("confira a linha e a odd na casa" in str(msg), alto)
            self.assertEqual(linha.get("ev_alto", False), alto)
            self.assertLessEqual(linha["stake_pct"], CFG.get("canto_limite_aposta_maxima_pct", .01))


if __name__ == "__main__":
    unittest.main()
