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

    def test_over_limite_dos_campeonatos_de_mais_gols(self):
        al = lambda liga, ev, minuto=75, mercado="totals", **k: (ap(mercado, ev, sport_key=liga, minuto=minuto, **k), [("alerta", True)])
        ale, mex, ing = al("soccer_germany_bundesliga", .03), al("soccer_mexico_ligamx", .05), al("soccer_epl", .12)
        self.assertEqual(pr.ordenar([ing, mex, ale]), [ale, mex, ing])                       # nenhum é cortado
        self.assertIn("1º da lista", ale[1][-1][0])
        self.assertEqual((len(pr.ordenar([ale])[0][1]), len(ing[1])), (2, 1))                # o aviso não se repete
        self.assertEqual(ale[0]["ev"], .03)
        trocacao = al("soccer_epl", .03, criterio=1)
        self.assertIs(pr.ordenar([ale, trocacao])[0], trocacao)                              # o critério do contexto segue na frente
        disputa = al("soccer_epl", .03, contexto_over=2)
        self.assertEqual(pr.ordenar([ing, ale, disputa]), [disputa, ale, ing])               # contexto antes do campeonato
        self.assertEqual(pr.campeonato_over(al("soccer_spl", .05, 20, "gols_1t")[0]), 4)
        for fora in (al("soccer_spl", .05), al("soccer_germany_bundesliga", .05, 60), al("soccer_germany_bundesliga", .05, "Int"), al("soccer_germany_bundesliga", .05, sel="Under 2.5")):
            self.assertIsNone(pr.campeonato_over(fora[0]))
        self.assertLessEqual({x for v in pr.OVER_LIMITE.values() for x in v}, set(aovivo.SPORT.values()))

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

    def test_ordem_dos_cantos_limite(self):
        c = lambda ev, sk="soccer_epl", **k: (dict(ap("escanteios", ev, **k), tipo="Canto limite", sport_key=sk), [("x", True)])
        al = [c(.12), c(.06, "soccer_mexico_ligamx"), c(.05, contexto_canto=1), c(.09, "soccer_brazil_campeonato")]
        out = pr.ordenar(al)
        self.assertEqual([l["ev"] for l, _ in out], [.05, .06, .09, .12])    # contexto, campeonato (México antes do Brasil no fim), valor
        self.assertIn("muitos cantos", out[1][1][-1][0])
        self.assertEqual(len(out[3][1]), 1)
        gol = (ap("totals", .20), [("x", True)])
        self.assertEqual(pr.ordenar([gol] + al)[0][0]["mercado"], "totals")  # o gol não perde a vez dele
        self.assertIsNone(pr.campeonato_canto(ap("escanteios_time", .1)))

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

    def test_over_limite_nao_sai_com_under_aberto(self):
        """Saiu a exceção de 26/12: nem o Over limite convive com um Under aberto (pedido do usuário, 28/12/2026)."""
        m = [("x", True), ("EV 5.0% · R$ 100", False)]
        for sel, placar, aberta, n in (("Over 1.5", "1 x 0", "Under 2.5", 0), ("Over 1.5", "1 x 0", "Under 3.5", 0), ("Over 2.5", "1 x 1", "Under 3.5", 0), ("Over 2.5", "1 x 1", None, 1)):
            t = tempfile.TemporaryDirectory()
            self.addCleanup(t.cleanup)
            env, d = [], Path(t.name)
            pre = [ap("totals", 0.05, sel=aberta, minuto=None)] if aberta else []
            with unittest.mock.patch.multiple(aovivo, PLAN_AV=d / "av.json", PLAN_AV_CSV=d / "av.csv", AVISADOS=d / "a.json"), unittest.mock.patch.object(bot, "ler_planilha", lambda: pre), \
                    unittest.mock.patch.object(aovivo_nba, "PLAN_QUASE", d / "q.json"), unittest.mock.patch.object(bot, "enviar", lambda cfg, l, push=None: env.append(l)):
                saiu = aovivo.despachar(CFG, [(ap("totals", 0.05, sel=sel, minuto=72, placar_alerta=placar), m)], [])
            self.assertEqual((len(saiu), len(env)), (n, n), (sel, aberta))

    def test_primeiro_tempo_nao_usa_a_cota_toda(self):
        livre = lambda minuto, *ja, **k: bot.livre_aovivo(CFG, ap("totals", 0.05, minuto=minuto, **k), [], list(ja))
        cheio = ap("totals", 0.05, 300, minuto=30)
        self.assertEqual(livre(30, cheio), (0.0, "do jogo"))
        self.assertEqual(livre(45, cheio), (400.0, "do jogo"))   # intervalo e 2º tempo: sobra mais do que o 1º pôde usar
        self.assertEqual(livre(60, cheio, ap("escanteios_time", 0.1, 400)), (0.0, "do jogo"))
        self.assertEqual(livre(60, cheio, esporte="Basquete"), (100.0, "do jogo"))   # só futebol


if __name__ == "__main__":
    unittest.main()
