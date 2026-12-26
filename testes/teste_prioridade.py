"""Canto ou gol no mesmo jogo: os dois saem; a ordem só decide quem usa primeiro o dinheiro do teto."""
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import apoio  # noqa: F401
import aovivo
import aovivo_nba
import bot
import prioridade as pr

INI = "2027-01-05T14:00:00Z"
CFG = {"banca": 10000, "unidade": 100, "exposicao_max_jogo": 0.04, "exposicao_max_jogo_1t": 0.03, "exposicao_max_jogo_2t": 0.07, "exposicao_max_dia": 0.3}


def ap(mercado, ev, stake=100, sel="Over 2.5", **k):
    return {"esporte": "Futebol", "sport_key": "soccer_epl", "liga": "Premier League", "evento_id": "k1", "jogo": "A x B", "casa_time": "A", "fora_time": "B", "inicio": INI,
            "detectada": "2027-01-05T15:00:00+00:00", "tipo": mercado, "casa": "Unibet (Kambi)", "odd_justa": 1.8, "momento": "", "placar": "", "mercado": mercado, "selecao": sel, "odd": 1.9, "ev": ev, "stake": stake, "stake_pct": stake / 10000,
            "minuto": 60, "placar_alerta": "0 x 1", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, **k}


class Prioridade(unittest.TestCase):
    def test_nota(self):
        canto = lambda ev, **k: pr.nota(ap("escanteios_time", ev, **k))
        self.assertLess(canto(0.10), pr.nota(ap("totals", 0.04)))      # EV alto da conta própria não passa na frente do gol conferido
        self.assertGreater(canto(0.20), pr.nota(ap("totals", 0.04)))   # valor muito maior passa

    def test_ordem_leva_extras_juntas(self):
        a, b, c = ap("escanteios_time", 0.10), ap("totals", 0.05), ap("totals", 0.09, sel="Over 3.5")
        self.assertEqual([x[0]["ev"] for x in pr.ordenar([(a, ["m"]), (b, ["m"]), (c, [])])], [0.05, 0.09, 0.10])
        self.assertEqual(pr.ordenar([]), [])

    def despacha(self, al, av=None):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        t, env = Path(t.name), []
        for m, n, v in ((aovivo, "PLAN_AV", t / "av.json"), (aovivo, "PLAN_AV_CSV", t / "av.csv"), (aovivo, "AVISADOS", t / "avis.json"), (aovivo_nba, "PLAN_QUASE", t / "q.json"),
                        (bot, "ler_planilha", lambda: []), (bot, "enviar", lambda cfg, l, push=None: env.append(l))):
            self.addCleanup(setattr, m, n, getattr(m, n))
            setattr(m, n, v)
        aovivo.VOLTA[0] = 0
        saiu = aovivo.despachar(CFG, al, [] if av is None else av)
        return saiu, env, json.loads((t / "q.json").read_text(encoding="utf-8")) if (t / "q.json").exists() else []

    def test_com_dinheiro_saem_os_dois(self):
        m = [("x", True), ("EV 5.0% · R$ 100", False)]
        saiu, env, q = self.despacha([(ap("escanteios_time", 0.10, sel="A Over 5.5"), m), (ap("totals", 0.05), m)])
        self.assertEqual([p["mercado"] for p in saiu], ["totals", "escanteios_time"])
        self.assertEqual((len(env), q), (2, []))
        self.assertEqual([p.get("canto_e_gol") for p in saiu], [None, True])

    def test_teto_fica_com_o_melhor_e_anota_o_outro(self):
        m = [("x", True), ("EV 5.0% · R$ 390", False)]
        saiu, _, q = self.despacha([(ap("escanteios_time", 0.10, 290, sel="A Over 5.5", minuto=30), m), (ap("totals", 0.05, 290, minuto=30), m)])
        self.assertEqual([(p["mercado"], p["stake"]) for p in saiu], [("totals", 290)])
        self.assertEqual([(p["mercado"], p["filtro"]) for p in q], [("escanteios_time", pr.FILTRO_TETO)])

    def test_barrada_devolve_a_vez(self):
        m = [("x", True), ("EV 5.0% · R$ 290", False)]
        av = ["1|gols|Over|0-1", "1|escanteios_time", "1|escanteios_time|A 5.5", "2|gols|Over|0-0", "q|1|x"]
        self.despacha([(ap("escanteios_time", 0.10, 290, sel="A Over 5.5", minuto=30), m), (ap("totals", 0.05, 290, minuto=30), m)], av)
        self.assertEqual([k for k in av if not k.startswith("q|")], ["1|gols|Over|0-1", "2|gols|Over|0-0"])   # canto barrado pelo teto: livre; o gol saiu: segue marcado
        self.assertIn("q|1|x", av)
        av = ["1|gols|Over|0-1"]
        self.despacha([(ap("totals", 0.05), m), (ap("totals", 0.05, sel="Over 1.5", odd=3.0), m)], av)
        self.assertEqual([k for k in av if not k.startswith("q|")], ["1|gols|Over|0-1"])                       # um do mesmo assunto saiu: não repete

    def test_over_limite_convive_com_under25(self):
        under, m = ap("totals", 0.05, sel="Under 2.5", minuto=None), [("x", True), ("EV 5.0% · R$ 100", False)]
        contra = lambda aberta=under, sel="Over 1.5", **k: bot.contra_aberta(ap("totals", 0.05, sel=sel, **{"minuto": 70, "placar_alerta": "1 x 0", **k}), [aberta])
        self.assertIsNone(contra())
        u35 = ap("totals", 0.05, sel="Under 3.5")
        self.assertIsNone(contra(u35, "Over 2.5", placar_alerta="1 x 1"))
        self.assertIsNone(contra(u35, "Over 1.5"))                     # 1 gol: over limite é o Over 1.5
        self.assertIsNotNone(contra(u35, "Over 1.5", minuto=69))
        self.assertIsNotNone(contra(u35, "Over 0.5", placar_alerta="0 x 0"))
        self.assertIsNone(contra(u35, "Over 2.5", placar_alerta="2 x 0"))
        for k in ({"minuto": 69, "placar_alerta": "1 x 1"}, {"placar_alerta": "1 x 0"}, {"placar_alerta": "2 x 1"}):
            self.assertIsNotNone(contra(u35, "Over 2.5", **k), k)
        self.assertIsNotNone(contra(u35, "Over 3.5", placar_alerta="2 x 1"))
        for k in ({"minuto": 69}, {"placar_alerta": "0 x 0"}, {"placar_alerta": "1 x 1", "sel": "Over 2.5"}, {"sel": "Over 2.5"}, {"aberta": ap("totals", 0.05, sel="Under 1.5")}):
            self.assertIsNotNone(contra(**k), k)                       # fora do caso pedido a trava continua
        with unittest.mock.patch.object(bot, "ler_planilha", lambda: [under]):
            for minuto, n in ((72, 1), (65, 0)):
                t = tempfile.TemporaryDirectory()
                self.addCleanup(t.cleanup)
                env, d = [], Path(t.name)
                with unittest.mock.patch.multiple(aovivo, PLAN_AV=d / "av.json", PLAN_AV_CSV=d / "av.csv", AVISADOS=d / "a.json"), \
                        unittest.mock.patch.object(aovivo_nba, "PLAN_QUASE", d / "q.json"), unittest.mock.patch.object(bot, "enviar", lambda cfg, l, push=None: env.append(l)):
                    saiu = aovivo.despachar(CFG, [(ap("totals", 0.05, sel="Over 1.5", minuto=minuto, placar_alerta="1 x 0"), m)], [])
                self.assertEqual((len(saiu), len(env)), (n, n))
                if n:
                    self.assertTrue(saiu[0]["com_under"])
                    self.assertIn("ganham os dois", env[0][-1][0])

    def test_primeiro_tempo_nao_usa_a_cota_toda(self):
        livre = lambda minuto, *ja, **k: bot.livre_aovivo(CFG, ap("totals", 0.05, minuto=minuto, **k), [], list(ja))
        cheio = ap("totals", 0.05, 300, minuto=30)
        self.assertEqual(livre(30, cheio), (0.0, "do jogo"))
        self.assertEqual(livre(45, cheio), (400.0, "do jogo"))   # intervalo e 2º tempo: sobra mais do que o 1º pôde usar
        self.assertEqual(livre(60, cheio, ap("escanteios_time", 0.1, 400)), (0.0, "do jogo"))
        self.assertEqual(livre(60, cheio, esporte="Basquete"), (100.0, "do jogo"))   # só futebol


if __name__ == "__main__":
    unittest.main()
