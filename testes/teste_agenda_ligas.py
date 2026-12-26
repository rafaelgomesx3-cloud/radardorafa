"""Revisão do pré-jogo sem pedir a lista das ligas sem jogo no dia: quando poupa, quando lê e se a busca acha o mesmo."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import coletor
import nomes

CFG = json.load(open("config.json", encoding="utf-8"))
AGORA = datetime.now(timezone.utc)
z = lambda h: (AGORA + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
LIMITE = AGORA + timedelta(hours=10)
LIGAS = {l[0]: l[2] for l in coletor.LIGAS}
CAMPOS = ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")


class Agenda(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pedidas, self.jogos = [], {}
        for alvo, nome, v in ((coletor, "AGENDA_LIGAS", Path(t.name) / "a.json"), (coletor, "kambi_eventos", self.kambi), (coletor, "_COM_JOGO", {}), (coletor.time, "sleep", lambda s: None)):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def kambi(self, k):
        self.pedidas.append(k)
        x = self.jogos.get(k, 404)
        if isinstance(x, int):
            raise urllib.error.HTTPError(k, x, "", {}, None)
        return [{"id": i, "homeName": "Casa Um", "awayName": "Fora Dois", "start": s, "name": k} for i, s in enumerate(x, 1)]

    def ler(self, kpath, poupar=True, cfg=CFG, horas=0):
        """Uma rodada; horas = há quanto tempo a leitura guardada foi feita."""
        if horas and coletor.AGENDA_LIGAS.exists():
            d = json.loads(coletor.AGENDA_LIGAS.read_text(encoding="utf-8"))
            for x in d.values():
                x["lida"] = z(-horas)
            coletor.AGENDA_LIGAS.write_text(json.dumps(d), encoding="utf-8")
        l, n = coletor.Listas(cfg, LIMITE, poupar), len(self.pedidas)
        try:
            l.ler(kpath)
        except urllib.error.HTTPError:
            pass
        l.fechar()
        return len(self.pedidas) - n

    def test_quando_le(self):
        for nome, x, le in (("jogo no dia", [z(5)], 1), ("jogo logo depois da janela (folga)", [z(12)], 1), ("só depois de amanhã", [z(50)], 0), ("sem jogo", [], 0),
                            ("404", 404, 0), ("410 não prova nada", 410, 1), ("jogo que já começou", [z(-1), z(60)], 0)):
            coletor.AGENDA_LIGAS.unlink(missing_ok=True)
            self.jogos["l"] = x
            self.assertEqual(self.ler("l"), 1, nome)  # nunca lida: lê
            self.assertEqual(self.ler("l"), le, nome)
        self.assertEqual(self.ler("l", poupar=False), 1)  # busca das 6h e das 12h
        self.assertEqual(self.ler("l", cfg=dict(CFG, agenda_ligas=False)), 1)
        self.assertEqual((self.ler("l", horas=6.5), self.ler("l", horas=7.5)), (0, 1))  # leitura velha: lê de novo
        coletor.AGENDA_LIGAS.write_text("{estragado", encoding="utf-8")
        self.assertEqual(self.ler("l"), 1)

    def test_vira_o_dia(self):
        """Jogo de amanhã poupado hoje volta a ser lido quando a janela chega nele, mesmo sem leitura nova."""
        self.jogos["l"] = [z(20)]
        self.assertEqual((self.ler("l"), self.ler("l")), (1, 0))
        with mock.patch(__name__ + ".LIMITE", AGORA + timedelta(hours=18)):
            self.assertEqual(self.ler("l"), 1)

    def test_favoritos_nao_perdem_jogo(self):
        self.jogos["l"] = [z(30)]
        self.ler("l")
        coletor._COM_JOGO.clear()
        self.ler("l")
        n = len(self.pedidas)
        self.assertTrue(coletor.jogo_perto("l"))  # em 48 h
        self.assertEqual(len(self.pedidas), n)

    def test_busca_acha_o_mesmo(self):
        self.jogos = {LIGAS["Premier League"]: [z(2)], LIGAS["La Liga"]: [z(70)], LIGAS["Championship"]: []}
        pin = {1: {**{c: {} for c in CAMPOS}, "casa": "Casa Um", "fora": "Fora Dois", "inicio": z(2), "totals": {2.5: {"over": 1.95, "under": 1.95}}}}
        of = {**{c: {} for c in (*CAMPOS, "chutes_gol", "finalizacoes", "chutes_gol_time", "finalizacoes_time", "escanteios_time")}, "totals": {2.5: {"Over": 2.1, "Under": 1.75}}}

        class Fresco:  # junta ligas: passa pelas leituras adiantadas
            ligas = []

            def liga(self, sk, proximas):
                self.ligas.append(list(proximas))
                return {}
        with mock.patch.object(coletor, "pinnacle", lambda i: pin), mock.patch.object(nomes, "aprender", lambda *a: None), mock.patch.object(coletor, "kambi_ofertas", lambda e: of), \
                mock.patch.object(coletor, "historico", lambda fd: None), mock.patch.object(coletor, "modelo_chutes", lambda *a: None), mock.patch("bot.fim_do_dia", lambda *a: LIMITE):
            r = []
            for poupar in (False, True):
                self.pedidas.clear()
                r.append((coletor.buscar_gratis(CFG, poupar=poupar, fresco=Fresco()), len(self.pedidas), coletor._COM_JOGO.get(LIGAS["La Liga"])[1]))
        self.assertTrue(r[0][0][0])
        self.assertEqual(r[0][0], r[1][0])  # apostas, jogos e erros iguais
        self.assertEqual(r[1][1], 1)  # só a liga com jogo
        self.assertGreater(r[0][1], 30)
        self.assertEqual((r[0][2], r[1][2]), ([z(70)], [z(70)]))


if __name__ == "__main__":
    unittest.main()
