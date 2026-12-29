"""Conferência rápida do green/red ao vivo (aovivo.liquidar_av com rapido=True)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import aovivo


class Rapido(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.arq, self.t, self.res, self.lidas, self.salvas = Path(d.name) / "av.json", 5000.0, ("2 x 1", "ganhou"), [], []
        for alvo, nome, v in ((aovivo, "PLAN_AV", self.arq), (aovivo, "_NUMEROS", {}), (aovivo.time, "monotonic", lambda: self.t),
                              (analista, "resultado_espn", self.conferir), (aovivo, "salvar_av", self.salvar)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def conferir(self, p):
        self.lidas.append(p["selecao"])
        if isinstance(self.res, Exception):
            raise self.res
        return self.res

    def salvar(self, plan):
        self.salvas.append(1)
        self.arq.write_text(json.dumps(plan), encoding="utf-8")

    def aposta(self, minutos, sk="soccer_epl", merc="totals", **k):
        ini = datetime.now(timezone.utc) - timedelta(minutes=minutos)
        self.arq.write_text(json.dumps([{"evento_id": "k1", "sport_key": sk, "mercado": merc, "selecao": "Over 2.5", "inicio": ini.isoformat().replace("+00:00", "Z"),
                                         "detectada": "x", "odd": 1.9, "stake": 50.0, "resultado": "pendente", "placar": "", **k}]), encoding="utf-8")

    def test_comeca_a_olhar_perto_do_fim_de_cada_esporte(self):
        for sk, cedo, hora in (("soccer_epl", 100, 110), ("basketball_nba", 110, 118), ("basketball_euroleague", 90, 98)):
            self.aposta(cedo, sk)
            self.assertEqual(aovivo.liquidar_av(rapido=True), 0, sk)
            self.aposta(hora, sk)
            self.assertEqual(aovivo.liquidar_av(), 0, sk)               # a conferência de 15 min segue nas 2 h
            self.assertEqual(aovivo.liquidar_av(rapido=True), 1, sk)
        self.assertEqual(len(self.lidas), 3)
        self.assertEqual(json.loads(self.arq.read_text())[0]["lucro"], 45.0)

    def test_jogo_que_nao_acabou_ou_fonte_fora_continua_pendente(self):
        self.aposta(118)
        for r in (None, OSError("fora")):
            self.res = r
            self.assertEqual(aovivo.liquidar_av(rapido=True), 0)
        self.assertEqual((json.loads(self.arq.read_text())[0]["resultado"], self.salvas), ("pendente", []))

    def test_sem_pendente_nao_consulta(self):
        self.aposta(118, resultado="ganhou")
        aovivo.liquidar_av(rapido=True)
        self.assertEqual(self.lidas, [])

    def test_escanteios_esperam_duas_leituras_iguais(self):
        self.aposta(115, merc="escanteios")
        self.assertEqual(aovivo.liquidar_av(rapido=True), 0)
        self.t += 60
        self.assertEqual(aovivo.liquidar_av(rapido=True), 0)
        self.res, self.t = ("2 x 1", "perdeu"), self.t + 70             # a fonte corrigiu: conta de novo
        self.assertEqual(aovivo.liquidar_av(rapido=True), 0)
        self.t += 125
        self.assertEqual(aovivo.liquidar_av(rapido=True), 1)
        self.assertEqual(json.loads(self.arq.read_text())[0]["resultado"], "perdeu")

    def test_escanteios_de_jogo_antigo_valem_na_hora(self):
        self.aposta(300, merc="escanteios")
        self.assertEqual(aovivo.liquidar_av(), 1)


if __name__ == "__main__":
    unittest.main()
