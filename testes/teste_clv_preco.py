"""CLV do futebol: preço de horas antes do jogo não é fechamento (01/01/2027)."""
import apoio  # noqa: F401
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import bot
import coletor
import fontes

INI = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(minutes=3)
Z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
SK, PID = next((l[3], l[1]) for l in coletor.LIGAS)
P = {"evento_id": "k7", "sport_key": SK, "esporte": "Futebol", "mercado": "totals", "selecao": "Over 2.5", "casa_time": "Arsenal", "fora_time": "Chelsea",
     "inicio": Z(INI), "resultado": "pendente", "odd": 2.2}


class Clv(unittest.TestCase):
    def medir(self, velha, p=P, **jogo):
        """A captura de verdade (coletor.fechamento) seguida da planilha, com o preço lido pela fonte `velha` minutos antes do jogo."""
        pj = {"casa": "Arsenal", "fora": "Chelsea", "inicio": Z(INI), "totals": {2.5: {"over": 1.95, "under": 1.95}}, "spreads": {}, "parciais": {}, **jogo}
        if velha is not None:
            pj["em"] = (INI - timedelta(minutes=velha)).isoformat()
        with mock.patch.object(coletor, "pinnacle", lambda i: {7: pj}):
            f = coletor.fechamento([p])
        return f, self.planilha(f, p)

    def planilha(self, f, p=P):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(bot, "FECHAMENTO", Path(t) / "fechamento.json"):
            bot.FECHAMENTO.write_text(json.dumps(f), encoding="utf-8")
            return bot.aplicar_fechamento([dict(p)])[0]

    def test_preco_novo_conta_e_velho_nao(self):
        f, p = self.medir(5)
        self.assertEqual((f["k7|totals|Over 2.5"]["preco_min"], p["odd_fech"], p["clv"], "fech_velho" in p), (5, 2.0, .1, False))
        self.assertEqual(self.medir(60)[1]["clv"], .1)
        f, p = self.medir(187)
        self.assertEqual((f["k7|totals|Over 2.5"]["odd_justa"], f["k7|totals|Over 2.5"]["preco_min"]), (2.0, 187))     # o preço fica guardado para estudo
        self.assertTrue(p["fech_velho"])
        self.assertFalse({"clv", "odd_fech"} & set(p))

    def test_a_planilha_antiga_e_limpa(self):
        f = {"k7|totals|Over 2.5": {"odd_justa": 2.0, "capturada": "2026-12-30T19:29:00+00:00", "min_antes": 1}}
        com = {**P, "odd_fech": 2.0, "clv": .1, "fech_min_antes": 1, "clv_estimado": False}
        self.assertFalse({"clv", "odd_fech", "fech_min_antes", "clv_estimado"} & set(self.planilha(f, com)))
        f["k7|totals|Over 2.5"]["capturada"] = "2026-12-28T20:44:00+00:00"                                              # Pinnacle direta
        self.assertEqual(self.planilha(f, com)["clv"], .1)
        f["k7|totals|Over 2.5"]["capturada"] = "2026-12-30T19:29:00+00:00"
        self.assertEqual(self.planilha(f, {**com, "esporte": "Basquete"})["clv"], .1)

    def test_hora_estranha_nao_vale(self):
        self.assertTrue(self.medir(None, em=None)[1]["fech_velho"])
        self.assertTrue(self.medir(None, em="ontem")[1]["fech_velho"])

    def test_a_fonte_leva_a_hora_do_preco(self):
        x = {"fixture": {"id": 7}, "update": "2027-01-01T08:09:14+00:00", "bookmakers": [{"name": "Pinnacle", "bets": [{"id": 5, "values": [{"value": "Over 2.5", "odd": "1.95"}, {"value": "Under 2.5", "odd": "1.95"}]}]}]}
        ag = [{"fixture": {"id": 7, "date": INI.isoformat(), "status": {"short": "NS"}}, "league": {"id": next(k for k, v in fontes.ponte.LIGAS.items() if v == SK), "season": 2026},
               "teams": {"home": {"name": "Arsenal"}, "away": {"name": "Chelsea"}}}]
        with mock.patch.object(fontes, "agenda", lambda d: ag), mock.patch.object(fontes, "_dias", lambda *a: [1]), mock.patch.dict(fontes._COPIA, {}, clear=True), \
                mock.patch.object(fontes.api_futebol, "pegar", lambda *a, **k: [x]), mock.patch.dict(fontes.PRECO_EM, {}, clear=True):
            j = fontes.pinnacle(PID)[7]
        self.assertEqual((j["em"], j["totals"]), ("2027-01-01T08:09:14+00:00", {2.5: {"over": 1.95, "under": 1.95}}))


if __name__ == "__main__":
    unittest.main()
