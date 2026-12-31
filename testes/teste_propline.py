"""PropLine como fonte principal do basquete, com a The Odds API só para cobrir buraco (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import gzip
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import balldontlie
import fontes
import nba_pre
import propline as p
import teste_nba_creditos as base

NBA, EL = "basketball_nba", "basketball_euroleague"
C, F, CFG = base.C, base.F, base.CFG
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

    def test_casa_parou_de_oferecer(self):
        def visto(seg):
            m = mk("totals", 224.5, -110, -110, 10)
            m["outcomes"][1]["last_seen_at"] = (AG - timedelta(seconds=seg)).isoformat()
            return self.ler(m)
        self.assertEqual((list(visto(10)["totals"]), list(visto(9)["totals"]), visto(45)), ([224.5], [224.5], {}))

    def test_so_basquete(self):
        with self.assertRaises(ValueError):
            p.casas("soccer_epl", "totals", 60)


class Resposta(unittest.TestCase):
    def abrir(self, corpo, cab):
        r = mock.MagicMock()
        r.__enter__.return_value = r
        r.read.return_value, r.headers = corpo, cab
        with mock.patch.object(p.urllib.request, "urlopen", return_value=r) as u:
            out = p._abrir("x", {})[0]
        self.assertEqual(u.call_args[0][0].get_header("Accept-encoding"), "gzip")
        return out

    def test_comprimida_ou_nao(self):
        d = [{"a": "ção"}]
        self.assertEqual(self.abrir(gzip.compress(json.dumps(d).encode()), {"Content-Encoding": "gzip"}), d)
        self.assertEqual(self.abrir(json.dumps(d).encode(), {}), d)


class Sombra(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pasta, self.pedidas = t.name, []
        limpa = lambda: (p._COPIA.clear(), p._ANOTADA.clear(), p._EST.update(ate=0.0, resta=None), p.LIGADA.__setitem__(0, False), p.ANOTA.__setitem__(0, False), p._VOLTAM.__setitem__(0, 0.0))
        limpa()
        self.addCleanup(limpa)
        resp = [ev({"unibet": [mk("totals", 224.5, -110, -110, 80)], "betrivers": [mk("totals", 224.5, -115, -105, 20), mk("totals", 226.5, -110, -110, 20)], "draftkings": [mk("totals", 228.5, -110, -110, 1)]})]
        for m in (mock.patch.object(p, "_agora", lambda: AG), mock.patch.object(p, "_abrir", lambda r, q: (self.pedidas.append(q["bookmakers"]), (resp, {}))[1]), mock.patch.dict(os.environ, {"PROPLINE_KEY": "x", "LINHAS_PASTA": self.pasta})):
            m.start()
            self.addCleanup(m.stop)
        p.LIGADA[0] = True

    def test_anota_sem_mexer_no_alerta(self):
        antes = p.casas(NBA, "spreads,totals", 90)
        self.assertEqual(list(Path(self.pasta).rglob("*.jsonl")), [])
        p._COPIA.clear()
        p.ANOTA[0] = True
        self.assertEqual(p.casas(NBA, "spreads,totals", 90), antes)                 # os alertas veem as mesmas casas
        p.casas(NBA, "spreads,totals", 90)
        self.assertEqual((len(self.pedidas), "draftkings" in self.pedidas[0], "draftkings" in self.pedidas[1]), (2, False, True))   # nenhuma consulta a mais
        arq, = (a for a in Path(self.pasta).rglob("*.jsonl") if "fluxo" not in a.parts)
        reg, = map(json.loads, arq.read_text(encoding="utf-8").splitlines())
        c = reg["casas"]
        self.assertEqual((c["unibet"]["totals"]["principal"][3], c["betrivers"]["totals"]["na_unibet"][0::3], c["draftkings"]["totals"]["na_unibet"]), (80, [224.5, 20], None))

    def test_candidatas_a_referencia(self):
        p.ANOTA[0] = p.COM_CANDIDATAS[0] = True
        self.addCleanup(p.COM_CANDIDATAS.__setitem__, 0, False)
        nomes = [n for n, _ in p.casas(NBA, "spreads,totals", 90)]
        self.assertEqual((len(self.pedidas), "pinnacle" in self.pedidas[0], nomes), (1, True, list(p.CASAS.values())))   # mesma consulta; o alerta segue com as mesmas casas

    def test_candidata_com_erro_volta_para_a_lista_de_sempre(self):
        p.ANOTA[0] = p.COM_CANDIDATAS[0] = True
        self.addCleanup(p.COM_CANDIDATAS.__setitem__, 0, False)
        bom = p._abrir

        def abrir(r, q):
            if "pinnacle" in q["bookmakers"]:
                self.pedidas.append(q["bookmakers"])
                raise urllib.error.HTTPError("x", 403, "x", {}, None)
            return bom(r, q)
        with mock.patch.object(p, "_abrir", abrir):
            self.assertTrue(p.casas(NBA, "spreads,totals", 90))            # a mesma volta já tem preço
            p._COPIA.clear()
            self.assertTrue(p.casas(NBA, "spreads,totals", 90) and p.ativa())
            self.assertEqual(["pinnacle" in x for x in self.pedidas], [True, False, False])
            p._VOLTAM[0] = 0.0                                              # passaram os 10 min: elas são pedidas de novo
            p._COPIA.clear()
            p.casas(NBA, "spreads,totals", 90)
            self.assertIn("pinnacle", self.pedidas[3])

    def test_espera_depois_da_falha(self):
        """Servidor lento ou com erro: 20 s. Recusa da chave: 30 min."""
        for erro, seg in ((TimeoutError(), 20), (urllib.error.HTTPError("x", 503, "x", {}, None), 20), (urllib.error.HTTPError("x", 400, "x", {}, None), 60), (urllib.error.HTTPError("x", 429, "x", {}, None), 1800)):
            p._EST["ate"] = 0.0
            with mock.patch.object(p, "_abrir", side_effect=erro):
                self.assertIsNone(p._pegar("x"))
            self.assertAlmostEqual(p._EST["ate"] - p.time.monotonic(), seg, delta=2)

    def test_erro_na_anotacao_nao_derruba(self):
        p.ANOTA[0] = True
        with mock.patch.object(p.linhas_nba, "_principal", side_effect=ValueError):
            self.assertTrue(p.casas(NBA, "spreads,totals", 90))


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
        self.assertEqual((len(self.pl), len(self.pagas), len(self.sem)), (4, 1, 1))   # olha a cada volta de graça, 1 crédito na segunda, uma mensagem

    def test_alerta_sem_gastar_credito(self):
        (a, _), = self.volta(42)
        self.assertEqual((a["selecao"], a["casa"], a["odd"], self.pagas), ("Over 224.5", "Unibet", 1.952, []))

    def atraso(self, total_antes, seg=80):
        """Odd de `seg` segundos atrás; o placar daquela hora somava `total_antes`."""
        self.idade = seg
        agora = datetime.now(timezone.utc)
        p._PLACAR[1] = [(agora - timedelta(seconds=seg + 5), 41.5, total_antes // 2, total_antes - total_antes // 2)]
        self.addCleanup(p._PLACAR.clear)
        return self.volta(42)

    def test_odd_atrasada_sincronizada(self):
        (a, msg), = self.atraso(196)                                           # havia valor na hora da odd e ainda há
        self.assertEqual((a["selecao"], a["idade_justa"] in range(78, 86), self.pagas), ("Over 224.5", True, []))
        self.assertIn("Odd de 8", "\n".join(t for t, _ in msg))

    def test_odd_atrasada_sem_valor_na_hora_dela(self):
        self.assertEqual(self.atraso(188), [])                                 # a odd é de antes da sequência de cestas: valor falso

    def test_odd_atrasada_sem_placar_da_hora_ou_velha_demais(self):
        self.idade = 80
        self.assertEqual(self.volta(42), [])                                   # não sabe o placar daquela hora
        p._COPIA.clear()
        n = base.n
        n._LIDAS.clear()
        self.assertEqual(self.atraso(196, 100), [])

    def test_odd_de_meio_minuto_tambem_confere(self):
        self.assertEqual(self.atraso(188, 40), [])                             # 40 s: antes passava como nova, com valor falso
        self.assertEqual(self.atraso(196, 40)[0][0]["idade_justa"], None)      # com valor nas duas horas sai, e sem o aviso de odd atrasada
        self.av.clear()
        p.CONFERE[0] = 0
        self.addCleanup(p.CONFERE.__setitem__, 0, 15)
        self.assertEqual(len(self.atraso(188, 40)), 1)                         # desligada no config: como era

    def test_pouco_valor_na_hora_da_odd_ja_basta(self):
        cheia = self.atraso(196, 40)[0][0]
        achou = 0
        for total in range(188, 200):                                          # o valor e a mínima são sempre os do placar de agora, não a pior das duas contas
            self.av.clear()
            for x in self.atraso(total, 40):
                achou += 1
                self.assertEqual((x[0]["ev"], x[0]["odd_justa"]), (cheia["ev"], cheia["odd_justa"]))
        self.assertTrue(0 < achou < 12)
        self.assertEqual([p.havia_valor(c, 2.0) for c in (.505, .515, .57, .58)], [False, True, True, False])

    def test_odd_de_meio_minuto_sem_o_placar_da_hora_segue(self):
        self.idade = 40
        with mock.patch.object(p, "placar_em", lambda *a: None):
            self.assertEqual(len(self.volta(42)), 1)                           # sem como conferir, vale a regra de antes: não perde oportunidade

    def reler(self, *leituras):
        """O placar muda entre a leitura da volta e a releitura antes do envio."""
        fila, base_t = list(leituras), [0]

        def ler(dia):
            base_t[0] += 1
            r = fila.pop(0) if len(fila) > 1 else fila[0]
            self.t += 5                                                        # cada leitura já nasce com 5 s: a conferência pede outra
            if isinstance(r, Exception):
                raise r
            return r
        q = []
        with mock.patch.object(balldontlie, "dia_ao_vivo", ler), mock.patch.object(base.aovivo_nba, "quase", lambda av, ch, l, m: q.append(m)), \
                mock.patch.object(fontes, "nba_lida_ha", lambda: 5.0):
            fontes._COPIA.clear()
            al = base.aovivo_nba.checar(self.cfg, self.av, {})
        return al, q, base_t[0]

    def test_rele_o_placar_antes_de_mandar(self):
        a, b, c, d = self.jogo(1, 42), self.jogo(1, 42.4, 102, 98), self.jogo(1, 42.7, 100, 98), self.jogo(1, 42.2, 103, 98)
        # igual; andou no ritmo (segue, com o placar novo); sem cesta (o Over perdeu o valor); cestas rápidas (valor acima de 15%: a odd é que está velha)
        for novo, sai in ((a, "100 x 98"), (b, "102 x 98"), (c, None), (d, None)):
            self.av.clear()
            p._COPIA.clear()
            base.n._LIDAS.clear()
            al, q, n = self.reler([a], [novo])
            self.assertEqual(([x["placar_alerta"] for x, _ in al], len(q), n), ([sai] if sai else [], 0 if sai else 1, 2), sai)
            self.assertEqual("nba|1|credito" in self.av, bool(sai))            # segurada não gasta a vez do jogo
        self.assertEqual(self.pagas, [])

    def test_sem_resposta_na_releitura_segue(self):
        al, q, n = self.reler([self.jogo(1, 42)], None)
        self.assertEqual((len(al), q, n), (1, [], 2))

    def test_placar_guardado_com_a_hora_da_leitura(self):
        p._PLACAR.clear()
        self.addCleanup(p._PLACAR.clear)
        p.anotar(9, 30.0, 70, 68, 25)
        p.anotar(9, 30.0, 70, 68, 25.5)                                        # a mesma leitura usada de novo
        (hora, *resto), = p._PLACAR[9]
        self.assertAlmostEqual((datetime.now(timezone.utc) - hora).total_seconds(), 25, delta=1)
        self.assertEqual(resto, [30.0, 70, 68])

    def dois(self, hcp, preco=(-105, -115), total=(-110, -110)):
        """Casa com total e handicap novos; o mandante era favorito por 6."""
        agora = datetime.now(timezone.utc)
        resp = [ev({"unibet": [mk("totals", 224.5, *total, agora=agora), mk("spreads", hcp, *preco, agora=agora)]}, agora - timedelta(hours=1))]
        for m in (mock.patch.object(p, "_abrir", lambda r, q: (self.pl.append((r, q["markets"])), (resp, {}))[1]), mock.patch.object(base.n, "_pre", lambda e: 6.0)):
            m.start()
            self.addCleanup(m.stop)

    def joga(self, dec, pc, pf):
        self.jogos = [self.jogo(1, dec, pc, pf)]
        fontes._COPIA.clear()
        al = base.aovivo_nba.checar(self.cfg, self.av, {})
        self.t += 60
        return al

    def test_handicap_o_jogo_todo(self):
        self.dois(-4.5, (100, -120))
        self.assertEqual(self.joga(5, 12, 10), [])                             # antes dos 6 min não
        (a, msg), = self.joga(20, 50, 46)
        self.assertEqual((a["mercado"], a["selecao"], a["casa"], a["tipo"], a["minuto"]), ("spreads", f"{C} -4.5", "Unibet", "Handicap", "Q2 4:00"))
        self.assertTrue(.04 <= a["ev"] <= .15)
        self.assertIn("Handicap", msg[1][0])
        self.assertEqual((self.joga(21, 52, 48), self.pagas), ([], []))        # um por jogo, sem crédito
        self.assertEqual({m for _, m in self.pl}, {"spreads,totals"})

    def test_total_segue_a_tabela(self):
        self.cfg["nba_total_ev_cedo"] = 0                                      # aqui só a tabela de minutos; o mínimo de 8% tem teste próprio
        self.dois(-6.5, total=(-105, -115))
        self.av.append("nba|1|hcp")
        (a, _), = self.joga(28, 72, 64)
        self.assertEqual(a["selecao"], "Over 224.5")                           # Over desde os 24
        self.av.remove("nba|1|credito")
        self.assertEqual(self.joga(28, 66, 61), [])                            # Under só desde os 36
        self.cfg["nba_filtro"] = {**CFG["nba_filtro"], "under_desde": 24}
        self.assertEqual(self.joga(28, 66, 61)[0][0]["selecao"], "Under 224.5")

    def test_zebra_ganhando_fica_fora(self):
        self.dois(-3.5, (-115, -105))
        self.cfg["nba_filtro"] = None
        (a, _), = self.joga(20, 46, 50)
        self.assertEqual(a["selecao"], f"{F} +3.5")                            # sem o filtro sairia
        self.cfg["nba_filtro"] = CFG["nba_filtro"]
        self.av.clear()
        self.assertEqual(self.joga(20, 46, 50), [])

    def test_pontos_de_um_time(self):
        self.dois(-2.5, (-110, -110))
        with mock.patch.object(base.aovivo_nba, "_time_sem_preco") as f:
            self.joga(20, 50, 46)
            f.assert_not_called()                                              # só dos 24 aos 44
            self.joga(38, 90, 88)
        of = f.call_args[0][4]
        self.assertEqual((list(of["totals"]), list(of["spreads"]), sorted(of["totals"][224.5])), ([224.5], [-2.5], ["Over", "Under"]))

    def test_linha_de_antes_do_jogo(self):
        ini = datetime.now(timezone.utc) + timedelta(minutes=15)
        resp = [ev({"pinnacle": [mk("spreads", -6.5, -110, -110, agora=datetime.now(timezone.utc))]}, ini)]
        j = {**self.jogo(1, 1), "status_state": "pre", "datetime": z(ini), "period": 0}
        fontes._PRE_LIDA[0] = -1e9
        with mock.patch.object(fontes, "_nba", lambda: [j]), mock.patch.object(p, "_abrir", lambda r, q: (resp, {})), mock.patch.object(base.n.linha_pre, "guardar") as g, mock.patch.object(base.n.linha_pre, "pinnacle", lambda i: None):
            fontes.pre_nba()
            fontes.pre_nba()
        g.assert_called_once()
        self.assertEqual((g.call_args[0][0], list(g.call_args[0][2])), (1, [-6.5]))

    def test_buraco_coberto_pelo_credito(self):
        self.idade = 300
        self.assertEqual(self.volta(42), [])
        self.assertEqual(self.pagas, [])
        (a, _), = self.volta(42.1)
        self.assertEqual((a["odd"], len(self.pagas)), (1.95, 1))

    def test_fora_do_ar_usa_a_reserva_na_hora(self):
        self.queda = urllib.error.HTTPError("x", 429, "não", {}, None)
        self.assertEqual(len(self.volta(42)), 1)
        self.assertEqual((len(self.pl), len(self.pagas), p.ativa()), (1, 1, False))

    def test_cota_no_fim(self):
        with mock.patch.object(p, "_abrir", lambda r, q: ([], {"x-daily-remaining": str(p.RESERVA), "ratelimit-reset": "100"})):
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
