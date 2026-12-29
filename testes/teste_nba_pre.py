"""Pré-jogo do basquete no modelo de 30/12: até 4 leituras por dia, só na vez, escalação antes do crédito, desfalques da balldontlie."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import balldontlie
import base_stats
import bot
import coletor
import fontes
import nba_pre as n

SK = "basketball_nba"
z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
NOITE = datetime(2027, 1, 6, 0, 0, tzinfo=timezone.utc)                # 21h de Brasília


def ev(i, ini, casa="Toronto Raptors", fora="Denver Nuggets"):
    return {"id": i, "commence_time": z(ini), "home_team": casa, "away_team": fora}


class Pre(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        n._AGENDA.clear()
        n._LEIT.clear()
        self.addCleanup(n._LEIT.clear)
        self.addCleanup(n._AGENDA.clear)
        self.addCleanup(n.MODO.__setitem__, 0, None)
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        self.cfg = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "basquete_atual": False, "so_fontes_pagas": False}
        fontes.ligar(self.cfg)
        self.t, self.pedidos, self.resta = NOITE - timedelta(minutes=20), [], "70"
        self.jogos = [ev("a1f", NOITE), ev("b2e", NOITE + timedelta(minutes=10), "Los Angeles Clippers", "Los Angeles Lakers"), ev("c3d", NOITE + timedelta(hours=1), "Miami Heat", "Utah Jazz"),
                      ev("d4c", NOITE + timedelta(hours=3), "Phoenix Suns", "Chicago Bulls"), ev("e5b", NOITE + timedelta(hours=3), "Sacramento Kings", "Boston Celtics"),
                      ev("f6a", NOITE + timedelta(hours=2), "Dallas Mavericks", "Brooklyn Nets")]
        self.casa = {"unibet_nl": (2.10, 1.75), "betsson": (1.95, 1.87)}
        self.velha = 60
        import linha_pre
        for m in (mock.patch.object(coletor, "AGENDA_LIGAS", Path(t.name) / "a.json"), mock.patch.object(linha_pre, "guardar", lambda *a: None), mock.patch.object(n, "ARQ", Path(t.name) / "n.json"), mock.patch.object(n, "FECHAMENTO", Path(t.name) / "f.json"), mock.patch.object(n, "_agora", lambda: self.t),
                  mock.patch.object(bot, "_get", self.get), mock.patch.dict(os.environ, {"ODDS_API_KEY": "x"}), mock.patch.object(coletor, "_mistura_nba", lambda c, a, b, p, l, lt, po, i, per: po)):
            m.start()
            self.addCleanup(m.stop)

    def get(self, cam, p):
        self.pedidos.append(cam)
        if cam.endswith("/events"):
            return (self.jogos if SK in cam else []), self.resta, "0"
        self.params, quando, out = p, z(self.t - timedelta(seconds=self.velha)), []
        for e in self.jogos:
            mk = lambda o, u: [{"key": "totals", "last_update": quando, "outcomes": [{"name": "Over", "point": 221.5, "price": o}, {"name": "Under", "point": 221.5, "price": u}]},
                               {"key": "spreads", "last_update": quando, "outcomes": [{"name": e["home_team"], "point": -3.5, "price": 1.9}, {"name": e["away_team"], "point": 3.5, "price": 1.9}]}]
            out.append({**e, "bookmakers": [{"key": k, "markets": mk(*x)} for k, x in {"pinnacle": (1.93, 1.93), **self.casa}.items()]})
        self.resta = str(int(self.resta) - 2)
        return out, self.resta, "0"

    def buscar(self, **k):
        with mock.patch.object(coletor, "datetime", mock.Mock(wraps=datetime, now=lambda tz=None: self.t, fromisoformat=datetime.fromisoformat)), \
             mock.patch.object(bot, "fim_do_dia", lambda c, a=None: self.t + timedelta(hours=12)):
            return coletor.buscar_gratis(self.cfg, so_ligas={"NBA"}, **k)

    def pagas(self):
        return sum(x.endswith("/odds") for x in self.pedidos)

    def test_leitura_acha_valor_e_diz_a_casa(self):
        n.MODO[0] = "escalacao"
        ap, jogos, erros = self.buscar(ate_min=35)
        self.assertEqual((erros, self.pagas(), jogos), ([], 1, 2))
        self.assertEqual({(a["selecao"], a["casa"], float(a["odd"])) for a in ap if a["mercado"] == "totals"}, {("Over 221.5", "Unibet", 2.10)})
        self.assertAlmostEqual(ap[0]["ev"], .05, delta=.001)
        self.assertEqual(len(self.params["bookmakers"].split(",")), 10)          # 10 casas = 1 crédito por mercado
        self.assertEqual(self.params["markets"], "totals,spreads")

    def test_fora_da_vez_nao_gasta_e_guarda_as_publicadas(self):
        for modo in (None, "busca", "escalacao"):
            self.t, n.MODO[0] = NOITE - timedelta(hours=10), modo                 # 11h de Brasília
            self.assertEqual(self.buscar(), ([], 0, []))
            self.assertIn("NBA", coletor.SEM_REFERENCIA)
        self.assertEqual(self.pagas(), 0)

    def test_no_maximo_quatro_por_dia(self):
        for modo, m in [("busca", -540), ("busca", -420), ("busca", -300)] + [("escalacao", x) for x in (-20, -10, 40, 100, 160, 165)]:
            self.t, n.MODO[0] = NOITE + timedelta(minutes=m), modo
            n._LEIT.clear()
            self.buscar(ate_min=35)
        self.assertEqual(self.pagas(), 4)
        fs = json.loads(n.ARQ.read_text(encoding="utf-8"))[SK]["feitas"]
        self.assertEqual([f["tipo"] for f in fs], ["meio-dia", "perto", "perto", "perto"])
        self.assertEqual([set(f["jogos"]) for f in fs[1:3]], [{"a1f", "b2e"}, {"c3d"}])     # 4 horários para 3 leituras: o das 23h (1 jogo) fica de fora
        self.assertEqual(set(fs[3]["jogos"]), {"d4c", "e5b"})

    def test_preco_velho_e_sem_credito(self):
        self.velha, n.MODO[0] = 1200, "escalacao"
        self.assertEqual(self.buscar(ate_min=35)[0], [])
        n._LEIT.clear(); n._AGENDA.clear(); n.ARQ.unlink()
        self.resta, antes = "1", self.pagas()
        self.assertEqual(self.buscar(ate_min=35)[0], [])
        self.assertEqual(self.pagas(), antes)

    def test_linha_alternativa_do_oddspapi(self):
        self.casa = {}
        jogos = {"a1f": ({"casa": "Toronto Raptors", "fora": "Denver Nuggets", "inicio": z(NOITE), "totals": {221.5: {"over": 1.93, "under": 1.93}}, "spreads": {}}, {})}
        alt = {("Toronto Raptors", "Denver Nuggets", z(NOITE)): {"totals": {222.5: {"over": 2.0, "under": 1.86}}, "spreads": {-4.5: {"home": 2.0, "away": 1.85}}}}
        self.assertEqual(n._completar(jogos, alt), 1)
        self.assertEqual((sorted(jogos["a1f"][0]["totals"]), sorted(jogos["a1f"][0]["spreads"])), ([221.5, 222.5], [-4.5]))

    def test_so_gasta_depois_da_escalacao(self):
        lista, dormiu = {}, []

        def espera(s):
            dormiu.append(s)
            self.t += timedelta(seconds=s)
        with mock.patch.object(analista, "lista_nba", lambda i: lista), mock.patch.object(coletor, "buscar_gratis", return_value=([], 0, [])) as b:
            self.assertEqual(bot.pos_escalacao(self.cfg, espera, lambda: self.t), 0)
            self.assertFalse(b.called)
            self.t, tem = NOITE - timedelta(minutes=20), {"ativos": ["x"]}
            lista.update({"Raptors": tem, "Nuggets": tem, "Clippers": tem, "Lakers": tem})
            bot.pos_escalacao(self.cfg, espera, lambda: self.t)
            self.assertTrue(b.called)
        self.assertEqual((self.pagas(), n.MODO[0]), (0, None))

    def test_fechamento(self):
        n.MODO[0] = "escalacao"
        self.buscar(ate_min=35)
        p = {"evento_id": "ka1f", "sport_key": SK, "mercado": "totals", "selecao": "Over 221.5", "casa_time": "Toronto Raptors", "fora_time": "Denver Nuggets", "inicio": z(NOITE), "resultado": "pendente", "odd": 2.1}
        with mock.patch.object(coletor, "datetime", mock.Mock(wraps=datetime, now=lambda tz=None: self.t, fromisoformat=datetime.fromisoformat)):
            self.assertEqual(n.guardar_fechamento([p, {**p, "inicio": z(NOITE + timedelta(hours=3))}]), 1)
        with mock.patch.object(bot, "FECHAMENTO", n.FECHAMENTO.with_name("fechamento.json")):
            n.FECHAMENTO.rename(n.FECHAMENTO.with_name("fechamento_pre.json"))
            self.assertAlmostEqual(bot.aplicar_fechamento([p])[0]["clv"], .05, delta=.001)

    def test_nada_mais_gasta_credito(self):
        for k in ("lote_ativo", "acompanhar_ativo", "aovivo_confirma_dia", "oddspapi_preco_agora", "oddspapi_conferir", "oddspapi_varredura"):
            self.assertFalse(self.cfg[k], k)

    def test_resultado_com_os_nomes_da_the_odds_api(self):
        lado = lambda l, q: {f"{l}_q{i}": q for i in range(1, 5)} | {f"{l}_team_score": q * 4}
        j = {"id": 1, "status": "Final", "datetime": z(NOITE), "home_team": {"full_name": "LA Clippers"}, "visitor_team": {"full_name": "Los Angeles Lakers"}, **lado("home", 28), **lado("visitor", 25)}
        with mock.patch.object(balldontlie, "_jogos", lambda d: [j]):
            r = balldontlie.lados({"casa_time": "Los Angeles Clippers", "fora_time": "Los Angeles Lakers", "inicio": z(NOITE)}, NOITE + timedelta(hours=3))
        self.assertEqual((r["home"]["score"], r["away"]["score"]), (112, 100))


class Desfalques(unittest.TestCase):
    def setUp(self):
        balldontlie._LESOES.clear()
        self.addCleanup(balldontlie._LESOES.clear)

    def test_formato_que_a_analise_le(self):
        x = lambda i, a, b, s, v=None: {"player": {"first_name": a, "last_name": b, "team_id": i}, "status": s, "return_date": v}
        pags = [{"data": [x(28, "RJ", "Barrett", "Out", "Jan 9"), x(8, "Jamal", "Murray", "Day-To-Day")], "meta": {"next_cursor": 5}}, {"data": [x(14, "LeBron", "James", "Out")], "meta": {}}]
        with mock.patch.object(balldontlie, "_direto", side_effect=pags) as d:
            ls = balldontlie.desfalques(("Toronto Raptors", "Denver Nuggets"))
            self.assertEqual(balldontlie.desfalques(("Los Angeles Lakers", "Los Angeles Clippers")), ["Los Angeles Lakers: LeBron James - Out"])
        self.assertEqual(d.call_count, 2)                                          # a liga inteira uma vez só
        self.assertEqual(ls, ["Toronto Raptors: RJ Barrett - Out (volta prevista: Jan 9)", "Denver Nuggets: Jamal Murray - Day-To-Day"])
        ia = [{"time": "Toronto Raptors", "jogador": "RJ Barrett"}, {"time": "Denver Nuggets", "jogador": "Jamal Murray"}, {"time": "Denver Nuggets", "jogador": "Inventado"}]
        self.assertEqual(analista.conferir_desfalques(ia, ls, True), {"Toronto Raptors": ["RJ Barrett"]})

    def test_falha_volta_para_a_espn(self):
        for r in (None, {"data": []}, {"data": None}):
            with mock.patch.object(balldontlie, "_direto", return_value=r):
                self.assertIsNone(balldontlie.desfalques(("Toronto Raptors", "Denver Nuggets")))

    def test_lideres_da_base(self):
        with mock.patch.object(base_stats, "_ler", lambda a, p: {"LA Clippers": {"lideres": "X (20 pontos)"}, "Los Angeles Lakers": {"lideres": "Y (30 pontos)"}}):
            self.assertEqual(base_stats.lideres({"casa_time": "Los Angeles Clippers", "fora_time": "Los Angeles Lakers"}), ["Los Angeles Clippers: X (20 pontos)", "Los Angeles Lakers: Y (30 pontos)"])


if __name__ == "__main__":
    unittest.main()
