"""PropLine como fonte principal do basquete, com a The Odds API só para cobrir buraco (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import os
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

import nba_pre
import propline as p
import teste_nba_creditos as base

NBA, EL = "basketball_nba", "basketball_euroleague"
C, F = base.C, base.F
z = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
AG = datetime(2027, 1, 5, 23, 0, tzinfo=timezone.utc)


def mk(merc, linha, a, b, idade=10, tipo="main", agora=AG, **x):
    nomes = (("Over", None), ("Under", None)) if merc == "totals" else ((C, "home"), (F, "away"))
    pts = (linha, linha if merc == "totals" else -linha)
    return {"key": merc, "last_update": z(agora - timedelta(seconds=idade)), "period": None, "suspended_at": None, "team": None, "line_type": tipo,
            "outcomes": [{"name": n, "side": s, "point": q, "price": o} for (n, s), q, o in zip(nomes, pts, (a, b))], **x}


def ev(casas, inicio=AG, i="77"):
    return {"id": i, "home_team": C, "away_team": F, "commence_time": z(inicio), "bookmakers": [{"key": k, "markets": m} for k, m in casas.items()]}


class Converter(unittest.TestCase):
    def ler(self, *ms, sk=NBA, idade=60):
        return p.converter([ev({"unibet": list(ms)})], sk, "unibet", AG, idade).get("77", {})

    def test_total_de_um_time_nao_vira_total_do_jogo(self):
        self.assertEqual(list(self.ler(mk("totals", 224.5, -110, -110), mk("totals", 112.5, 120, -150))["totals"]), [224.5])
        self.assertEqual(self.ler(mk("totals", 82.5, -110, -110), sk=EL), {})

    def test_vale_o_preco_mais_novo_da_linha(self):
        j = self.ler(mk("spreads", -10.0, 109, -148, 50, "alternate"), mk("spreads", -10.0, -119, -111, 5), mk("spreads", -10.0, 130, -170, 40, "alternate"))
        self.assertEqual(j["spreads"], {-10.0: {"home": 1.8403, "away": 1.9009}})

    def test_descarta(self):
        for ruim in (mk("totals", 224.5, -110, -110, 61), mk("totals", 224.5, -110, -110, suspended_at="x"), mk("totals", 224.5, -110, -110, period="1h"), mk("totals", 224.5, 150, 150), mk("totals", 224.5, 50, -110)):
            self.assertEqual(self.ler(ruim), {})

    def test_so_basquete(self):
        with self.assertRaises(ValueError):
            p.casas("soccer_epl", "totals", 60)


class ComChave(base.Vivo):
    """A mesma NBA ao vivo, agora com a chave da PropLine."""
    def setUp(self):
        super().setUp()
        self.pl, self.preco, self.idade, self.queda = [], (-105, -115), 10, None
        p._COPIA.clear()
        p._EST.update(ate=0.0, resta=None)
        self.addCleanup(lambda: (p._COPIA.clear(), p._EST.update(ate=0.0, resta=None), p.LIGADA.__setitem__(0, False)))

        def abrir(rota, q):
            self.pl.append((rota, q["markets"]))
            if self.queda:
                raise self.queda
            agora = datetime.now(timezone.utc)
            return [ev({"unibet": [mk("totals", 224.5, *self.preco, self.idade, agora=agora), mk("totals", 112.5, 200, -300, 1, agora=agora)]}, agora - timedelta(hours=2))], {"x-daily-remaining": "900"}
        for m in (mock.patch.object(p, "_abrir", abrir), mock.patch.dict(os.environ, {"PROPLINE_KEY": "x"})):
            m.start()
            self.addCleanup(m.stop)

    # os testes herdados valem para a reserva; aqui só os da fonte principal
    test_alerta_com_a_casa = test_tres_leituras_no_maximo = test_sem_credito = test_odd_atrasada_no_fim_nao_segura = test_36_e_39_so_com_a_sobra = test_dois_jogos_um_credito = None
    test_sem_perfil_ou_com_recusa = test_a_euroleague_guarda_a_parte_da_nba = test_nunca_pede_o_que_o_plano_nao_tem = test_recusa_de_um_dado_nao_para_o_placar = None

    def test_sem_preco_sai_a_nossa_conta(self):
        self.idade = self.velha = 300
        for d in (42, 42.4, 42.8, 43.2):
            self.volta(d)
        self.assertEqual((len(self.pl), len(self.pagas), len(self.sem)), (3, 1, 1))   # 3 olhadas grátis, 1 crédito no fim, uma mensagem

    def test_alerta_sem_gastar_credito(self):
        (a, _), = self.volta(42)
        self.assertEqual((a["selecao"], a["casa"], a["odd"], self.pagas), ("Over 224.5", "Unibet", 1.952, []))

    def atraso(self, total_antes, seg=100):
        """Odd de `seg` segundos atrás; o placar daquela hora somava `total_antes`."""
        self.idade = seg
        agora = datetime.now(timezone.utc)
        p._PLACAR[1] = [(agora - timedelta(seconds=seg + 5), 41.5, total_antes // 2, total_antes - total_antes // 2)]
        self.addCleanup(p._PLACAR.clear)
        return self.volta(42)

    def test_odd_atrasada_sincronizada(self):
        (a, msg), = self.atraso(196)                                           # havia valor na hora da odd e ainda há
        self.assertEqual((a["selecao"], a["idade_justa"] in range(98, 104), self.pagas), ("Over 224.5", True, []))
        self.assertIn("Odd de 2 min atrás", "\n".join(t for t, _ in msg))

    def test_odd_atrasada_sem_valor_na_hora_dela(self):
        self.assertEqual(self.atraso(188), [])                                 # a odd é de antes da sequência de cestas: valor falso

    def test_odd_atrasada_sem_placar_da_hora_ou_velha_demais(self):
        self.idade = 100
        self.assertEqual(self.volta(42), [])                                   # não sabe o placar daquela hora
        p._COPIA.clear()
        n = base.n
        n._LIDAS.clear()
        self.assertEqual(self.atraso(196, 200), [])

    def test_buraco_coberto_pelo_credito(self):
        self.idade = 300
        self.assertEqual([self.volta(42), self.volta(42.1)], [[], []])
        self.assertEqual(self.pagas, [])
        (a, _), = self.volta(42.2)
        self.assertEqual((a["odd"], len(self.pagas)), (1.95, 1))

    def test_fora_do_ar_usa_a_reserva_na_hora(self):
        self.queda = urllib.error.HTTPError("x", 429, "não", {}, None)
        self.assertEqual(len(self.volta(42)), 1)
        self.assertEqual((len(self.pl), len(self.pagas), p.ativa()), (1, 1, False))

    def test_cota_no_fim(self):
        with mock.patch.object(p, "_abrir", lambda r, q: ([], {"x-daily-remaining": "20", "ratelimit-reset": "100"})):
            p.casas(NBA, "totals", 60)
        self.assertFalse(p.ativa())


class Pre(base.Pre):
    test_pinnacle_e_casas_do_oddspapi = test_sem_a_pinnacle_nao_gasta_com_as_casas = None

    def setUp(self):
        super().setUp()
        self.resp = [ev({"pinnacle": [mk("totals", 222.5, 100, -118, 100, agora=self.agora)], "unibet": [mk("totals", 222.5, 115, -140, 60, agora=self.agora)], "stoiximan": [mk("totals", 222.5, 105, -130, 1000, agora=self.agora)]}, self.noite)]
        self.rotas = []
        p._COPIA.clear()
        p._EST.update(ate=0.0, resta=None)
        self.addCleanup(lambda: (p._COPIA.clear(), p._EST.update(ate=0.0, resta=None), p.LIGADA.__setitem__(0, False)))
        for m in (mock.patch.object(p, "_agora", lambda: self.agora), mock.patch.object(p, "_abrir", lambda r, q: (self.rotas.append(r), (self.resp, {}))[1]), mock.patch.dict(os.environ, {"PROPLINE_KEY": "x"})):
            m.start()
            self.addCleanup(m.stop)

    def test_uma_consulta_traz_tudo(self):
        nba_pre.MODO[0] = "escalacao"
        (pin, casas), = nba_pre.leitura(NBA).values()
        self.assertEqual((pin["casa"], pin["totals"][222.5]["over"]), (C, 2.0))
        self.assertEqual({c: x["totals"][222.5]["over"] for c, x in casas.items()}, {"Unibet": 2.15})   # a Betano parada há 16 min ficou fora
        self.assertEqual((self.rotas, self.papi), ([f"{NBA}/odds"], []))

    def test_sem_os_jogos_usa_o_oddspapi(self):
        self.resp, nba_pre.MODO[0] = [], "escalacao"
        self.assertEqual(len(nba_pre.leitura(NBA)), 1)
        self.assertIn("pinnacle", self.papi)

    def test_euroleague(self):
        self.assertEqual([e["id"] for e in nba_pre.agenda(EL)], [77])
        nba_pre.MODO[0] = "busca"
        with mock.patch.object(p, "PISO", {}):
            self.assertEqual(list(nba_pre.leitura(EL)), [77])
        self.assertEqual(self.papi, [])


if __name__ == "__main__":
    unittest.main()
