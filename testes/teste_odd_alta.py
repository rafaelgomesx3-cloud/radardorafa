"""odd_alta.py: de 2,30 para cima só com contexto; o resto fica anotado, sem alerta."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aovivo
import aovivo_nba
import bot
import odd_alta as oa

CFG = json.load(open("config.json", encoding="utf-8"))
INI = (datetime.now(timezone.utc) + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pre(odd, ver="APOSTAR", conf="alta", evm=0.05, **k):
    return {"evento_id": "k1", "sport_key": "soccer_epl", "esporte": "Futebol", "liga": "Premier League", "jogo": "A x B", "casa_time": "A", "fora_time": "B", "inicio": INI,
            "mercado": "h2h", "selecao": "A", "casa": "Unibet (Kambi)", "odd": odd, "odd_justa": 2.2, "ev": 0.06, "ev_min_metodos": evm,
            "analise": {"parecer": {"veredito": ver, "confianca": conf}}, **k}


def vivo(odd, esporte="Futebol", **k):
    return {"evento_id": "k7", "esporte": esporte, "liga": "L", "jogo": "A x B", "casa_time": "A", "fora_time": "B", "sport_key": "soccer_epl", "inicio": INI, "tipo": "Gols", "mercado": "totals",
            "selecao": "Over 2.5", "casa": "Unibet (Kambi)", "odd": odd, "odd_justa": odd / 1.06, "ev": 0.06, "stake": 100, "stake_pct": 0.01, "minuto": 60, "placar_alerta": "1 x 1", "momento": "",
            "detectada": datetime.now(timezone.utc).isoformat(), "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, **k}


class OddAlta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t = Path(t.name)
        oa.ARQ = self.t / "altas.json"

    def test_pre(self):
        for a, fica in ((pre(2.29, "NAO APOSTAR"), True), (pre(2.3, "NÃO APOSTAR"), False), (pre(2.6), True), (pre(2.6, conf="baixa"), False), (pre(2.6, evm=0.03), False),
                        (pre(2.6, ver=""), False), (pre(2.6, "APOSTAR SE A ODD FOR >= 2,50"), True), (pre(2.6, "APOSTAR SE A ODD FOR >= 2.70"), False),
                        (pre(2.6, ver="", mercado="btts", selecao="Sim"), True), (dict(pre(2.6), analise=None), False)):
            with self.subTest(odd=a["odd"], v=a["analise"]):
                self.assertEqual(len(oa.filtrar_pre([a], CFG, [])), int(fica))
        self.assertEqual(len(oa.filtrar_pre([pre(2.6, "")], CFG, [pre(2.6)])), 1)  # já na planilha: continua
        self.assertEqual(oa.filtrar_pre([pre(2.6)], CFG, [])[0]["odd_alta"][:10], "IA a favor")

    def test_anota_uma_vez_e_da_resultado(self):
        for _ in range(2):
            oa.filtrar_pre([pre(2.6, "")], CFG, [])
        self.assertEqual(len(oa._ler()), 1)
        import analista
        real, analista.resultado_espn = analista.resultado_espn, lambda p: ("2 x 1", "ganhou")
        self.addCleanup(setattr, analista, "resultado_espn", real)
        self.assertEqual(oa.liquidar(datetime.now(timezone.utc) + timedelta(days=1)), 1)
        self.assertAlmostEqual(oa._ler()[0]["lucro_unidade"], 1.6)
        self.assertIn("acerto 100%", oa.resumo([], [], [])[4][0])

    def test_vivo(self):
        P = lambda c, g, k: {"chutes": c, "gol": g, "cantos": k}
        B = lambda **k: vivo(2.5, "Basquete", tipo="Total de pontos", **k)
        for p, fica in ((vivo(2.29), True), (vivo(2.5), False), (vivo(2.5, pressao=P(4, 1, 1)), False), (vivo(2.5, pressao=P(3, 2, 0)), True), (vivo(2.5, pressao=P(None, None, 3)), False),
                        (vivo(2.5, selecao="Under 2.5", pressao=P(3, 2, 0)), False), (vivo(2.5, mercado="escanteios", pressao=P(4, 0, 2)), True), (vivo(2.5, mercado="escanteios", pressao=P(3, 2, 3)), False),
                        (vivo(3.2, tipo="Favorito perdendo"), True), (vivo(2.5, tipo="Trocação"), True), (B(folga=9, quartos=1.5), False), (B(folga=3, quartos=2), True), (B(folga=1, quartos=3), False),
                        (B(folga_placar=6, quartos=2.5, mercado="spreads", selecao="A -3.5"), True), (B(quartos=3), False)):
            with self.subTest(p=(p["tipo"], p["mercado"], p["selecao"], p["odd"], p.get("folga"), p.get("pressao"))):
                self.assertEqual(not oa.barrada(CFG, p), fica)

    def test_cenarios_existem_no_codigo(self):
        t = Path("aovivo.py").read_text(encoding="utf-8") + Path("aovivo_nba.py").read_text(encoding="utf-8")
        for c in ("Trocação", "Jogo aberto", "Gol tardio", "Intervalo", "Q4 forte"):
            self.assertIn(f'"{c}"', t)
        self.assertEqual({f"{x.capitalize()} perdendo" for x in ("SUPER FAVORITO", "FAVORITO")} - set(oa.CENARIOS), set())

    def test_gols_1t_tenta_abaixo_do_teto(self):
        self.addCleanup(setattr, aovivo_nba, "PLAN_QUASE", aovivo_nba.PLAN_QUASE)
        aovivo_nba.PLAN_QUASE = self.t / "q.json"
        e = {"event": {"id": 7, "homeName": "A", "awayName": "B", "start": INI}}
        K = {"gols_1t": {0.5: {"Over": 1.62, "Under": 2.2}, 1.5: {"Over": 2.75, "Under": 1.4}}}
        P = {"gols_1t": {0.5: {"over": 1.6, "under": 2.4}, 1.5: {"over": 2.5, "under": 1.55}}}
        m = lambda g: {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 3, "chutes_f": 2, "gol_c": g, "gol_f": 0, "cantos_c": 1, "cantos_f": 0, "defesas_c": 1, "defesas_f": 0}
        cfg = dict(CFG, aovivo_ev_minimo=-0.05)
        faz = lambda g: [x[0]["odd"] for x in aovivo._over_1t(cfg, e, "Premier League", "A", "B", 0, 0, 20, "FIRST_HALF", K, P, m(g), [])]
        self.assertEqual(faz(3), [2.75])  # pressão forte: vale a odd alta
        self.assertEqual(faz(1), [1.62])  # sem contexto: anota a alta e fica com a outra linha
        self.assertEqual([p["odd"] for p in json.loads(aovivo_nba.PLAN_QUASE.read_text(encoding="utf-8"))], [2.75])

    def test_despachar(self):
        env = []
        for m, n, v in ((aovivo, "PLAN_AV", self.t / "av.json"), (aovivo, "PLAN_AV_CSV", self.t / "av.csv"), (aovivo, "AVISADOS", self.t / "avis.json"), (aovivo_nba, "PLAN_QUASE", self.t / "q.json"),
                        (bot, "ler_planilha", lambda: []), (bot, "enviar", lambda cfg, l, push=None: env.append(l))):
            self.addCleanup(setattr, m, n, getattr(m, n))
            setattr(m, n, v)
        msg = lambda: [("➡️ x", True), ("EV 6.0% · R$ 100", False)]
        al = [(vivo(2.6), msg()), (vivo(2.1, selecao="Over 1.5"), []),                                     # principal barrada leva a extra junto
              (vivo(2.6, evento_id="k8", jogo="C x D", casa_time="C", fora_time="D", pressao={"chutes": 5, "gol": 3, "cantos": 1}), msg()),  # com contexto
              (vivo(1.9, evento_id="k9", jogo="E x F", casa_time="E", fora_time="F"), msg())]
        saiu = aovivo.despachar(CFG, al, [])
        self.assertEqual(sorted(p["evento_id"] for p in saiu), ["k8", "k9"])
        self.assertEqual([p.get("filtro") for p in json.loads((self.t / "q.json").read_text(encoding="utf-8"))], [oa.FILTRO] * 2)
        self.assertEqual(sum("🎲" in t for l in env for t, _ in l), 1)


if __name__ == "__main__":
    unittest.main()
