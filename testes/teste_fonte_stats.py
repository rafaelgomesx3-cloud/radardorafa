"""SportsAPI primeiro, stats da Unibet para conferir, ESPN em último caso (27/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
import urllib.error
from unittest import mock

import aovivo
import canto_limite
import coletor
import fonte_stats as fs
import sportsapi

CFG = dict(json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), stats_fonte="sportsapi")
E = {"event": {"id": 7, "homeName": "Casa", "awayName": "Fora", "start": "2027-01-05T14:00:00Z"}}
ESPN = {"chutes_c": 5.0, "chutes_f": 4.0, "gol_c": 2.0, "gol_f": 2.0, "posse_c": 50.0, "posse_f": 50.0}


def det(ch=(5, 4), gol=(2, 2), cantos=(3, 1), gols=1, verm=0):
    n = lambda k, v: {"key": k, "home": str(v[0]), "away": str(v[1])}
    return {"statistics": [n("total_shots", ch), n("shots_on_target", gol), n("corners", cantos), {"key": "possession", "home": "49%", "away": "51%"}, {"key": "crosses", "home": "3/13 (23%)", "away": "4/19 (21%)"}],
            "incidents": [{"type": "goal"}] * gols + [{"type": "red_card"}] * verm}


class Agora:
    """Executor que roda na hora: a leitura pedida nesta volta chega na volta seguinte, como na vida real."""
    @staticmethod
    def submit(f, *a):
        r = f(*a)
        return mock.Mock(done=lambda: True, result=lambda: r)


class Fonte(unittest.TestCase):
    def setUp(self):
        self.t, self.resp, self.espn, self.corr = 1000.0, det(), [], []
        self.esp = dict(ESPN)
        fs.JOGOS.clear(), fs._DIAS.clear(), fs._CONTA.update(dia=None, n=0), canto_limite.NARRACAO.clear()
        sportsapi.ACABOU[0] = False
        sportsapi._EST.update(seguidas=0, nivel=0, ate=0.0, desde=-1e9)
        for a, n, v in ((fs, "_EXEC", Agora), (sportsapi, "chave", lambda: "x"), (sportsapi, "achar", lambda *a: "id1"), (coletor, "_SAUDE", {}),
                        (sportsapi, "_abrir", self.abrir), (fs.time, "monotonic", lambda: self.t)):
            p = mock.patch.object(a, n, v)
            p.start()
            self.addCleanup(p.stop)

    def abrir(self, rota):
        if isinstance(self.resp, int):
            raise urllib.error.HTTPError(rota, self.resp, "x", {}, None)
        return self.resp

    def ficha(self):
        self.espn.append(self.t)
        return self.esp

    def volta(self, minuto=60, uni=None, passo=30, parado=False):
        self.t += passo
        return fs.ler(CFG, E, minuto, uni or {"cantos_c": 3, "cantos_f": 1, "gols": 1, "dif": 1, "verm": 0}, self.ficha, parado)

    def alerta(self, **k):
        p = dict({"esporte": "Futebol", "evento_id": "k7", "tipo": "Gols", "mercado": "totals", "selecao": "Over 2.5"}, **k)
        return fs.confirmar(CFG, [(p, ["m"])], lambda i, e: self.corr.append((i, e)))

    def test_botao_desligado_volta_a_espn(self):
        real = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(real["stats_fonte"], "sportsapi")   # ligada em 27/12/2026 a pedido do usuário
        real["stats_fonte"] = "espn"
        self.assertFalse(fs.ligado(real))
        al = [({"esporte": "Futebol"}, [])]
        self.assertEqual(fs.confirmar(real, al, None), (al, []))
        with mock.patch.object(sportsapi, "chave", lambda: ""):
            self.assertFalse(fs.ligado(CFG))                               # sem chave: ESPN como antes

    def test_intervalo_nao_consulta_a_toa(self):
        rotas = []
        with mock.patch.object(sportsapi, "_abrir", lambda r: rotas.append(r) or self.resp):
            for _ in range(4):
                self.volta(44)
            antes = len(rotas)
            for _ in range(30):                                           # 15 min de intervalo
                self.assertEqual(self.volta(45, parado=True)["chutes_c"], 5)
            meio = len(rotas) - antes
            self.assertLessEqual(meio, 6)                                 # antes: 30
            self.assertIsNotNone(self.volta(46))
            self.volta(46)
            self.assertGreaterEqual(len(rotas) - antes - meio, 1)         # o 2º tempo volta ao ritmo normal
        self.assertEqual(self.espn, [])

    def test_acrescimo_do_1o_tempo_segue_lendo(self):
        rotas = []
        with mock.patch.object(sportsapi, "_abrir", lambda r: rotas.append(r) or self.resp):
            for _ in range(10):
                self.volta(45)                                            # relógio andando: a placa sai aqui
        self.assertGreaterEqual(len(rotas), 9)

    def test_jogo_normal_nao_chama_a_espn(self):
        self.assertIsNone(self.volta())
        for _ in range(60):
            r = self.volta()
        self.assertEqual((r["chutes_c"], r["gol_f"], r["posse_f"], r["cruz_f"], "cantos_c" in r), (5, 2, 51, 19, False))
        self.assertEqual((self.espn, len(self.alerta()[0])), ([], 1))

    def test_vazia_usa_a_ultima_boa(self):
        self.volta(), self.volta()
        self.resp = {"statistics": []}
        self.volta()
        self.assertEqual([self.volta()["chutes_c"] for _ in range(3)], [5, 5, 5])
        self.assertEqual(self.espn, [])

    def test_voltou_atras(self):
        self.volta(), self.volta()
        self.resp = det(gol=(1, 1))
        self.volta()                                                       # pede a leitura menor, que chega na volta seguinte
        self.resp = det()
        self.assertEqual(self.volta()["gol_c"], 2)                         # 1ª leitura menor: mantém a anterior
        self.volta(), self.volta()
        self.assertEqual((len(self.alerta()[0]), self.espn), (1, []))      # voltou ao normal: sem dúvida e sem ESPN
        self.resp = det(gol=(0, 2))
        self.volta(), self.volta(), self.volta()
        self.assertEqual(self.espn, [])                                    # dúvida sem aposta: ninguém consulta a ESPN
        sai, seg = self.alerta()
        self.assertEqual((sai, len(seg), len(self.espn), self.corr[0][0]), ([], 1, 1, "7"))   # a ESPN diz 2, ela dizia 0: segura e corrige

    def test_espn_confirma(self):
        self.volta(), self.volta()
        self.resp = det(gol=(1, 2))
        self.volta(), self.volta(), self.volta()
        sai, seg = self.alerta()
        self.assertEqual((sai[0][0]["stats_conferidas"], seg, len(self.espn)), ("ESPN", [], 1))
        self.alerta(), self.alerta()
        self.assertEqual(len(self.espn), 1)                                # dúvida tirada: não pergunta de novo

    def test_sem_resposta_da_espn_segura(self):
        self.volta(), self.volta()
        self.resp, self.esp = det(gol=(1, 2)), None
        self.volta(), self.volta(), self.volta()
        self.assertEqual([len(x) for x in self.alerta()], [0, 1])
        self.assertEqual([len(x) for x in self.alerta(tipo="Canto limite")], [1, 0])   # não usa chutes
        self.assertEqual([len(x) for x in self.alerta(esporte="Basquete")], [1, 0])

    def test_teto_de_duvidas(self):
        self.volta(), self.volta()
        self.resp, self.esp = det(gol=(1, 2)), None
        self.volta(), self.volta(), self.volta()
        for _ in range(30):
            self.t += 130
            fs.JOGOS["7"]["duvida"] = self.t
            self.alerta()
        self.assertEqual(len(self.espn), 4)

    def test_atraso_curto_nao_e_duvida(self):
        uni = {"cantos_c": 4, "cantos_f": 1, "gols": 1, "dif": 1, "verm": 0}
        for _ in range(4):
            self.volta(uni=uni)
        self.assertLess(fs.JOGOS["7"]["duvida"], 0)
        for _ in range(5):
            self.volta(uni=uni)
        self.assertGreater(fs.JOGOS["7"]["duvida"], 0)                     # mais de 150 s atrás da Unibet
        self.assertEqual(self.espn, [])

    def test_fora_do_ar_ritmo_lento(self):
        self.resp = 429
        self.volta()
        self.assertTrue(sportsapi.em_descanso())
        r = [self.volta() for _ in range(18)]                              # 9 minutos, uma volta a cada 30 s
        self.assertEqual(r[-1]["chutes_c"], 5)
        self.assertEqual(len(self.espn), 7)                                # a cada 90 s, não a cada volta
        self.assertEqual(coletor._SAUDE["SportsAPI"]["recusas"], 1)

    def test_tres_recusas_e_assinatura(self):
        self.resp = 403
        self.volta(), self.volta()
        self.assertFalse(sportsapi.em_descanso())
        self.volta()
        self.assertTrue(sportsapi.em_descanso())
        sportsapi._EST.update(ate=0.0)
        self.resp = 402
        self.volta()
        self.assertFalse(fs.ligado(CFG))                                   # venceu: a ESPN volta a ser a fonte

    def foto(self, minuto, odd, per="SECOND_HALF", **k):
        v = dict({"id": 7, "jogo": "Casa x Fora", "liga": "Premier League", "inicio": "x", "per": per, "min": minuto, "corre": True,
                  "placar": [1, 0], "cantos": [5, 3], "verm": [0, 0]}, **k)
        campo = "escanteios" if per == "SECOND_HALF" else "escanteios_1t"
        return v, {campo: {8.5: {"Over": odd}}} if odd else {}

    def test_canto_limite_so_pergunta_se_a_odd_pode_pagar(self):
        self.volta(minuto=80)
        for m in range(80, 90):                                            # odd baixa, linha fechada, expulsão, goleada, jogo parado
            for f in (self.foto(m, 1.4), self.foto(m, None), self.foto(m, 1.8, verm=[1, 0]), self.foto(m, 1.8, placar=[3, 0]), self.foto(m, 1.8, corre=False)):
                self.t += 60
                fs.paradas(CFG, [f], [])
        self.assertEqual(self.espn, [])
        fs.paradas(CFG, [self.foto(86, 1.8)], [])
        self.assertEqual(len(self.espn), 1)                                # pode pagar: lê na hora
        self.t += 20
        fs.paradas(CFG, [self.foto(86, 1.8)], [])
        self.assertEqual(len(self.espn), 1)                                # leitura fresca: não repete

    def test_canto_limite_liga_sem_narracao_nao_insiste(self):
        self.volta(minuto=80)
        for m in (84, 85, 86, 87):
            self.t += 65
            fs.paradas(CFG, [self.foto(m, 1.9)], [])
        self.assertEqual(len(self.espn), 1)

    def test_canto_limite_ja_entrou_ou_ja_tem_placa(self):
        self.volta(minuto=80)
        fs.paradas(CFG, [self.foto(86, 1.8)], [{"evento_id": "k7", "tempo": "FT", "boa": True}])
        canto_limite.NARRACAO[7] = {"lances": [], "placa": {"FT": (5, self.t)}}
        fs.paradas(CFG, [self.foto(90, 1.8)], [])
        self.assertEqual(self.espn, [])

    def test_nunca_deixa_de_perguntar_onde_entraria(self):
        """Todo caso que avaliar() aceitaria com alguma narração precisa passar em pode_pagar()."""
        entrou = 0
        for t, per in (("1T", "FIRST_HALF"), ("FT", "SECOND_HALF")):
            for mi in canto_limite.BASE[t]:
                for odd in [1.5 + i / 20 for i in range(42)]:
                    for mom in (None, {"chutes_c": 0, "chutes_f": 9, "cantos_c": 0, "cantos_f": 3}):
                        v, K = self.foto(mi - 1, odd, per)
                        canto_limite.NARRACAO.clear()
                        pode = canto_limite.pode_pagar(CFG, v, K, [])
                        for acr in ((12, "previsto"), (5, "previsto"), None):
                            with mock.patch.object(canto_limite, "acrescimo", lambda *a: acr), mock.patch.object(canto_limite, "estimado", lambda *a: None):
                                if canto_limite.avaliar(CFG, dict(v, fav=("c", .7)), K, mom, []):
                                    entrou += 1
                                    self.assertTrue(pode, (t, mi, odd, acr))
        self.assertGreater(entrou, 300)

    def test_rodar_le_antes_de_decidir(self):
        self.volta(minuto=80)
        with mock.patch.object(canto_limite, "ler", lambda: []), mock.patch.object(canto_limite, "avaliar", lambda *a: self.assertEqual(len(self.espn), 1)):
            canto_limite.rodar(CFG, [self.foto(86, 1.8)], lambda i: None)
        self.assertEqual(len(self.espn), 1)
        with mock.patch.object(canto_limite, "ler", lambda: []), mock.patch.object(canto_limite, "avaliar", lambda *a: None):
            self.t += 300
            canto_limite.rodar(dict(CFG, stats_fonte="espn"), [self.foto(86, 1.8)], lambda i: None)
        self.assertEqual(len(self.espn), 1)                                # botão desligado: como antes

    def com_placa(self, soma=None, narr=()):
        return dict(det(), info={"playTime": {"announcedAddedTime": f"{soma:02d}:00"} if soma is not None else {}},
                    commentary=[{"chapter": c, "minute": "46'", "content": f"Fourth official has announced {n} minutes of added time."} for c, n in narr])

    def placas(self):
        return {t: x[0] for t, x in canto_limite.NARRACAO.get(7, {}).get("placa", {}).items()}

    def test_placa_somada(self):
        self.resp = self.com_placa()
        self.volta(minuto=44), self.volta(minuto=44)
        self.assertEqual(self.placas(), {})
        self.resp = self.com_placa(2)
        self.volta(minuto=45), self.volta(minuto=45)
        self.assertEqual(self.placas(), {"1T": 2})
        for m in (60, 79, 88, 89, 90, 90):
            self.volta(minuto=m)
        self.assertEqual(self.placas(), {"1T": 2})                         # a soma ainda é só a do 1º tempo: não há placa do fim
        self.resp = self.com_placa(7)
        self.volta(minuto=90), self.volta(minuto=90)
        self.assertEqual(self.placas(), {"1T": 2, "FT": 5})

    def test_placa_sem_o_primeiro_tempo(self):
        self.resp = self.com_placa(7)
        self.volta(minuto=90), self.volta(minuto=90)
        self.assertEqual(self.placas(), {})                                # não sabe separar: não adivinha
        self.resp = self.com_placa(7, [(2, 5)])
        self.volta(minuto=90), self.volta(minuto=90)
        self.assertEqual(self.placas(), {"FT": 5})                         # a narração diz de que tempo é

    def test_placa_da_espn_nao_e_trocada(self):
        canto_limite.NARRACAO[7] = {"lances": [], "placa": {"FT": (4, 1.0)}}
        self.resp = self.com_placa(9, [(1, 1), (2, 8)])
        self.volta(minuto=90), self.volta(minuto=90)
        self.assertEqual(self.placas(), {"FT": 4})

    def test_placa_mesmo_sem_estatistica(self):
        self.resp = dict(self.com_placa(3), statistics=[])
        self.volta(minuto=45), self.volta(minuto=45)
        self.assertEqual(self.placas(), {"1T": 3})

    def test_placa_que_nao_chega_pergunta_a_espn(self):
        self.volta(minuto=89)
        fs.paradas(CFG, [self.foto(90, 1.4)], [])
        self.assertEqual(self.espn, [])
        fs.paradas(CFG, [self.foto(90, 1.9)], [])
        self.assertEqual(len(self.espn), 1)

    def test_monitor(self):
        e = dict(E, liveData={"score": {"home": "1", "away": "0"}, "statistics": {"football": {"home": {"corners": 6}, "away": {"corners": 1}}}})
        with mock.patch.object(aovivo, "HIST", {}), mock.patch.object(aovivo, "CFG_SOMBRA", CFG), mock.patch.object(aovivo, "_espn_stats", lambda *a: self.ficha()):
            for m in (60, 61, 62):
                self.t += 60
                aovivo.registrar_momento(e, "Premier League", m)
            self.assertEqual((aovivo.HIST[7][-1][1]["chutes_c"], aovivo.HIST[7][-1][1]["cantos_c"], self.espn), (5, 6, []))   # cantos: os da Unibet
            aovivo.corrigir_stats("7", dict(ESPN, chutes_c=3.0))
            self.assertEqual([s.get("chutes_c") for _, s in aovivo.HIST[7]], [None, 3, 3])
        with mock.patch.object(aovivo, "HIST", {}), mock.patch.object(aovivo, "CFG_SOMBRA", {}), mock.patch.object(aovivo, "_espn_stats", lambda *a: self.ficha()), \
                mock.patch.object(aovivo.sombra_espn, "futebol", lambda *a: None):
            aovivo.registrar_momento(e, "Premier League", 60)
            self.assertEqual((aovivo.HIST[7][-1][1]["chutes_c"], len(self.espn)), (5, 1))   # botão desligado: como antes


class Achar(unittest.TestCase):
    def test_nomes_e_horario(self):
        ms = [{"id": "a", "homeTeam": {"name": "Heart of Midlothian"}, "awayTeam": {"name": "Hibernian"}, "startTime": 1798372800000},
              {"id": "b", "homeTeam": {"name": "Heart of Midlothian"}, "awayTeam": {"name": "Hibernian"}, "startTime": 1798272800000}]
        with mock.patch.object(sportsapi, "pegar", lambda r: {"matches": ms}):
            self.assertEqual(sportsapi.achar("Hearts", "Hibernian", "2026-12-27T12:00:00Z"), "a")
            self.assertIsNone(sportsapi.achar("Celtic", "Rangers", "2026-12-27T12:00:00Z"))


if __name__ == "__main__":
    unittest.main()
