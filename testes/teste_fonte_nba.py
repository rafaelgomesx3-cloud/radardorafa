"""NBA pela SportsAPI, depois o placar da Unibet, ESPN em último caso (27/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from concurrent.futures import TimeoutError as Demorou
from unittest import mock

import aovivo_nba as nba
import coletor
import fonte_nba as fn
import fonte_stats
import linha_pre
import sportsapi

CFG = dict(json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), stats_fonte="sportsapi")
E = {"id": 9, "homeName": "LA Clippers", "awayName": "Memphis Grizzlies", "start": "2027-01-05T03:30:00Z"}
ESPN = {"ult3_casa": 7, "ult3_fora": 1, "faltas": [], "pior": {"home": -5, "away": -5}, "linha_pre": 2.5, "amostra_min": 3}


def ficha(ate=30.0, passo=0.5, pf=0, sem_lances=False):
    """Casa faz 1 ponto a cada meio minuto; fora faz 2 a cada minuto e meio. Lances com o relógio do quarto, como a API manda."""
    c = [{"minute": "0'", "content": "Clippers lineup change"}]
    t = 0.0
    while t <= ate and not sem_lances:
        q = min(int(t // 12), 3)
        s = round((12 * (q + 1) - t) * 60)
        c.append({"minute": f"{s // 60:02d}:{s % 60:02d}", "scoreLine": f"{int(t * 2)}-{int(t / 1.5) * 2}"})
        t += passo
    return {"commentary": c, "lineups": {"home": {"starters": [{"playerName": "Ivica Zubac", "statistics": {"personalfouls": pf}}]}, "away": {"starters": []}}}


class NBA(unittest.TestCase):
    def setUp(self):
        self.t, self.resp, self.rotas, self.espn, self.linha, self.demora = 1000.0, ficha(), [], 0, -4.5, False
        fn.JOGOS.clear(), fonte_stats._DIAS.clear(), fn._LISTA.update(t=-1e9, jogos=[])
        sportsapi.ACABOU[0] = False
        sportsapi._EST.update(seguidas=0, nivel=0, ate=0.0, desde=-1e9)
        caso = self

        class Agora:
            @staticmethod
            def submit(f, *a):
                r = f(*a)

                def result(s=None):
                    if caso.demora:
                        raise Demorou
                    return r
                return mock.Mock(result=result)
        for a, n, v in ((fn, "_EXEC", Agora), (sportsapi, "chave", lambda: "x"), (coletor, "_SAUDE", {}), (sportsapi, "_abrir", self.abrir), (fn.time, "monotonic", lambda: self.t),
                        (nba, "_espn", self.ler_espn), (nba, "PONTOS", {}), (nba, "LINHA_PRE", {}), (linha_pre, "pinnacle", lambda i: self.linha)):
            p = mock.patch.object(a, n, v)
            p.start()
            self.addCleanup(p.stop)

    def abrir(self, rota):
        self.rotas.append(rota)
        if "/games/live" in rota:
            j = lambda i, c, f, lg: {"id": i, "league": {"id": lg}, "homeTeam": {"name": c}, "awayTeam": {"name": f}}
            return {"matches": [j("g", "Los Angeles Clippers", "Memphis Grizzlies", "GLEAGUE"), j("a", "Los Angeles Lakers", "Memphis Grizzlies", fn.LIGA), j("b", "Los Angeles Clippers", "Memphis Grizzlies", fn.LIGA)]}
        return self.resp

    def ler_espn(self, e):
        self.espn += 1
        return dict(ESPN)

    def ler(self, dec=30.0, pc=60, pf=40):
        return fn.ler(CFG, E, dec, pc, pf)

    def test_conta_certa_e_zero_espn(self):
        r = self.ler()
        self.assertEqual((r["ult3_casa"], r["ult3_fora"], r["amostra_min"], r["linha_pre"], r["fonte"]), (6, 4, 3, -4.5, "SportsAPI"))
        self.assertEqual((self.espn, self.rotas[1]), (0, "/games/b/details?sport=basketball"))     # o time certo, e não a G League
        self.assertEqual(r["pior"]["away"], -21)                 # aos 29,5 min a casa vencia por 21

    def test_quarto_sem_estar_escrito(self):
        ls = fn.lances(ficha(47.5))
        self.assertAlmostEqual(ls[-1][0], 47.5, places=2)
        self.assertEqual([round(x[0], 1) for x in ls], [round(k * 0.5, 1) for k in range(len(ls))])

    def test_lance_antigo_no_fim_da_lista(self):
        """Visto em Rockets x Thunder: um lance do 2º quarto reapareceu depois dos últimos; não é quarto novo nem derruba a ficha."""
        self.resp["commentary"].append({"minute": "06:03", "scoreLine": "35-22"})
        self.assertEqual(fn.lances(self.resp)[-1], (30.0, 60, 40))
        self.assertEqual((self.ler()["fonte"], self.espn), ("SportsAPI", 0))

    def test_intervalo_sem_lances(self):
        self.resp = ficha(23.5)
        self.ler(23.5, 47, 30)
        self.t, self.resp = self.t + 61, {"commentary": [{"minute": "24'", "content": "x"}], "statistics": []}
        r = self.ler(24, 48, 32)
        self.assertEqual((r["fonte"], r["ult3_casa"], self.espn), ("SportsAPI", 6, 0))

    def test_ficha_atrasada_da_o_mesmo(self):
        self.resp = ficha(27.5)
        self.assertEqual([self.ler()[k] for k in ("ult3_casa", "ult3_fora")], [6, 4])
        self.assertEqual(self.espn, 0)

    def test_so_consulta_quando_falta(self):
        self.ler()
        self.assertEqual(len(self.rotas), 2)          # a lista e a ficha
        for x in range(1, 5):                         # 4 min com o dado em mãos: nenhuma consulta
            self.t += 55
            nba.PONTOS.setdefault(9, []).append((30 + x / 2, 60 + x, 40))
            self.assertIsNotNone(self.ler(30 + x / 2, 60 + x, 40))
        self.assertEqual((len(self.rotas), self.espn), (2, 0))
        self.t += 30
        self.ler(32.6, 65, 40)
        self.assertEqual(len(self.rotas), 3)          # 4 min depois: faltas e reserva; a lista não se repete

    def test_faltando_dado_espera_cada_vez_mais(self):
        self.resp = {}
        n = []
        for _ in range(20):
            self.ler()
            n.append(sum("details" in r for r in self.rotas))
            self.t += 15
        self.assertEqual(n[-1], 3)                    # em quase 5 min: aos 0, 60 e 180 s, e não uma por volta

    def test_intervalo_e_comeco_nao_consultam(self):
        self.assertIsNone(fn._espera(CFG, {"pedido": -1e9, "vazias": 0}, 2.5, None))
        self.assertIsNone(fn._espera(CFG, {"pedido": 1, "vazias": 0}, 24, {"x": 1}))
        self.assertEqual(fn._espera(CFG, {"pedido": 1, "vazias": 0}, 24, None), 30)

    def test_cestas_por_minuto_quando_faltam_os_lances(self):
        """O outro formato da ficha: cada cesta com o minuto inteiro."""
        c = [{"type": "goal", "minute": f"{m}'", "homeScore": m * 2, "awayScore": m} for m in range(1, 31)][::-1]
        self.resp = {"incidents": c + [{"type": "period", "minute": "24'"}]}
        r = self.ler(30.4, 61, 30)
        self.assertEqual((r["ult3_casa"], r["ult3_fora"], r["fonte"], self.espn), (7, 3, "SportsAPI", 0))
        self.assertEqual(fn.cestas({"incidents": [{"type": "goal", "minute": "5'", "homeScore": 9, "awayScore": 2}, {"type": "goal", "minute": "3'", "homeScore": 9, "awayScore": 4}]}), [])

    def test_formatos_alternados_se_completam(self):
        self.ler()
        self.t, self.resp = self.t + 250, {"incidents": [{"type": "goal", "minute": f"{m}'", "homeScore": m * 2, "awayScore": m} for m in range(1, 36)]}
        self.assertEqual(self.ler(35.2, 71, 35)["ult3_casa"], 7)
        self.assertEqual((len(fn.JOGOS[9]["lances"]) > 0, len(fn.JOGOS[9]["cestas"]), self.espn), (True, 36, 0))

    def test_ficha_sem_lances_vale_a_anterior(self):
        self.ler()
        self.t, self.resp = self.t + 61, ficha(sem_lances=True)
        self.assertEqual(self.ler(31, 62, 40)["fonte"], "SportsAPI")
        self.assertEqual(self.espn, 0)

    def test_faltas(self):
        self.resp = ficha(pf=4)
        self.assertEqual(self.ler()["faltas"], ["Ivica Zubac (LA Clippers) 4 faltas"])
        self.t, self.resp = self.t + 241, ficha(pf=3)
        self.assertEqual(self.ler()["faltas"], [])

    def test_ordem_unibet_depois_espn(self):
        for ruim in (ficha(26), {}, dict(ficha(), commentary=ficha()["commentary"][20:]), ficha(40)):  # velha, vazia, sem o começo, à frente demais
            fn.JOGOS.clear()
            self.resp, self.espn = ruim, 0
            nba.PONTOS[9] = [(27, 54, 36), (30, 60, 40)]
            r = self.ler()
            self.assertEqual((r["fonte"], r["ult3_casa"], r["linha_pre"], self.espn), ("placar", 6, -4.5, 0))
            nba.PONTOS.clear()
            fn.JOGOS.clear()
            self.assertEqual((self.ler()["ult3_casa"], self.espn), (7, 1))
        self.t += 30
        self.ler()
        self.assertEqual(self.espn, 1)                # reserva em ritmo lento

    def test_placar_que_nao_bate_nao_vale(self):
        self.assertEqual(self.ler(pc=40, pf=60)["ult3_casa"], 7)   # times trocados: ESPN

    def test_sem_linha_le_a_espn_uma_vez(self):
        self.linha = None
        r = self.ler()
        self.assertEqual((r["fonte"], r["linha_pre"], self.espn), ("SportsAPI", 2.5, 1))
        self.t += 200
        self.ler(30.5, 61, 40)
        self.assertEqual(self.espn, 1)

    def test_demora_nao_segura(self):
        self.demora = True
        nba.PONTOS[9] = [(27, 54, 36), (30, 60, 40)]
        self.assertEqual(self.ler()["fonte"], "placar")

    def test_ultimo_minuto_do_quarto(self):
        """No último minuto o relógio vem "25.2", sem os dois pontos: o lance não pode se perder, nem virar quarto novo."""
        c = [("12:00", "0-0"), ("1:05", "20-18"), ("25.2", "24-18"), ("0.0", "26-18"), ("11:40", "26-20"), ("35'", "99-99")]
        ls = fn.lances({"commentary": [{"minute": m, "scoreLine": s} for m, s in c]})
        self.assertEqual([x[1:] for x in ls], [(0, 0), (20, 18), (24, 18), (26, 18), (26, 20)])
        self.assertAlmostEqual(ls[2][0], 12 - 25.2 / 60)
        self.assertAlmostEqual(ls[-1][0], 12 + 20 / 60)

    def test_com_o_dado_em_maos_nao_espera(self):
        esperas = []
        with mock.patch.object(fn, "_EXEC", mock.Mock(submit=lambda f, *a: mock.Mock(result=lambda s=None: esperas.append(s) or ficha()))):
            self.ler()
            self.t += 241
            self.ler()
        self.assertEqual(esperas, [6, 0])

    def test_botao_desligado(self):
        self.assertTrue(fn.ligado(CFG))
        self.assertFalse(fn.ligado(dict(CFG, stats_fonte="espn")))
        with mock.patch.object(sportsapi, "chave", lambda: ""):
            self.assertFalse(fn.ligado(CFG))          # sem a chave: ESPN, como antes
        with mock.patch.object(sportsapi, "ACABOU", [True]):
            self.assertFalse(fn.ligado(CFG))          # assinatura vencida: idem


if __name__ == "__main__":
    unittest.main()
