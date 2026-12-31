"""Cantos pela MoviOdds: só anota, no máximo 500 consultas por dia, e o basquete fica sempre com as dele."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import cantos_movi as c
import coletor
import movi
import vivo

CFG = {"cantos_movi": True}


def evento(per="SECOND_HALF", minuto=85, corre=True, casa="Millwall", fora="Wolverhampton", i=1):
    return {"event": {"id": i, "homeName": casa, "awayName": fora}, "liveData": {"matchClock": {"periodId": per, "minute": minuto, "running": corre}, "score": {"home": "1", "away": "0"}}}


def jogo(casa="Millwall", fora="Wolves", liga="England Championship", cantos=(5, 3)):
    lado = lambda n: {"corners": n, "attacks": 40, "dangerous_attacks": 30, "shots": 8, "shots_on_target": 3, "possession": 50}
    return {"home": casa, "away": fora, "league": liga, "in_play": True, "stats": {"home": lado(cantos[0]), "away": lado(cantos[1]), "clock": {"minute": 70}, "updated_at": "2027-01-05T15:00:00Z",
            "timeline": [{"minute": 9, "team": "home", "type": "corner"}, {"minute": 20, "team": "away", "type": "goal"}]}}


class Cantos(unittest.TestCase):
    def setUp(self):
        self.t, self.pedidas, self.resp = 1000.0, 0, {"matches": [jogo()]}
        self.agora = datetime(2027, 1, 5, 15, tzinfo=timezone.utc)
        self.nosso = {1: [(85, {"cantos_c": 4, "cantos_f": 3})]}
        c._EST.update(t=-1e9, ate=0.0, fio=None)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.pasta = Path(d.name)
        for m in (mock.patch.object(movi, "ARQ", self.pasta / "c.json"), mock.patch.object(movi, "_agora", lambda: self.agora), mock.patch.object(vivo, "PASTA", self.pasta), mock.patch.object(c, "_abrir", self.abrir),
                  mock.patch.object(c.time, "monotonic", lambda: self.t), mock.patch.dict(os.environ, {"MOVIODDS_KEY": "segredo"}), mock.patch.dict(coletor._SAUDE, {}, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def abrir(self):
        self.pedidas += 1
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp

    def rodar(self, *evs, cfg=CFG, liga="Championship"):
        r = c.rodar(cfg, evs or [evento()], lambda ev: liga, self.nosso)
        if c._EST["fio"]:
            c._EST["fio"].join()
        return r

    def linhas(self):
        return [json.loads(x) for a in sorted(self.pasta.glob("cantos/*/*-movi.jsonl")) for x in a.read_text(encoding="utf-8").splitlines()]

    def test_anota_os_nossos_numeros_e_os_dela(self):
        self.assertTrue(self.rodar())
        r = self.linhas()[0]
        self.assertEqual((r["nosso"], r["movi"]["cantos"], r["movi"]["perigosos"], r["movi"]["minutos"], r["min"]), ([4, 3], [5, 3], [30, 30], [[9, "home"]], 85))
        self.assertEqual(c.resumo()[0]["ela à frente"], 1)

    def test_so_nas_janelas_e_nas_ligas_do_monitor(self):
        for e in (evento("FIRST_HALF", 29), evento("FIRST_HALF", 45), evento("SECOND_HALF", 74), evento("SECOND_HALF", 90), evento("FIRST_HALF", 40, corre=False), evento("HALF_TIME", 45), evento(minuto=None)):
            self.assertFalse(self.rodar(e))
        self.assertFalse(self.rodar(liga=None))
        self.assertFalse(self.rodar(cfg={}))
        self.assertEqual((self.pedidas, movi.cota()["fut"]), (0, 0))
        self.assertTrue(self.rodar(evento("FIRST_HALF", 30)))

    def test_antes_da_aposta_metade_do_ritmo(self):
        antes, perto = evento(minuto=76), evento(i=2, minuto=84)
        self.assertTrue(self.rodar(antes))
        self.t += 91
        self.assertFalse(self.rodar(antes))
        self.assertTrue(self.rodar(antes, perto))                              # um jogo perto da aposta manda no ritmo
        self.t += 179
        self.assertFalse(self.rodar(antes))
        self.t += 1
        self.assertTrue(self.rodar(antes))

    def test_uma_consulta_para_todos_os_jogos_e_90_s_entre_elas(self):
        self.assertTrue(self.rodar(evento(), evento(i=2, casa="Derby", fora="Blackburn")))
        self.assertEqual((self.pedidas, movi.cota()["fut"], [bool(r["movi"]) for r in self.linhas()]), (1, 1, [True, False]))
        self.t += 89
        self.assertFalse(self.rodar())
        self.t += 1
        self.assertTrue(self.rodar())

    def test_e_soccer_time_b_e_nome_repetido_nao_entram(self):
        self.assertIsNone(c.achar({"matches": [jogo(liga="Esoccer Battle - 8 mins play")]}, "Millwall", "Wolves"))
        self.assertIsNone(c.achar({"matches": [jogo(casa="Millwall U21", fora="Wolves U21")]}, "Millwall", "Wolves"))
        self.assertIsNone(c.achar({"matches": [jogo(), jogo()]}, "Millwall", "Wolves"))
        self.assertIsNone(c.achar({"matches": [jogo(fora="Preston")]}, "Millwall", "Wolves"))

    def test_teto_de_500_e_o_basquete_com_as_dele(self):
        n = 0
        with mock.patch.object(c, "_gravar", lambda *a: None):
            while self.rodar() and n < 2000:
                n += 1
                self.t += 90
        self.assertEqual((n, self.pedidas, movi.cota()["fut"]), (500, 500, 500))
        basq = 0
        while movi.sobra() and basq < 2000:
            movi._contar(True)
            basq += 1
        self.assertEqual(basq, 350)                                   # mais as 100 guardadas para confirmar = 450
        with mock.patch.object(movi, "_abrir", lambda sk: {"matches": []}), mock.patch.object(movi.fluxo, "leitura365", lambda *a: None), mock.patch.object(movi.movi_ws, "resposta", lambda sk: None):
            movi._EST["ate"] = 0.0
            conf = 0
            while movi._ler("basketball_nba") and conf < 2000:
                conf += 1
        self.assertEqual((conf, movi.cota()["gastas"] + movi.cota()["fut"]), (100, movi.LIMITE))

    def test_basquete_que_gastou_antes_nao_perde_nada(self):
        for _ in range(850):
            movi._contar(True)
        self.assertFalse(self.rodar())
        self.assertEqual(self.pedidas, 0)

    def test_dia_novo_zera_o_futebol(self):
        self.rodar()
        self.agora = datetime(2027, 1, 6, 12, 1, tzinfo=timezone.utc)  # 9h01 de Brasília
        self.assertEqual(movi.cota()["fut"], 0)

    def test_recusa_para_so_o_futebol(self):
        movi._EST["ate"] = 0.0
        self.resp = urllib.error.HTTPError("u", 429, "x", {}, None)
        self.assertTrue(self.rodar())
        self.t += 1700
        self.assertFalse(self.rodar())
        self.assertEqual((movi._EST["ate"], self.linhas()), (0.0, []))
        self.t += 200
        self.assertTrue(self.rodar())

    def test_erro_nao_derruba_o_monitor(self):
        self.assertFalse(c.rodar(CFG, [{"event": {"id": 1}, "liveData": {"matchClock": {"periodId": "SECOND_HALF", "minute": 85}}}], lambda ev: "x", {}))


if __name__ == "__main__":
    unittest.main()
