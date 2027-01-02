"""gol_odd.py: grava a odd de mais um gol dos 70 aos 80' e o que segurou o alerta, sem mexer nas regras."""
import apoio
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import aovivo
import coletor
import fontes
import gol_odd
import ponte

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
FORTE = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 5, "chutes_f": 1, "gol_c": 1, "gol_f": 1, "cantos_c": 0, "cantos_f": 0}
FRIO = dict(FORTE, chutes_c=1, chutes_f=0, gol_c=0, gol_f=0)


def item(over="2.20", gols=(1, 1)):
    v = [{"value": s, "handicap": "2.5", "odd": o, "suspended": False} for s, o in (("Over", over), ("Under", "1.65"))]
    return {"fixture": {"id": 7}, "status": {}, "teams": {"home": {"goals": gols[0]}, "away": {"goals": gols[1]}}, "odds": [{"id": 1, "name": next(k for k, r in ponte.VIVO.items() if r == "Total Goals"), "values": v}]}


class GolOdd(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.resp, self.pedidos = Path(t.name), [item()], []
        gol_odd._ULT.clear()
        for m in (mock.patch.dict(os.environ, {"LINHAS_PASTA": t.name}), mock.patch.object(coletor, "_novas", lambda basquete=False: fontes), mock.patch.dict(fontes._COPIA, {}, clear=True),
                  mock.patch.dict(aovivo._K_VOLTA, {}, clear=True), mock.patch.dict(ponte.CANTOS, {7: "de antes"}, clear=True),
                  mock.patch.object(fontes.api_futebol, "pegar", lambda *a, **k: self.pedidos.append(a) or self.resp)):
            m.start()
            self.addCleanup(m.stop)

    def rodar(self, minuto=75, placar=(1, 1), mom=FORTE, av=None, liga="Premier League", odds=(2.4, 3.0), rodando=True):
        ev = {"event": {"id": 7, "homeName": "Arsenal", "awayName": "Chelsea", "start": "2027-01-05T14:00:00Z"},
              "liveData": {"matchClock": {"minute": minuto, "periodId": "SECOND_HALF", "running": rodando}, "score": {"home": str(placar[0]), "away": str(placar[1])}}}
        fav = {"x": {"casa": "Arsenal", "fora": "Chelsea", "odd_casa": odds[0], "odd_fora": odds[1], "over25": .55}}
        with mock.patch.object(aovivo, "_liga_de", lambda e: liga), mock.patch.object(aovivo, "momento", lambda *a, **k: mom):
            aovivo._anotar_gols(CFG, {"events": [ev]}, fav, [] if av is None else av)
        return [json.loads(l) for a in self.pasta.rglob("*.jsonl") for l in a.read_text(encoding="utf-8").splitlines()]

    def test_grava_a_odd_e_o_motivo(self):
        r = self.rodar(mom=FRIO)[0]
        self.assertEqual((r["min"], r["placar"], r["linha"], r["odd"], r["under"], r["minima"], r["motivo"]), (75, [1, 1], 2.5, 2.2, 1.65, 2.32, "pressão"))
        self.assertEqual(r["linhas"], {"2.5": [2.2, 1.65]})
        self.assertIn("gols_70_80", str(next(self.pasta.rglob("*.jsonl"))))
        self.resp = [item("1.70")]
        fontes._COPIA.clear()
        self.assertEqual(self.rodar()[-1]["motivo"], "odd baixa")
        self.resp = []
        fontes._COPIA.clear()
        r = self.rodar(minuto=76)[-1]
        self.assertEqual((r["odd"], r["motivo"]), (None, "sem odd na fonte"))
        self.assertEqual(self.rodar(minuto=77, av=["7|janela|totals"])[-1]["motivo"], "já alertou")

    def test_nao_mexe_nas_regras(self):
        av, antes = [], copy.deepcopy(FORTE)
        self.rodar(av=av)
        self.assertEqual((av, dict(aovivo._K_VOLTA), dict(ponte.CANTOS), FORTE), ([], {}, {7: "de antes"}, antes))
        self.resp = [item(gols=(2, 1))]       # placar diferente: odds_futebol apagaria os escanteios
        fontes._COPIA.clear()
        fontes._COPIA["ao vivo",] = (time.monotonic(), [{"fixture": {"id": 7}, "goals": {"home": 1, "away": 1}}])
        self.assertIsNone(self.rodar(minuto=76)[-1]["odd"])
        self.assertEqual(ponte.CANTOS, {7: "de antes"})

    def test_poucas_consultas_e_sem_repetir(self):
        self.assertEqual(len([self.rodar() for _ in range(3)][-1]), 1)
        self.assertEqual(len(self.pedidos), 1)
        t, d = fontes._COPIA["odds ao vivo",]
        fontes._COPIA["odds ao vivo",] = (t - 50, d)     # leitura de 50 s atrás ainda serve
        self.rodar(minuto=76)
        self.assertEqual(len(self.pedidos), 1)
        aovivo._K_VOLTA[7] = {"gols": {2.5: {"Over": 2.4, "Under": 1.5}}}
        fontes._COPIA.clear()
        self.assertEqual(self.rodar(minuto=77)[-1]["odd"], 2.4)     # odd já lida pela regra nesta volta
        self.assertEqual(len(self.pedidos), 1)

    def test_fora_da_faixa_nada(self):
        for k in ({"minuto": 69}, {"minuto": 81}, {"liga": None}, {"rodando": False}):
            self.assertEqual(self.rodar(**k), [])
        os.environ.pop("LINHAS_PASTA")
        self.assertEqual(self.rodar(), [])
        self.assertEqual(self.pedidos, [])

    def test_over_a_frente_dos_46_aos_65(self):
        """Mais 2 gols: grava a odd já lida, com e sem o campeonato, e o motivo; nenhuma consulta nova."""
        r = self.rodar(minuto=55)[0]
        self.assertEqual((r["linha"], r["odd"], r["motivo"], r["gols_liga"]), (3.5, None, "sem odd na fonte", 1.043))
        self.assertIn("gols_46_65", str(next(self.pasta.rglob("*.jsonl"))))
        for over, motivo in ((2.0, "valor abaixo do mínimo"), (4.0, "odd fora da faixa")):
            aovivo._K_VOLTA[7] = {"gols": {3.5: {"Over": over, "Under": 1.8}}}
            r = self.rodar(minuto=56)[-1]
            self.assertEqual((r["odd"], r["under"], r["motivo"]), (over, 1.8, motivo))
            self.assertGreater(r["valor"], r["valor_sem_liga"])
        for k, motivo in (({"mom": FRIO}, "pressão"), ({"placar": (0, 0)}, "0 x 0"), ({"placar": (3, 0)}, "diferença de 3 ou mais gols"), ({"av": ["7|gols|Over|1-1"]}, "já alertou neste placar")):
            aovivo._GOLS_VISTOS.clear()
            self.assertEqual(self.rodar(minuto=57, **k)[-1]["motivo"], motivo)
        self.assertEqual(self.pedidos, [])

    def test_erro_nao_derruba(self):
        self.resp = [{"quebrado": 1}]
        self.assertEqual(self.rodar(), [])
        fontes._COPIA.clear()
        self.resp = None                       # fonte recusou: anota sem odd
        self.assertEqual(self.rodar()[0]["motivo"], "sem odd na fonte")


if __name__ == "__main__":
    unittest.main()
