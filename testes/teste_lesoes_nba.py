"""Relatório oficial de lesões da NBA: leitura, quem conta como desfalque e a balldontlie completando."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

import analista
import balldontlie
import lesoes_nba as n

TXT = """Injury Report: 01/05/27 05:00 PM
Page 1 of 2
Game Date Game Time Matchup Team Player Name Current Status Reason
01/05/2027 07:30 (ET) NOP@TOR New Orleans Pelicans Dia, Malik Out G League - Two- Way
Toronto Raptors Barnes, Scottie Out Injury/Illness - Right Knee Strain
Bittle, Nate Probable
Injury/Illness - Right Shin / Tibia
Inflammation
Jackson- Davis, Trayce Out Injury/Illness - Left Ankle Sprain Injury Report: 01/05/27 05:00 PM
Page 2 of 2
Livre, Zé Available Injury/Illness - Rest
09:00 (ET) GSW@POR Golden State Warriors Butler III, Jimmy Out
Injury/Illness - Right ACL Repair /
Surgery
Portland Trail Blazers NOT YET SUBMITTED
01/06/2027 07:00 (ET) TOR@LAC Toronto Raptors NOT YET SUBMITTED
LA Clippers Beal, Bradley Out Personal Reasons
"""
INI = "2027-01-06T00:30:00Z"        # 19h30 de 05/01 em Nova York


class Lesoes(unittest.TestCase):
    def setUp(self):
        n._COPIA.clear()
        self.addCleanup(n._COPIA.clear)

    def test_leitura(self):
        r = n.ler(TXT)
        self.assertEqual(r["01/05/2027", "Pelicans"], [("Malik Dia", "Out", "G League - Two-Way")])
        self.assertEqual(r["01/05/2027", "Raptors"][1:3], [("Nate Bittle", "Probable", "Injury/Illness - Right Shin / Tibia Inflammation"), ("Trayce Jackson-Davis", "Out", "Injury/Illness - Left Ankle Sprain")])
        self.assertEqual(r["01/05/2027", "Warriors"], [("Jimmy Butler", "Out", "Injury/Illness - Right ACL Repair / Surgery")])
        self.assertIsNone(r["01/05/2027", "Trail Blazers"])
        self.assertIsNone(r["01/06/2027", "Raptors"])                     # o mesmo time em outro dia
        self.assertEqual(r["01/06/2027", "Clippers"], [("Bradley Beal", "Out", "Personal Reasons")])

    def test_desfalques_sem_g_league_e_sem_liberado(self):
        with mock.patch.object(n, "relatorio", lambda: n.ler(TXT)), mock.patch.object(balldontlie, "desfalques", side_effect=AssertionError):
            ls, fonte = n.desfalques(("Toronto Raptors", "New Orleans Pelicans"), INI)
        self.assertEqual((ls[0], len(ls), fonte), ("Toronto Raptors: Scottie Barnes - Out (Right Knee Strain)", 3, "relatório oficial da NBA"))
        ia = [{"time": "Toronto Raptors", "jogador": x} for x in ("Scottie Barnes", "Nate Bittle", "Outro")]
        self.assertEqual(analista.conferir_desfalques(ia, ls, True), {"Toronto Raptors": ["Scottie Barnes"]})

    def test_balldontlie_completa_e_assume(self):
        bdl = lambda ts: [f"{t}: Fulano - Out" for t in ts]
        with mock.patch.object(n, "relatorio", lambda: n.ler(TXT)), mock.patch.object(balldontlie, "desfalques", bdl):
            self.assertEqual(n.desfalques(("Golden State Warriors", "Portland Trail Blazers"), INI)[0], ["Golden State Warriors: Jimmy Butler - Out (Right ACL Repair / Surgery)", "Portland Trail Blazers: Fulano - Out"])
        with mock.patch.object(n, "relatorio", lambda: None), mock.patch.object(balldontlie, "desfalques", bdl):
            self.assertEqual(n.desfalques(("Toronto Raptors",), INI), (["Toronto Raptors: Fulano - Out"], "balldontlie"))
        with mock.patch.object(n, "relatorio", lambda: None), mock.patch.object(balldontlie, "desfalques", lambda t: None):
            self.assertEqual(n.desfalques(("Toronto Raptors", "New Orleans Pelicans"), INI), (None, ""))

    def test_procura_no_maximo_tres_horarios(self):
        t, us = datetime(2027, 1, 5, 22, 7, tzinfo=timezone.utc), []

        def falta(u):
            us.append(u)
            raise urllib.error.HTTPError(u, 403, "x", {}, None)
        with mock.patch.object(n, "_baixar", falta):
            self.assertIsNone(n.relatorio(t))
            self.assertIsNone(n.relatorio(t))                                # guardado: não insiste
        self.assertEqual([u.rsplit("_", 3)[-3:] for u in us], [["2027-01-05", "05", "00PM.pdf"], ["2027-01-05", "04", "45PM.pdf"], ["2027-01-05", "04", "30PM.pdf"]])

    def test_jr_e_iii_nao_atrapalham(self):
        ls = ["Golden State Warriors: Jimmy Butler - Out (x)"]
        d = analista.conferir_desfalques([{"time": "Golden State Warriors", "jogador": "Jimmy Butler III"}], ls, True)
        self.assertEqual(analista.desfalques_principais([], d, ["Golden State Warriors: Jimmy Butler III (20.1 pontos)"]), d)
        info = {"lesoes": ls + ["Golden State Warriors: Al Horford - Questionable (x)"], "basq_principais": ["Golden State Warriors: Stephen Curry (27.0 pontos; 6.1 assistências), Al Horford (8.0 rebotes)"]}
        analista.aplicar_lista_nba(info, {"casa_time": "Golden State Warriors", "fora_time": "Miami Heat"}, {"Warriors": {"titulares": [], "confirmado": False, "ativos": ["Al Horford"], "fora": ["Jimmy Butler III", "Stephen Curry", "Reserva Qualquer"]}})
        self.assertEqual([l.split(" - ")[1][:12] for l in info["lesoes"]], ["Out (confirm", "Liberado par", "Out (confirm"])


if __name__ == "__main__":
    unittest.main()
