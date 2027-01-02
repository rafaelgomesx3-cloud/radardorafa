"""Teste silencioso do favorito perdendo (vitória ou empate): só anota, com pouca consulta à Pinnacle, e nunca alerta."""
import apoio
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
import pinnradar
import ponte

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
MOM = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 5, "chutes_f": 1, "gol_c": 2, "gol_f": 0, "cantos_c": 2, "cantos_f": 0}


def item(odds=("2.50", "3.40", "3.60"), gols=(0, 1), **st):
    return {"fixture": {"id": 7}, "status": st, "teams": {"home": {"goals": gols[0]}, "away": {"goals": gols[1]}},
            "odds": [{"id": 59, "name": "Fulltime Result", "values": [{"value": s, "odd": o, "handicap": None, "suspended": False} for s, o in zip(("Home", "Draw", "Away"), odds)]}]}


def jogo(gols=(0, 1), linha=(2.35, 3.4, 3.3)):
    return {"home": "Liverpool", "away": "Coventry", "starts": "2027-01-02T15:00:00Z", "event_type": "live", "state": {"home": {"score": gols[0]}, "away": {"score": gols[1]}},
            "periods": {"num_0": {"status": "open", "money_line": dict(zip(("home", "draw", "away"), linha))}}}


class Favorito(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.jogos, self.pedidos, self.quase = Path(t.name), [jogo()], [], []
        aovivo._FAV_LIDO.clear()
        gol_odd._ULT.clear()
        pinnradar._VIVO[:] = [-1e9, None]
        self.addCleanup(lambda: pinnradar._VIVO.__setitem__(slice(None), [-1e9, None]))
        for m in (mock.patch.dict(os.environ, {"LINHAS_PASTA": t.name}), mock.patch.object(coletor, "_novas", lambda basquete=False: fontes),
                  mock.patch.dict(fontes._COPIA, {("odds ao vivo",): (time.monotonic(), [item()])}, clear=True), mock.patch.object(aovivo, "quase", lambda a, k, r, m: self.quase.append((k, r, m))),
                  mock.patch.object(pinnradar, "consultar", lambda esp, teto, vivo=False: self.pedidos.append(teto) or self.jogos)):
            m.start()
            self.addCleanup(m.stop)

    def rodar(self, minuto=50, placar=(0, 1), mom=MOM, odds=(1.25, 9.5), cfg=CFG):
        ev = {"event": {"id": 7, "homeName": "Liverpool", "awayName": "Coventry", "start": "2027-01-02T15:00:00Z"},
              "liveData": {"matchClock": {"minute": minuto, "periodId": "SECOND_HALF", "running": True}, "score": {"home": str(placar[0]), "away": str(placar[1])}}}
        fav = {"x": {"casa": "Liverpool", "fora": "Coventry", "odd_casa": odds[0], "odd_fora": odds[1], "over25": .72}}
        with mock.patch.object(aovivo, "_liga_de", lambda e: "Premier League"), mock.patch.object(aovivo, "momento", lambda *a, **k: mom):
            self.assertIsNone(aovivo._fav_perdendo(cfg, {"events": [ev]}, fav, []))      # não devolve alerta nenhum
        return [json.loads(l) for a in self.pasta.rglob("*.jsonl") for l in a.read_text(encoding="utf-8").splitlines()]

    def test_anota_com_valor(self):
        p = coletor._shin({"home": 2.35, "draw": 3.4, "away": 3.3})
        self.assertTrue(.03 <= p["home"] * 2.6 - 1 <= .15)
        fontes._COPIA["odds ao vivo",] = (time.monotonic(), [item(("2.60", "3.40", "3.00"))])
        r, = self.rodar()
        self.assertEqual((r["favorito"], r["odds"]["home"], r["motivo"], r["pressao"]), ("casa", 2.6, None, True))
        (k, x, m), = self.quase
        self.assertEqual((k, x["mercado"], x["selecao"], x["odd"], x["com_pressao"], x["resultado"], m), ("7|fav1x2|home|0-1", "h2h", "Liverpool", 2.6, True, "pendente", aovivo.FAV_1X2))

    def test_pouca_consulta(self):
        for m in (50, 51, 52):
            self.rodar(minuto=m)
        self.assertEqual(self.pedidos, [pinnradar.TETO_FAV])
        for _ in range(4):
            aovivo._FAV_LIDO[7, 0, 1][0] -= 500
            pinnradar._VIVO[0] = -1e9
            self.rodar(minuto=60)
        self.assertEqual(len(self.pedidos), 3)

    def test_quando_nao_consulta(self):
        for k in ({"minuto": 9}, {"minuto": 76}, {"placar": (1, 1)}, {"placar": (1, 0)}, {"placar": (0, 3)}, {"mom": None}, {"mom": dict(MOM, verm_c=1)}, {"odds": (2.5, 2.8)}, {"cfg": dict(CFG, fav_1x2_teste=False)}):
            self.assertEqual(self.rodar(**k), [], k)
        fontes._COPIA.clear()
        self.assertEqual(self.rodar(), [])                    # sem a odd da casa já lida, nada
        self.assertEqual(self.pedidos, [])

    def test_resposta_que_nao_serve(self):
        self.jogos = [jogo(gols=(0, 0))]
        self.assertEqual(self.rodar()[0]["motivo"], "placar diferente")
        self.jogos = None
        pinnradar._VIVO[:] = [-1e9, None]
        aovivo._FAV_LIDO.clear()
        self.assertEqual(self.rodar(minuto=51)[-1]["motivo"], "sem resposta")
        self.assertEqual((self.quase, pinnradar._VIVO[0]), ([], -1e9))      # no teto do teste o alerta de gols ainda pode perguntar

    def test_odd_da_casa(self):
        self.assertEqual(ponte.resultado_futebol(item(), (0, 1)), {"home": 2.5, "draw": 3.4, "away": 3.6})
        self.assertEqual(ponte.resultado_futebol(item(), (0, 0)), {})
        self.assertEqual(ponte.resultado_futebol(item(stopped=True)), {})
        x = item()
        x["odds"][0]["values"][1]["suspended"] = True
        self.assertEqual(ponte.resultado_futebol(x), {})


if __name__ == "__main__":
    unittest.main()
