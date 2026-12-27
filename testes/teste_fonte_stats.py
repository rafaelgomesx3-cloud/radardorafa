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

    def volta(self, minuto=60, uni=None, passo=30):
        self.t += passo
        return fs.ler(CFG, E, minuto, uni or {"cantos_c": 3, "cantos_f": 1, "gols": 1, "dif": 1, "verm": 0}, self.ficha)

    def alerta(self, **k):
        p = dict({"esporte": "Futebol", "evento_id": "k7", "tipo": "Gols", "mercado": "totals", "selecao": "Over 2.5"}, **k)
        return fs.confirmar(CFG, [(p, ["m"])], lambda i, e: self.corr.append((i, e)))

    def test_desligado_por_padrao(self):
        real = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(real["stats_fonte"], "espn")
        self.assertFalse(fs.ligado(real))
        al = [({"esporte": "Futebol"}, [])]
        self.assertEqual(fs.confirmar(real, al, None), (al, []))
        with mock.patch.object(sportsapi, "chave", lambda: ""):
            self.assertFalse(fs.ligado(CFG))                               # sem chave: ESPN como antes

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

    def test_canto_limite_tem_narracao(self):
        self.volta(minuto=20)
        for m in range(20, 98):
            self.volta(minuto=m), self.volta(minuto=m)
        self.assertLessEqual(len(self.espn), 25)
        self.assertGreaterEqual(len(self.espn), 8)
        antes = len(self.espn)
        canto_limite.NARRACAO[7] = {"placa": {"FT": (5, 0)}}
        for _ in range(10):
            self.volta(minuto=90)
        self.assertEqual(len(self.espn), antes)                            # placa vista: não lê mais
        canto_limite.NARRACAO.clear()
        for _ in range(10):
            self.volta(minuto=90, uni={"cantos_c": 3, "cantos_f": 1, "gols": 1, "dif": 1, "verm": 1})
        self.assertEqual(len(self.espn), antes)                            # com expulsão o canto limite não entra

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
        self.volta(minuto=89), self.volta(minuto=89), self.volta(minuto=89)
        antes = len(self.espn)
        for m in (90, 90, 91, 91):
            self.volta(minuto=m)
        self.assertEqual(len(self.espn), antes)
        for m in (92, 92, 93, 93):
            self.volta(minuto=m)
        self.assertIn(len(self.espn) - antes, (1, 2))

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
