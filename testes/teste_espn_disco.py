"""Cópia da ESPN em disco: mês encerrado (24 h) e médias da temporada (até as 4h), nunca no lugar de um dado que muda no dia."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import coletor
import espn
import futebol_perfil

B = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/"
MES = B + "scoreboard?dates={}&limit=1000"
NBA = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"


class Disco(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir, self.pedidas, self.corpo = Path(t.name) / "c", [], b'{"events": []}'
        self.agora = datetime(2027, 1, 5, 15, tzinfo=timezone.utc)
        rel = mock.Mock(wraps=datetime, side_effect=datetime)
        rel.now = lambda tz=None: self.agora.astimezone(tz) if tz else self.agora
        est = {"seguidas": 0, "nivel": 0, "ate": 0.0, "proxima": 0.0, "avisado": False}
        for alvo, nome, v in ((espn, "DISCO", [self.dir]), (espn, "_COPIA", {}), (espn, "_EST", est), (espn, "PC", [False]), (espn, "INTERVALO", [0]),
                              (espn, "datetime", rel), (coletor, "_SAUDE", {}), (analista, "_abrir", lambda u, *a: self.pedidas.append(u) or self.corpo)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def rodada(self, *urls, depois=timedelta()):
        """Uma rodada nova do robô: a memória começa vazia. Devolve quantas consultas foram feitas."""
        self.agora += depois
        espn._COPIA.clear()
        n = len(self.pedidas)
        for u in urls:
            self.assertEqual(analista._get(u), self.corpo)
        return len(self.pedidas) - n

    def test_mes_encerrado_vale_24_h(self):
        u = MES.format("202611")
        self.assertEqual((self.rodada(u), self.rodada(u, depois=timedelta(hours=23)), coletor._SAUDE["ESPN"]["do_disco"]), (1, 0, 1))
        self.assertEqual(self.rodada(u, depois=timedelta(hours=1)), 1)  # 24 h desde a consulta, e não desde o último uso
        self.assertEqual(espn.limpar_disco(), 0)
        self.agora += timedelta(hours=24)
        self.assertEqual((espn.limpar_disco(), list(self.dir.iterdir())), (1, []))

    def test_o_que_ainda_muda_nunca_vai_para_o_disco(self):
        for u in (B + "scoreboard?dates=202701", MES.format("202702"), NBA + "teams/1/roster", NBA + "summary?event=1", NBA + "scoreboard?dates=20270105", MES.format("20261105"), B + "scoreboard", B + "summary?event=1", B + "teams/1/statistics", B + "standings"):
            self.assertEqual((self.rodada(u), self.rodada(u)), (1, 1), u)
        self.assertFalse(self.dir.exists())

    def test_medias_da_temporada_valem_ate_as_4h(self):
        lid = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/seasons/2027/types/2/teams/1/leaders?limit=6"
        for u, corpo in ((MES.format("202701"), b'{"events": []}'), (NBA + "teams/1/statistics", b'{"results": {"a": 1}}'), (lid, b'{"categories": [1]}'),
                         ("https://site.api.espn.com/apis/v2/sports/basketball/nba/standings", b'{"children": [1]}')):
            self.agora, self.corpo = datetime(2027, 1, 5, 15, tzinfo=timezone.utc), corpo
            self.assertEqual((self.rodada(u), self.rodada(u, depois=timedelta(hours=15, minutes=59))), (1, 0), u)
            self.assertEqual((self.rodada(u, depois=timedelta(minutes=1)), self.rodada(u)), (1, 0), u)  # 7h UTC: a noite acabou, pede de novo

    def test_folga_no_fim_do_mes(self):
        u = MES.format("202612")
        self.agora = datetime(2027, 1, 2, 23, 59, tzinfo=timezone.utc)
        self.assertEqual((self.rodada(u), self.rodada(u)), (1, 1))
        self.assertEqual((self.rodada(u, depois=timedelta(minutes=1)), self.rodada(u)), (1, 0))

    def test_resposta_ruim_ou_arquivo_estragado(self):
        u = MES.format("202611")
        for ruim in (b"<html>", b"{}", b'{"events": null}'):
            self.corpo = ruim
            self.assertEqual((self.rodada(u), self.rodada(u)), (1, 1))
        self.corpo = b'{"events": []}'
        self.rodada(u)
        next(self.dir.iterdir()).write_bytes(b"lixo")
        self.assertEqual((self.rodada(u), self.rodada(u)), (1, 0))

    def test_perfil_sai_igual_com_menos_consultas(self):
        self.corpo = json.dumps({"events": [{"date": "2026-11-01T15:00Z", "competitions": [{"status": {"type": {"completed": True}}, "competitors": [
            {"homeAway": "home", "score": "2", "team": {"id": "1", "displayName": "A"}}, {"homeAway": "away", "score": "1", "team": {"id": "2", "displayName": "B"}}]}]}]}).encode()
        with mock.patch.object(futebol_perfil, "ARQ", self.dir.parent / "perfil.json"), mock.patch.object(futebol_perfil, "datetime", espn.datetime):
            vezes = []
            for _ in range(2):
                futebol_perfil._mem.clear()
                futebol_perfil.ARQ.unlink(missing_ok=True)
                espn._COPIA.clear()
                n = len(self.pedidas)
                jogos = futebol_perfil._jogos("soccer/eng.1")
                vezes.append((len(self.pedidas) - n, jogos))
        self.assertEqual(vezes[0][1], vezes[1][1])
        self.assertEqual([v[0] for v in vezes], [8, 0])


if __name__ == "__main__":
    unittest.main()
