"""Pré-jogo vai até as 2h da madrugada seguinte: o corte, a virada do dia e a busca inteira."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bot
import coletor
import nomes

CFG = json.load(open("config.json", encoding="utf-8"))
coletor.AGENDA_LIGAS = Path(tempfile.mkdtemp()) / "a.json"
br = lambda *a: datetime(*a, tzinfo=bot.TZ_BR)


class Madrugada(unittest.TestCase):
    def test_corte(self):
        for agora in (br(2027, 1, 5, 6), br(2027, 1, 5, 23, 59), br(2027, 1, 5, 0, 5)):
            self.assertEqual(bot.fim_do_dia(CFG, agora), br(2027, 1, 6, 1, 59, 59))
        self.assertEqual(bot.fim_do_dia(CFG, br(2026, 12, 31, 20)), br(2027, 1, 1, 1, 59, 59))  # virada do ano
        self.assertEqual(bot.fim_do_dia({}, br(2027, 1, 5, 12)), br(2027, 1, 5, 23, 59, 59))  # sem a opção: como era antes

    def test_teto_segue_a_data_do_jogo(self):
        self.assertEqual(bot.dia_br({"inicio": "2027-01-06T03:30:00Z"}), "2027-01-06")

    def test_busca(self):
        fim = bot.fim_do_dia(CFG)
        z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
        jogos = {"Vespera": fim - timedelta(hours=3), "Madrugada": fim - timedelta(minutes=89), "Depois": fim + timedelta(minutes=1)}
        eventos = [{"id": i, "homeName": f"{n} Casa", "awayName": f"{n} Fora", "start": z(d), "name": n} for i, (n, d) in enumerate(jogos.items(), 1)]
        campos = ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")
        pin = {i: {**{c: {} for c in campos}, "casa": e["homeName"], "fora": e["awayName"], "inicio": e["start"], "totals": {2.5: {"over": 1.95, "under": 1.95}}}
               for i, e in enumerate(eventos, 1)}
        extras = ("chutes_gol", "finalizacoes", "chutes_gol_time", "finalizacoes_time", "escanteios_time")
        for m, k, v in ((coletor, "pinnacle", lambda liga: pin), (coletor, "kambi_eventos", lambda c: eventos), (nomes, "aprender", lambda *a: None),
                        (coletor, "kambi_ofertas", lambda e: {**{c: {} for c in (*campos, *extras)}, "totals": {2.5: {"Over": 2.1, "Under": 1.75}}}),
                        (coletor, "historico", lambda fd: None), (coletor, "modelo_chutes", lambda *a: None)):
            self.addCleanup(setattr, m, k, getattr(m, k))
            setattr(m, k, v)
        acha = lambda cfg: [a["casa_time"] for a in coletor.buscar_gratis(cfg, so_ligas={"Premier League"})[0]]
        self.assertGreater(fim, datetime.now(timezone.utc))
        self.assertEqual(sorted(acha(CFG)), ["Madrugada Casa", "Vespera Casa"])
        self.assertEqual(acha({**CFG, "dia_vai_ate_hora": 0}), ["Vespera Casa"])


if __name__ == "__main__":
    unittest.main()
