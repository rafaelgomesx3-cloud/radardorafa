"""Registro do caminho das odds (fluxo.py): anota placar, preço e decisão, sem mudar alerta, sem consulta a mais e sem derrubar o monitor."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import fluxo
import propline as p
import teste_propline as base  # o módulo, para não repetir os testes dele aqui


class Fluxo(base.ComChave):
    def setUp(self):
        super().setUp()
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        for d in (fluxo._VISTO, p._PLACAR, p._ANOTADA):
            d.clear()
            self.addCleanup(d.clear)
        m = mock.patch.dict(os.environ, {"LINHAS_PASTA": t.name})
        m.start()
        self.addCleanup(m.stop)

    def lidas(self, tipo):
        return [r for a in (self.pasta / "fluxo").rglob("*.jsonl") for r in map(json.loads, a.read_text(encoding="utf-8").splitlines()) if r["tipo"] == tipo]

    def test_anota_o_caminho_inteiro(self):
        self.assertEqual(len(self.volta(42)), 1)
        j, = self.lidas("jogo")
        s, = self.lidas("placar")
        o, = self.lidas("odd")
        c = self.lidas("conta")[0]
        self.assertEqual((j["id"], s["id"], s["placar"], s["min"]), ("1", "1", [100, 98], 42.0))
        self.assertEqual((o["casa"], o["merc"], o["linha"]), ("unibet", "totals", 224.5))
        atraso = (datetime.fromisoformat(o["t"].replace("Z", "+00:00")) - datetime.fromisoformat(o["h"].replace("Z", "+00:00"))).total_seconds()
        self.assertAlmostEqual(atraso, 10, delta=2)
        self.assertEqual((c["selecao"], c["fez"], c["casa"]), ("Over 224.5", "seguiu", "Unibet"))
        self.assertEqual(len(self.pl), 1)                                      # nenhuma consulta a mais

    def test_motivo_do_corte(self):
        for total, seg, fez in ((188, 40, "sem valor na hora"), (188, 80, "sem valor na hora"), (196, 40, "seguiu")):
            fluxo._VISTO.clear(), self.av.clear(), base.base.n._LIDAS.clear(), p._COPIA.clear()
            self.atraso(total, seg)
            self.assertEqual(self.lidas("conta")[-1]["fez"], fez, (total, seg))
        fluxo._VISTO.clear(), self.av.clear(), base.base.n._LIDAS.clear(), p._COPIA.clear(), p._PLACAR.clear()
        self.idade = 80
        with mock.patch.object(p, "placar_em", lambda *a: None):
            self.volta(42)
        self.assertEqual((self.lidas("conta")[-1]["fez"], self.lidas("conta")[-1]["ev_antes"]), ("atrasada sem placar", None))

    def test_preco_repetido_nao_entra_de_novo(self):
        agora = datetime.now(timezone.utc)
        g = {"e": {"casa": "A", "fora": "B", "totals": {224.5: {"over": 1.9, "under": 1.9}}, "spreads": {}, "horas": {("totals", 224.5): agora}}}
        fluxo.odds("basketball_nba", lambda: {"unibet": g}, agora)
        fluxo.odds("basketball_nba", lambda: {"unibet": g}, agora + timedelta(seconds=20))
        self.assertEqual(len(self.lidas("odd")), 1)
        g["e"]["horas"]["totals", 224.5] = agora + timedelta(seconds=30)
        fluxo.odds("basketball_nba", lambda: {"unibet": g}, agora + timedelta(seconds=40))
        self.assertEqual(len(self.lidas("odd")), 2)

    def test_erro_desligado_ou_sem_pasta_nao_muda_nada(self):
        fluxo.odds("basketball_nba", mock.Mock(side_effect=KeyError), datetime.now(timezone.utc))      # a conversão falhou: só avisa
        with mock.patch.object(fluxo, "_gravar", side_effect=OSError):
            self.assertEqual(len(self.volta(42)), 1)
        for m in (mock.patch.object(fluxo, "LIGADO", [False]), mock.patch.dict(os.environ, {"LINHAS_PASTA": ""})):
            self.av.clear(), base.base.n._LIDAS.clear(), p._COPIA.clear()
            with m:
                fluxo.placar(1, datetime.now(timezone.utc), 1, 2, 3)
        self.assertEqual(self.lidas("placar"), [])


# os testes herdados já rodam em teste_propline.py
for _n in [n for n in dir(base.ComChave) if n.startswith("test_")]:
    if _n not in Fluxo.__dict__:
        setattr(Fluxo, _n, None)


if __name__ == "__main__":
    unittest.main()
