"""Menos consultas sem tirar mercado (pedido do usuário, 28/12/2026): ficha da ESPN a cada 45 s e CS2 desligado."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from unittest import mock

import analista
import aovivo
import cs2
import sincronia

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))


def jogo(minuto, periodo="SECOND_HALF", corre=True):
    return {"event": {"id": 9, "homeName": "A", "awayName": "B", "start": "2026-12-28T18:00:00Z"}, "liveData": {"matchClock": {"minute": minuto, "periodId": periodo, "running": corre}}}


class Enxuto(unittest.TestCase):
    def test_prazo_da_ficha(self):
        v = lambda *a: aovivo._vale_ficha(CFG, jogo(*a))
        self.assertEqual([v(10, "FIRST_HALF"), v(39, "FIRST_HALF"), v(60), v(84)], [45] * 4)
        self.assertEqual([v(40, "FIRST_HALF"), v(47, "FIRST_HALF"), v(85), v(93)], [25] * 4)      # canto limite e placa: ritmo de antes
        self.assertEqual(v(45, "FIRST_HALF", False), 45)                                          # intervalo
        self.assertEqual((aovivo._vale_ficha({}, jogo(60)), aovivo._vale_ficha(CFG, {})), (25, 45))

    def test_leituras_em_10_minutos(self):
        """Olhadas a cada 15 s: a ESPN é consultada bem menos, e a ficha nunca passa de 60 s."""
        conta = {}
        for minuto in (60, 87):
            t, lidas = [1000.0], []
            with mock.patch.object(sincronia.time, "monotonic", lambda: t[0]), mock.patch.dict(sincronia._ESPN, {}, clear=True), mock.patch.dict(aovivo.CFG_SOMBRA, CFG, clear=True), \
                    mock.patch.object(aovivo.espn, "achar", lambda *a: ("por.1", 5)), mock.patch.object(analista, "_get", lambda u: lidas.append(t[0]) or "{}"):
                for _ in range(40):
                    aovivo._espn_stats(jogo(minuto), "Primeira Liga")
                    t[0] += 15
            conta[minuto] = len(lidas)
            self.assertLessEqual(max(b - a for a, b in zip(lidas, lidas[1:])), 60)
        self.assertEqual(conta, {60: 14, 87: 20})

    def test_cs2_desligado(self):
        with mock.patch.object(cs2.coletor, "_json", side_effect=AssertionError("consultou")), mock.patch.object(cs2, "_ULT", {"rodada": -1e9, "espera": 0}):
            self.assertFalse(cs2.rodar(CFG))


if __name__ == "__main__":
    unittest.main()
