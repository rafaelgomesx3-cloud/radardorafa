"""Canto limite: no fim do jogo o valor acima de 25% alerta, com aviso; no 1º tempo, só com odd até 2,20."""
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aovivo  # noqa: E402
import canto_limite as cl  # noqa: E402
import cantos_movi  # noqa: E402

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

    def test_outra_fonte_com_menos_cantos_segura(self):
        """Dundee x Dundee Utd, 02/01/2027: 9 cantos na nossa fonte e 8 na outra. Só anota; quando ela confirma, alerta. Sem resposta, alerta como antes."""
        v, plan = {"id": 7, "jogo": "A x B", "cantos": [3, 6]}, []
        boa = self.avaliar("FT", 2.67)
        aval = lambda cfg, v, K, mom, p: None if any(x.get("boa") for x in p) else dict(boa)
        with mock.patch.object(cl, "avaliar", aval), mock.patch.object(cl, "na_janela", lambda v: "FT"), mock.patch.object(cl, "ler", lambda: plan), mock.patch.object(cl, "_salvar", lambda p: None), \
                mock.patch.object(cl, "favorito", lambda v: None), mock.patch.object(cl, "contexto_jogo", lambda *a: []):
            for dela, saem in ((8, 0), (8, 0), (9, 1), (9, 0)):
                cl.FILA.clear()
                with mock.patch.object(cantos_movi, "confirmar", lambda c, j, n, k: dela):
                    cl.rodar(CFG, [(v, {"x": 1})], lambda i: None)
                self.assertEqual(len(cl.alertas(CFG, aovivo._msg)), saem)
            self.assertEqual([(x["boa"], x["cantos_movi"]) for x in plan], [(False, 8), (True, 9)])
            for dela in (None, 10):
                plan.clear()
                with mock.patch.object(cantos_movi, "confirmar", lambda c, j, n, k: dela):
                    cl.rodar(CFG, [(v, {"x": 1})], lambda i: None)
                self.assertTrue(plan[0]["boa"])

    def test_confirma_em_segundos(self):
        """Ela ainda conta menos: pergunta de novo em 4 e 8 s, uma vez por jogo; confirmou, sai na hora."""
        for seq, quer, esperas in (([9], 9, 0), ([8, 9], 9, 1), ([8, 8, 9], 9, 2), ([8, 8, 8], 8, 2), ([8, None, None], 8, 2), ([None], None, 0)):
            cantos_movi._INSISTIU.clear()
            with mock.patch.object(cantos_movi, "contagem", mock.Mock(side_effect=seq)), mock.patch.object(cantos_movi.time, "sleep") as dorme:
                self.assertEqual(cantos_movi.confirmar(CFG, "A x B", 9, ("k7", "FT")), quer)
                self.assertEqual(dorme.call_count, esperas)
        with mock.patch.object(cantos_movi, "contagem", mock.Mock(side_effect=[8])), mock.patch.object(cantos_movi.time, "sleep") as dorme:
            cantos_movi._INSISTIU.add(("k7", "FT"))
            self.assertEqual((cantos_movi.confirmar(CFG, "A x B", 9, ("k7", "FT")), dorme.call_count), (8, 0))

    def test_contagem_da_outra_fonte(self):
        agora = datetime.now(timezone.utc)
        jogo = lambda idade=5, **k: {"matches": [{"home": "Dundee", "away": "Dundee Utd", "in_play": True, "league": "Scotland", "stats": {"home": {"corners": 4}, "away": {"corners": 4}, "clock": {"minute": 84},
                                     "updated_at": f"{agora - timedelta(seconds=idade):%Y-%m-%dT%H:%M:%S}.123456789Z"}, **k}]}
        for resp, gasta, quer in ((jogo(), True, 8), (jogo(200), True, None), (jogo(stats=None), True, None), ({}, True, None), (TimeoutError(), True, None), (jogo(), False, None)):
            cantos_movi._ALERTA[:] = [-1e9, None]
            with mock.patch.object(cantos_movi.movi, "_chave", lambda: "x"), mock.patch.object(cantos_movi.movi, "gastar_futebol", lambda: gasta), \
                    mock.patch.object(cantos_movi, "_abrir", mock.Mock(side_effect=[resp])) as abrir, mock.patch.dict(cantos_movi._EST, ate=0.0):
                self.assertEqual([cantos_movi.contagem(CFG, "Dundee x Dundee Utd") for _ in range(2)], [quer] * 2)
                self.assertLessEqual(abrir.call_count, 1)
                self.assertIsNone(cantos_movi.contagem({}, "Dundee x Dundee Utd"))

    def test_mensagem_avisa_so_quando_o_valor_e_alto(self):
        for odd, alto in ((2.67, True), (2.2, False)):
            cl.FILA[:] = [(self.avaliar("FT", odd), None)]
            (linha, msg), = cl.alertas(CFG, aovivo._msg)
            self.assertEqual("confira a linha e a odd na casa" in str(msg), alto)
            self.assertEqual(linha.get("ev_alto", False), alto)
            self.assertLessEqual(linha["stake_pct"], CFG.get("canto_limite_aposta_maxima_pct", .01))


if __name__ == "__main__":
    unittest.main()
