"""Canto limite: só consulta a Unibet nos minutos em que a odd pode pagar e em jogo que ainda pode alertar (pedido do usuário, 28/12/2026)."""
import apoio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import canto_limite as cl
import fotos_cantos

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
V = {"id": 1, "liga": "Premier League", "jogo": "A x B", "inicio": None, "per": "SECOND_HALF", "min": 85, "placar": [1, 0], "corre": True, "cantos": [5, 3], "verm": [0, 0]}
T1 = {"per": "FIRST_HALF"}


class LeituraCurta(unittest.TestCase):
    def test_minutos(self):
        ver = lambda m, aberto=False, **k: cl.vale_ler(CFG, dict(V, min=m, **k), aberto)
        self.assertEqual([m for m in range(70, 100) if ver(m)], [83, 84, 85, 86, 87])
        self.assertEqual([m for m in range(20, 55) if ver(m, **T1)], [38, 39, 40, 41, 42])
        self.assertEqual((ver(88, True), ver(43, True, **T1), ver(82, True)), ("FT", "1T", None))   # linha ainda aberta: segue até fechar

    def test_so_jogo_que_pode_alertar(self):
        for k in ({"placar": [3, 0]}, {"verm": [1, 0]}, {"cantos": None}, {"cantos": [5, None]}, {"corre": False}, {"liga": "Pro League (Bélgica)"}, {"liga": "Copa da Turquia"}, {"per": None}):
            self.assertIsNone(cl.vale_ler(CFG, dict(V, **k)), k)
        for k in ({"verm": None}, {"placar": [2, 0]}, {"liga": "Primeira Liga"}, {"liga": "Championship"}):
            self.assertEqual(cl.vale_ler(CFG, dict(V, **k)), "FT", k)
        plano = lambda **k: [{"evento_id": "k1", "tempo": "FT", "boa": True, **k}]
        self.assertIsNone(cl.vale_ler(CFG, V, plan=plano()))                                      # já entrou neste tempo
        for k in ({"boa": False}, {"tempo": "1T"}, {"evento_id": "k2"}):
            self.assertEqual(cl.vale_ler(CFG, V, plan=plano(**k)), "FT")
        self.assertEqual(cl.vale_ler(dict(CFG, canto_limite_leitura_curta=False), dict(V, min=80)), "FT")   # desligada: como antes

    def test_no_monitor(self):
        """As consultas de um jogo do 78' ao 95': só na janela, e uma a mais se a linha ainda estava aberta."""
        def ler(fecha):
            lidos, rodou = [], []
            with tempfile.TemporaryDirectory() as t, mock.patch.multiple(fotos_cantos, LIDA=[True], VISTOS={}, FEITA={}, COM_ODD={}, ABERTO={}, ULTIMA={}, PASTA=Path(t), salvar_placares=lambda a: None), \
                    mock.patch.object(cl, "ler", list), mock.patch.object(cl, "rodar", lambda c, f, m: rodou.extend(v["min"] for v, K in f if K)):
                for m in range(78, 96):
                    fotos_cantos.LIDA[0] = True
                    fotos_cantos.VISTOS[1] = dict(V, min=m)

                    def consultar(i, m=m):
                        lidos.append(m)
                        return {"escanteios": {8.5: {"Over": 1.6, "Under": 2.2}} if m < fecha else {}}
                    fotos_cantos.gravar(CFG, {}, consultar)
            return lidos, rodou
        self.assertEqual(ler(87), ([83, 84, 85, 86, 87],) * 2)
        self.assertEqual(ler(88)[0], [83, 84, 85, 86, 87, 88])


if __name__ == "__main__":
    unittest.main()
