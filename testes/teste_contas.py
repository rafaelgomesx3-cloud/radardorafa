"""Contas que mexem com dinheiro: margem, valor, resultado, lucro, conflitos e limites de exposição."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import copy
import json
import unittest
from datetime import datetime, timedelta, timezone

import bot
import coletor
import pausa

CFG = json.load(open("config.json", encoding="utf-8"))
AGORA = datetime.now(timezone.utc)


def aposta(**k):
    base = {"evento_id": "k1", "esporte": "Futebol", "jogo": "Arsenal x Chelsea", "casa_time": "Arsenal", "fora_time": "Chelsea",
            "inicio": (AGORA + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ"), "mercado": "h2h", "selecao": "Arsenal", "casa": "Unibet (Kambi)",
            "odd": 2.2, "odd_justa": 2.1, "prob": 0.476, "ev": 0.048, "stake": 100.0, "resultado": "pendente"}
    return {**base, **k}


class Margem(unittest.TestCase):
    def test_odd_americana(self):
        self.assertEqual([coletor._dec(x) for x in (100, 150, -200, -110)], [2.0, 2.5, 1.5, 1.909])

    def test_probabilidades_somam_um(self):
        for odds in ([2.0, 3.6, 3.9], [1.95, 1.95], [1.2, 5.0], [1.05, 13.0, 29.0]):
            for conta in bot._sem_margem(odds):
                self.assertAlmostEqual(sum(conta), 1, places=6)
            self.assertAlmostEqual(sum(coletor._shin(dict(enumerate(odds))).values()), 1, places=6)

    def test_lados_iguais_dao_meio_a_meio(self):
        self.assertAlmostEqual(coletor._shin({"a": 1.91, "b": 1.91})["a"], 0.5, places=6)

    def test_linha_que_devolve_reduz_o_valor(self):
        cobre = {1.5: 0.75, 2.5: 0.5}  # 25% de chance de parar exatamente no 2
        self.assertEqual(coletor._fator_ev(2.5, cobre), 1.0)
        self.assertAlmostEqual(coletor._fator_ev(2.0, cobre), 0.75)
        self.assertAlmostEqual(coletor._fator_ev(2.25, cobre), 0.875)
        self.assertIsNone(coletor._fator_ev(4.0, cobre))


class Resultado(unittest.TestCase):
    def test_total_e_handicap(self):
        casos = [("totals", "Over 2.5", 2, 1, "ganhou"), ("totals", "Under 2.5", 2, 1, "perdeu"), ("totals", "Over 3", 2, 1, "anulada"),
                 ("totals", "Over 2.75", 2, 1, "meia vitória"), ("totals", "Under 2.75", 2, 1, "meia derrota"),
                 ("spreads", "Arsenal -1", 2, 1, "anulada"), ("spreads", "Chelsea +1.5", 2, 1, "ganhou"), ("spreads", "Arsenal -1.25", 2, 1, "meia derrota"),
                 ("h2h", "Arsenal", 2, 1, "ganhou"), ("h2h", "Draw", 1, 1, "ganhou"), ("h2h", "Arsenal", 1, 1, "perdeu"), ("h2h", "Chelsea", 0, 1, "ganhou")]
        for merc, sel, h, f, certo in casos:
            with self.subTest(merc=merc, sel=sel, placar=(h, f)):
                self.assertEqual(bot._resultado(aposta(mercado=merc, selecao=sel), {"Arsenal": h, "Chelsea": f}), certo)

    def test_sem_placar_nao_decide(self):
        self.assertIsNone(bot._resultado(aposta(), {"Arsenal": 1}))

    def test_lucro(self):
        self.assertEqual([bot.lucro_un(2.2, r) for r in ("ganhou", "meia vitória", "anulada", "meia derrota", "perdeu")], [1.2, 0.6, 0.0, -0.5, -1.0])


class Regras(unittest.TestCase):
    def test_aposta_com_dado_errado_nao_entra(self):
        self.assertIsNone(bot.aposta_incoerente(aposta()))
        for ruim in ({"odd": float("nan")}, {"odd": 1.0}, {"prob": 1.2}, {"stake": -1}, {"casa_time": ""}, {"fora_time": "Arsenal"}, {"ev": None},
                     {"inicio": (AGORA - timedelta(minutes=1)).isoformat()}, {"inicio": "amanhã"}):
            with self.subTest(ruim=ruim):
                self.assertTrue(bot.aposta_incoerente(aposta(**ruim)))

    def test_mesmo_jogo_nao_aposta_nos_dois_lados(self):
        a, b, c = aposta(ev=0.05), aposta(selecao="Chelsea", ev=0.03), aposta(mercado="totals", selecao="Over 2.5")
        fica = [(x["mercado"], x["selecao"]) for x in bot.resolver_conflitos([b, a, c])]
        self.assertEqual(sorted(fica), [("h2h", "Arsenal"), ("totals", "Over 2.5")])
        self.assertEqual(bot.resolver_conflitos([a], [b]), [])  # quem já está na planilha manda

    def test_repetida_sai_e_fica_a_com_resultado(self):
        self.assertEqual(bot.sem_duplicatas([aposta(), aposta(resultado="ganhou")]), [aposta(resultado="ganhou")])

    def test_dia_do_jogo_e_o_de_brasilia(self):
        self.assertEqual(bot.dia_br(aposta(inicio="2027-01-06T01:00:00Z")), "2027-01-05")

    def test_limites_de_exposicao(self):
        banca = CFG["banca"]
        muitas = [aposta(evento_id=f"k{j}", casa_time=f"Time{j}", fora_time=f"Rival{j}", jogo=f"Time{j} x Rival{j}", mercado=m, selecao=s, stake=300.0)
                  for j in range(20) for m, s in (("h2h", f"Time{j}"), ("totals", "Over 2.5"), ("escanteios", "Over 9.5"))]
        for vivo in ([], [aposta(evento_id="v", stake=500.0, resultado="perdeu")]):
            plan = bot.equilibrar_exposicao(copy.deepcopy(muitas), CFG, AGORA, vivo)
            por_jogo = {}
            for p in plan:
                self.assertGreaterEqual(p["stake"], 0)
                self.assertLessEqual(p["stake"], 300)
                por_jogo[p["evento_id"]] = por_jogo.get(p["evento_id"], 0) + p["stake"]
            self.assertLessEqual(max(por_jogo.values()), banca * CFG["exposicao_max_jogo"] + 0.1)
            for dia in {bot.dia_br(p) for p in plan}:
                teto = min(banca * (CFG["exposicao_max_dia"] - CFG["exposicao_aovivo_dia"]), bot.teto_total_pre(CFG, vivo, dia) or banca)
                self.assertLessEqual(bot.apostado_dia(plan, dia), teto + 1)

    def test_teto_por_jogo(self):
        um = [aposta(mercado=m, selecao=s, stake=300.0) for m, s in (("h2h", "Arsenal"), ("totals", "Over 2.5"), ("escanteios", "Over 9.5"), ("btts", "Sim"))]
        teto = CFG["banca"] * CFG["exposicao_max_jogo"]
        self.assertGreater(1200, teto)
        self.assertAlmostEqual(sum(p["stake"] for p in bot.equilibrar_exposicao(um, CFG, AGORA)), teto, delta=0.1)

    def test_pausa_programada(self):
        ini, fim = datetime.fromisoformat("2027-01-10T03:00-03:00"), datetime.fromisoformat("2027-01-11T04:30-03:00")
        antes, pausa.periodo = pausa.periodo, lambda: (ini, fim)
        antes_cfg, pausa._config = pausa._config, dict  # sem a conferência da volta, que tem teste próprio (teste_volta.py)
        try:
            self.assertEqual([pausa.resta(0, t) > 0 for t in (ini - timedelta(minutes=1), ini, fim - timedelta(seconds=1), fim)], [False, True, True, False])
            self.assertGreater(pausa.resta(30, ini - timedelta(minutes=20)), 0)
        finally:
            pausa.periodo, pausa._config = antes, antes_cfg


if __name__ == "__main__":
    unittest.main()
