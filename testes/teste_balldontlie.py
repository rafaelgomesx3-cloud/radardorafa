"""Resultados da NBA pela balldontlie, com a ESPN de reserva (balldontlie.py)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

import analista
import balldontlie as b
import coletor

INI = "2026-12-26T20:40:00Z"


def jogo(**k):
    j = {"date": "2026-12-26", "datetime": "2026-12-26T20:30:00.000Z", "status": "Final", "status_state": "final", "period": 4,
         "home_team": {"full_name": "Atlanta Hawks"}, "visitor_team": {"full_name": "Charlotte Hornets"},
         "home_team_score": 107, "home_q1": 33, "home_q2": 33, "home_q3": 20, "home_q4": 21, "home_ot1": None,
         "visitor_team_score": 111, "visitor_q1": 30, "visitor_q2": 32, "visitor_q3": 25, "visitor_q4": 24, "visitor_ot1": None}
    return {**j, **k}


def aposta(mercado, selecao, **k):
    return {"sport_key": "basketball_nba", "inicio": INI, "casa_time": "Atlanta Hawks", "fora_time": "Charlotte Hornets", "mercado": mercado,
            "selecao": selecao, **k}


class Bdl(unittest.TestCase):
    def setUp(self):
        self.t, self.pedidas, self.erro, self.jogos, self.espn = 1000.0, [], None, [jogo()], []
        est = {"seguidas": 0, "ate": 0.0, "motivo": "", "avisado": False}
        for alvo, nome, v in ((b, "_COPIA", {}), (b, "_PEDIDAS", []), (b, "_EST", est), (b, "_abrir", self.abrir), (b, "_dormir", lambda s: None), (coletor, "_SAUDE", {}),
                              (b.time, "monotonic", lambda: self.t), (analista, "espn_evento", self.ir_na_espn)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(b.os.environ, {"BALLDONTLIE_KEY": "teste"})
        p.start()
        self.addCleanup(p.stop)

    def abrir(self, url):
        self.pedidas.append(url)
        if self.erro:
            raise urllib.error.HTTPError(url, self.erro, "", {}, None) if isinstance(self.erro, int) else self.erro
        return {"data": self.jogos}

    def ir_na_espn(self, a):
        self.espn.append(a["casa_time"])
        return "basketball/nba", None

    def test_todos_os_mercados_com_uma_consulta(self):
        for m, s, r in (("spreads", "Charlotte Hornets +6.5", "ganhou"), ("spreads", "Atlanta Hawks -1.5", "perdeu"), ("h2h", "Charlotte Hornets", "ganhou"),
                        ("totals", "Over 217.5", "ganhou"), ("totals", "Under 218", "anulada"), ("pontos_time", "Atlanta Hawks Under 107.5", "ganhou"),
                        ("pontos_1t", "Over 128.5", "perdeu"), ("pontos_1t_time", "Charlotte Hornets Over 61.5", "ganhou"),
                        ("pontos_q1", "Over 62.5", "ganhou"), ("pontos_q1_time", "Atlanta Hawks Over 33.5", "perdeu")):
            x = analista.resultado_espn(aposta(m, s))
            self.assertEqual((x[0].split(" |")[0], x[1]), ("107 x 111", r), (m, s))
        self.assertEqual((len(self.pedidas), self.espn), (1, []))

    def test_prorrogacao_conta_no_total_e_nao_no_quarto(self):
        self.jogos = [jogo(period=5, home_q4=25, home_ot1=9, home_team_score=120, visitor_ot1=5, visitor_team_score=116)]
        self.assertEqual(analista.resultado_espn(aposta("totals", "Over 235.5"))[1], "ganhou")
        self.assertEqual(analista.resultado_espn(aposta("pontos_q4", "Over 49.5"))[1], "perdeu")

    def test_em_andamento_espera_sem_ir_na_espn(self):
        self.jogos = [jogo(status="4th Qtr", status_state="in_progress")]
        with mock.patch.object(b, "datetime", mock.Mock(wraps=datetime, now=lambda tz=None: datetime(2026, 12, 26, 22, 50, tzinfo=timezone.utc),
                                                        fromisoformat=datetime.fromisoformat)):
            self.assertIsNone(analista.resultado_espn(aposta("totals", "Over 200.5")))
        self.assertEqual(self.espn, [])

    def test_duvida_vai_para_a_espn(self):
        parado = jogo(status="4th Qtr", status_state="in_progress")  # "em andamento" dias depois
        for jogos in ([jogo(home_team_score=108)], [jogo(home_q3=None)], [], [parado], [jogo(datetime="2026-12-27T20:30:00.000Z")], [{"id": 1}],
                      [jogo(status="Postponed", status_state="postponed")]):
            self.jogos, self.espn = jogos, []
            b._COPIA.clear()
            b._PEDIDAS.clear()
            self.assertIsNone(analista.resultado_espn(aposta("totals", "Over 200.5")))
            self.assertEqual(len(self.espn), 1, jogos)

    def test_sem_chave_e_outros_esportes_seguem_como_antes(self):
        with mock.patch.dict(b.os.environ, {"BALLDONTLIE_KEY": ""}):
            analista.resultado_espn(aposta("totals", "Over 200.5"))
        analista.resultado_espn(aposta("totals", "Over 2.5", sport_key="soccer_epl"))
        self.assertEqual((self.pedidas, len(self.espn)), ([], 2))

    def test_limite_por_minuto(self):
        for d in range(10, 20):
            analista.resultado_espn(aposta("totals", "Over 200.5", inicio=f"2026-12-{d}T20:40:00Z"))
        self.assertEqual(len(self.pedidas), b.POR_MINUTO)

    def test_queda_de_rede_repete_uma_vez(self):
        for erro, vezes in ((OSError("rede"), 2), (503, 2), (404, 1), (401, 1)):
            self.pedidas, self.erro = [], erro
            b._PEDIDAS.clear()
            b._EST["ate"] = 0.0
            self.assertIsNone(b.dia_ao_vivo("2026-12-26"))
            self.assertEqual((len(self.pedidas), len(b._PEDIDAS)), (vezes, vezes), erro)      # a repetição conta no limite
        volta = iter([OSError("rede"), {"data": [jogo()]}])
        b._PEDIDAS.clear()
        b._EST["ate"] = 0.0
        with mock.patch.object(b, "_abrir", mock.Mock(side_effect=volta)):
            self.assertEqual(len(b.dia_ao_vivo("2026-12-26")), 1)                             # voltou na 2ª: o ao vivo não perde a volta
        self.assertEqual(b._EST["ate"], 0.0)

    def test_demorada_ou_sem_vaga_nao_repete(self):
        def lenta(url):
            self.t += 15
            raise OSError("demorou")
        with mock.patch.object(b, "_abrir", mock.Mock(side_effect=lenta)) as m:
            self.assertIsNone(b.dia_ao_vivo("2026-12-26"))
        self.assertEqual(m.call_count, 1)
        self.t, self.erro = self.t + 200, OSError("rede")
        b._PEDIDAS[:] = [self.t] * (b.POR_MINUTO - 1)
        self.assertIsNone(b.dia_ao_vivo("2026-12-26"))
        self.assertEqual(len(self.pedidas), 1)

    def test_recusa_por_excesso_volta_ao_limite_gratis_por_uma_hora(self):
        def cabem():
            b._PEDIDAS.clear()
            antes = len(self.pedidas)
            for _ in range(40):
                b.dia_ao_vivo("2026-12-26")
            return len(self.pedidas) - antes
        with mock.patch.object(b, "POR_MINUTO", 25):
            self.assertEqual(cabem(), 25)
            self.t, self.erro = self.t + 61, 429
            self.assertIsNone(b.dia_ao_vivo("2026-12-26"))
            self.t, self.erro = self.t + 21, None
            self.assertEqual(cabem(), b.GRATIS)
            self.t += 3601
            self.assertEqual(cabem(), 25)

    def test_avisa_que_parou_e_que_voltou(self):
        for erro, falhas in ((401, 1), (500, 3), (OSError("rede"), 3)):
            av, self.erro = [], erro
            for i in range(1, falhas + 3):
                b.lados(aposta("totals", "Over 200.5"))
                b.avisar(lambda *a: av.append(a))
                self.assertEqual(len(av), int(i >= falhas), (erro, i))
                self.t += 121
            self.assertEqual("BALLDONTLIE_KEY" in av[0][1], erro == 401)
            self.t, self.erro = self.t + 3601, None
            b.lados(aposta("totals", "Over 200.5"))
            b.avisar(lambda *a: av.append(a))
            self.assertEqual([a[0] for a in av], ["balldontlie parou de responder", "balldontlie voltou"])
            b._COPIA.clear()
            self.t += 61


if __name__ == "__main__":
    unittest.main()
