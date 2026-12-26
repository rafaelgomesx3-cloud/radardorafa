"""Proteção contra bloqueio da ESPN (espn.py): cópia, ritmo, descanso, contagem, aviso e limite do PC."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import analista
import base_stats
import coletor
import espn

B = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"


def ficha(fim):
    return json.dumps({"header": {"competitions": [{"status": {"type": {"completed": fim}}}]}}).encode()


class Espn(unittest.TestCase):
    def setUp(self):
        self.t, self.pedidas, self.erro, self.corpo, self.cab, self.dormiu = 1000.0, [], None, b"{}", {}, []
        est = {"seguidas": 0, "nivel": 0, "ate": 0.0, "proxima": 0.0, "avisado": False}
        for alvo, nome, v in ((espn, "_COPIA", {}), (espn, "_EST", est), (espn, "_DEPOIS", {}), (espn, "FALHAS", [0]), (espn, "PC", [False]),
                              (coletor, "_SAUDE", {}), (analista, "_abrir", self.abrir), (espn.time, "monotonic", lambda: self.t),
                              (espn.time, "sleep", self.dormir)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def dormir(self, s):
        self.dormiu.append(s)
        self.t += s

    def abrir(self, url, timeout=25, headers=None):
        self.pedidas.append(url)
        if self.erro:
            raise urllib.error.HTTPError(url, self.erro, "", self.cab, None)
        return self.corpo

    def pedir(self, *urls):
        erros = []
        for u in urls:
            try:
                analista._get(B + u)
            except Exception as e:
                erros.append(type(e).__name__)
            self.t += 1
        return erros

    def test_liquidacao_pede_uma_vez_por_jogo(self):
        for _ in range(40):  # 40 apostas anotadas no mesmo jogo
            analista._get(B + "scoreboard?dates=20261226")
            analista._get(B + "summary?event=1")
        self.assertEqual(len(self.pedidas), 2)
        self.assertEqual((coletor._SAUDE["ESPN"]["ok"], coletor._SAUDE["ESPN"]["repetidas"]), (2, 78))

    def test_jogo_rolando_e_relido_e_jogo_encerrado_nao(self):
        for fim, vezes in ((False, 2), (True, 1)):
            self.pedidas.clear()
            espn._COPIA.clear()
            self.corpo = ficha(fim)
            analista._get(B + "summary?event=1")
            self.t += 25
            analista._get(B + "summary?event=1")
            self.assertEqual(len(self.pedidas), vezes)

    def test_outros_sites_passam_direto(self):
        self.assertFalse(espn.eh("https://news.google.com/rss?q=espn.com/x"))
        for _ in range(2):
            analista._get("https://api-live.euroleague.net/v2/x")
        self.assertEqual(len(self.pedidas), 2)
        self.assertNotIn("ESPN", coletor._SAUDE)

    def test_ritmo(self):
        for i in range(5):
            analista._get(B + f"summary?event={i}")
        self.assertAlmostEqual(sum(self.dormiu), 0.4)

    def test_tres_recusas_param_tudo_e_uma_consulta_decide_a_volta(self):
        self.erro = 403
        erros = self.pedir(*[f"summary?event={i}" for i in range(50)])
        self.assertEqual((len(self.pedidas), erros.count("EmDescanso")), (3, 47))
        self.assertTrue(espn.falhando())
        self.t += 600
        self.pedir("summary?event=90", "summary?event=91")  # segue recusando: 1 consulta e descanso dobrado
        self.assertEqual(len(self.pedidas), 4)
        self.t += 700
        self.assertTrue(espn.em_descanso())
        self.t += 600
        self.erro = None
        self.assertEqual(self.pedir("summary?event=92"), [])
        self.assertFalse(espn.falhando())
        c = coletor._SAUDE["ESPN"]
        self.assertEqual((c["bloqueios"], round(c["min_bloqueio"])), (1, 32))
        self.assertEqual((c["ok"], c["recusas"], c["quais"]), (1, 4, {"ficha do jogo (HTTP 403)": 4}))

    def test_excesso_para_na_hora_e_respeita_o_prazo(self):
        self.erro, self.cab = 429, {"Retry-After": "7200"}
        self.pedir("summary?event=1", "summary?event=2")
        self.assertEqual(len(self.pedidas), 1)
        self.t += 7000
        self.assertTrue(espn.em_descanso())

    def test_erro_comum_nao_liga_o_descanso(self):
        self.erro = 500
        self.pedir(*[f"summary?event={i}" for i in range(6)])
        self.assertEqual((len(self.pedidas), espn.falhando(), coletor._SAUDE["ESPN"]["falhas"]), (6, False, 6))

    def test_jogo_nao_achado_por_falha_e_procurado_de_novo(self):
        g, a = {}, {"sport_key": "basketball_nba", "inicio": "2026-12-26T22:00:00Z", "casa_time": "Utah Jazz", "fora_time": "Indiana Pacers"}
        achar = lambda: espn.achar(g, 7, lambda: analista.espn_evento(a)[1])
        self.erro = 500
        self.assertIsNone(achar())
        n = len(self.pedidas)
        self.assertIsNone(achar())
        self.assertEqual((g, len(self.pedidas)), ({}, n))  # não insiste antes de 5 min
        self.t, self.erro = self.t + 301, None
        self.corpo = json.dumps({"events": [{"id": "55", "date": a["inicio"], "competitions": [{"competitors": [
            {"team": {"displayName": "Utah Jazz"}}, {"team": {"displayName": "Indiana Pacers"}}]}]}]}).encode()
        self.assertEqual((achar(), g), ("55", {7: "55"}))

    def test_jogo_que_a_espn_nao_tem_fica_guardado(self):
        g = {}
        self.assertEqual(espn.achar(g, 1, lambda: ("x", None), (None, None)), ("x", None))
        self.assertIn(1, g)

    def test_aviso_uma_vez_e_outro_na_volta(self):
        av = []
        espn.avisar(lambda *a: av.append(a[0]))
        self.erro = 429
        self.pedir("summary?event=1")
        self.t += 900  # o descanso já acabou, mas ninguém confirmou a volta
        for _ in range(3):
            espn.avisar(lambda *a: av.append(a[0]))
        self.erro = None
        self.pedir("summary?event=2")
        for _ in range(2):
            espn.avisar(lambda *a: av.append(a[0]))
        self.assertEqual(av, ["ESPN recusou o robô", "ESPN voltou a responder"])

    def test_relatorio_mostra_o_bloqueio(self):
        import relatorio
        c = {"ok": 900, "recusas": 4, "falhas": 0, "poupadas": 50, "repetidas": 700, "bloqueios": 1, "min_bloqueio": 32.4, "quais": {"tabela (HTTP 403)": 4}}
        with mock.patch.object(relatorio, "_ler", lambda n: {"2026-12-27": {"ESPN": c}} if "aovivo" in n else {}):
            t = "\n".join(x for x, _ in relatorio.risco_bloqueio())
        for x in ("ESPN 27/12", "900 aceitas", "bloqueio: 4", "700 evitadas pela cópia", "1x, 32 min"):
            self.assertIn(x, t)

    def test_base_de_stats_nao_insiste_na_recusa(self):
        self.erro = 403
        with self.assertRaises(urllib.error.HTTPError):
            base_stats._baixar(B + "summary?event=1")
        self.assertEqual(len(self.pedidas), 1)

    def test_tarefas_juntas_pedem_uma_vez(self):
        ts = [threading.Thread(target=analista._get, args=(B + "scoreboard?dates=20261226",)) for _ in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.pedidas), 1)

    def test_pc_para_na_primeira_recusa_e_tem_limite_por_dia(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(espn, "ARQ_PC", Path(d) / "x.json"), mock.patch.object(espn, "PC", [True]), \
                mock.patch.object(espn, "LIMITE_PC", 5):
            self.assertEqual(self.pedir(*[f"summary?event={i}" for i in range(8)]).count("EmDescanso"), 3)
            espn.ARQ_PC.unlink()
            self.erro = 403
            self.pedir("summary?event=20")
            espn._EST.update(ate=0.0)  # outro programa aberto depois: o descanso vale pelo arquivo
            n = len(self.pedidas)
            self.assertEqual(self.pedir("summary?event=21"), ["EmDescanso"])
            self.assertEqual(len(self.pedidas), n)


if __name__ == "__main__":
    unittest.main()
