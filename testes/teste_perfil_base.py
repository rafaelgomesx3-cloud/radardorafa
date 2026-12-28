"""Médias dos times pela base própria: mesmos números, nenhuma consulta à ESPN; base velha ou com falha = ESPN, como antes."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import base_stats
import futebol_perfil
import nba_perfil

AGORA = datetime.now(timezone.utc)
VIRADA = AGORA.replace(hour=7, minute=0, second=0, microsecond=0)
VIRADA -= timedelta(days=AGORA < VIRADA)


class Perfil(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p, self.pedidas = Path(t.name), []
        for alvo, nome, v in ((base_stats, "PASTA", self.p), (base_stats, "_MEM", {}), (futebol_perfil, "_mem", {}), (futebol_perfil, "ARQ", self.p / "f.json"),
                              (nba_perfil, "_mems", {}), (nba_perfil, "ARQS", {"nba": self.p / "n.json"}), (analista, "_get", self.get)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, STATS_PASTA=str(self.p))
        p.start()
        self.addCleanup(p.stop)
        d = f"{AGORA - timedelta(days=3):%Y-%m-%dT15:00Z}"
        self.dia = d[:10]
        fut = [{"inicio": x, "publico": 9, "c": {"time": "A", "gols": 2, "min_gols": [5, 80]}, "f": {"time": "B", "gols": 0, "min_gols": []}} for x in (d, f"{AGORA - timedelta(days=240):%Y-%m-%dT15:00Z}")]
        nba = [{"inicio": d, "fase": fase, "c": {"time": "X", "q": q}, "f": {"time": "Y", "q": [20] * len(q)}} for fase, q in ((2, [30, 25, 25, 20, 9]), (5, [1] * 4))]
        for arq, js in (("futebol/jogos/eng.1_2026.json", fut), (f"nba/jogos_{base_stats.temporada(AGORA)}.json", nba)):
            (self.p / arq).parent.mkdir(parents=True, exist_ok=True)
            (self.p / arq).write_text(json.dumps(js), encoding="utf-8")
        self.indice(VIRADA)

    def indice(self, quando, falhas=()):
        (self.p / "indice.json").write_text(json.dumps({"atualizado": quando.isoformat(), "falhas": list(falhas)}), encoding="utf-8")

    def get(self, url, *a, **k):
        self.pedidas.append(url)
        return b'{"events": []}'

    def test_formato_igual_e_zero_espn(self):
        self.assertEqual(futebol_perfil._jogos("soccer/eng.1"), [(self.dia, "A", "B", 2, 0, 9, [5, 80], [])])  # o de 240 dias atrás fica fora
        self.assertEqual(nba_perfil._jogos("nba"), [(self.dia, "X", "Y", [30.0, 25.0, 25.0, 20.0], [20.0] * 4)])  # sem prorrogação e só temporada regular
        self.assertEqual(self.pedidas, [])

    def test_base_que_nao_serve_volta_para_a_espn(self):
        for quando, falhas in ((VIRADA - timedelta(minutes=1), ()), (AGORA + timedelta(hours=1), ()), (VIRADA, ("eng.1 202612: HTTPError 403", "NBA 202612: HTTPError")), (VIRADA, ("ERRO futebol: x",))):
            self.indice(quando, falhas)
            for f, l in ((futebol_perfil, "soccer/eng.1"), (nba_perfil, "nba")):
                n = len(self.pedidas)
                f._jogos(l)
                self.assertGreater(len(self.pedidas), n, (quando, falhas, l))
            futebol_perfil._mem.clear()
            nba_perfil._mems.clear()

    def test_falha_de_outra_liga_nao_atrapalha_e_liga_sem_base_usa_espn(self):
        self.indice(VIRADA, ["eng.2 202612: OSError"])
        self.assertTrue(futebol_perfil._jogos("soccer/eng.1"))
        self.assertEqual(self.pedidas, [])
        futebol_perfil._jogos("soccer/eng.2")
        self.assertTrue(self.pedidas)

    def test_sem_a_pasta_nada_muda(self):
        os.environ.pop("STATS_PASTA")
        futebol_perfil._jogos("soccer/eng.1")
        self.assertTrue(self.pedidas)


if __name__ == "__main__":
    unittest.main()
