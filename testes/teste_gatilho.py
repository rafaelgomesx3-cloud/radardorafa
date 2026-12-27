"""Gatilho The Odds API em modo sombra: quando a regra leria as odds de um jogo, o que conta como alerta em risco, e que ela só anota."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import aovivo
import confirmar
import economia
import gatilho as g

REL = [0.0]


def ev(i, placar=(0, 0), odd=1500, verm=0, suspensa=False):
    return {"event": {"id": i}, "liveData": {"score": {"home": str(placar[0]), "away": str(placar[1])}, "statistics": {"football": {"home": {"redCards": verm}, "away": {"redCards": 0}}}},
            "betOffers": [{"suspended": suspensa, "outcomes": [{"type": "OT_ONE", "odds": odd, "status": "OPEN"}]}]}


class Gatilho(unittest.TestCase):
    def setUp(self):
        for d in (g._ANTES, g._AGORA, g._LIDO, g._VOLTA, g._DIAS):
            d.clear()
        REL[0] = 0.0
        p = tempfile.TemporaryDirectory()
        self.addCleanup(p.cleanup)
        for alvo, nome, v in ((g, "time", SimpleNamespace(monotonic=lambda: 1e6 + REL[0])), (g, "ARQ", Path(p.name) / "g.json"),
                              (confirmar, "_COTA", {"ate": 0, "pago": {"vivo": 500}, "gratis": 20})):
            m = mock.patch.object(alvo, nome, v)
            m.start()
            self.addCleanup(m.stop)

    def volta(self, e, seg=25, pin=None, fonte="perto", canto=False, linhas=()):
        REL[0] += seg
        g.lista({}, [e])
        g.odds(e["event"]["id"], canto)   # antes do preço da Pinnacle, como em algumas regras do monitor
        if pin:
            g.pinnacle(e["event"]["id"], fonte, {2.5: {"over": pin, "under": 1.9}})
        g.conferir(list(linhas))
        return g._VOLTA[str(e["event"]["id"])]

    def test_motivos(self):
        self.assertEqual(self.volta(ev(1), pin=2.0), "primeira leitura")
        self.assertIsNone(self.volta(ev(1), pin=2.0))
        self.assertEqual(self.volta(ev(1), pin=2.1), "preço novo da Pinnacle")
        self.assertIsNone(self.volta(ev(1)))                       # sem preço nesta volta não é preço novo
        self.assertEqual(self.volta(ev(1, odd=1600)), "odd mexeu na lista")
        self.assertEqual(self.volta(ev(1, odd=1600, suspensa=True)), "odd mexeu na lista")
        self.assertEqual(self.volta(ev(1, (1, 0), 1600, suspensa=True)), "gol ou vermelho")
        self.assertEqual(self.volta(ev(1, (1, 0), 1600, 1, True)), "gol ou vermelho")
        self.assertIsNone(self.volta(ev(1, (1, 0), 1600, 1, True)))
        self.assertEqual(self.volta(ev(1, (1, 0), 1600, 1, True), canto=True), "minuto do canto limite")

    def test_seguranca_e_mudanca_aos_poucos(self):
        self.volta(ev(1), pin=2.0)
        self.assertIsNone(self.volta(ev(1), pin=2.0))
        self.assertEqual(self.volta(ev(1), seg=30, pin=2.0), "segurança (1 por minuto)")
        self.assertIsNone(self.volta(ev(1), pin=2.0))              # a contagem recomeça da leitura que a regra faria
        self.assertEqual(self.volta(ev(1), pin=1.5, fonte="copia"), "preço novo da Pinnacle")   # as duas fontes não se confundem
        self.assertIsNone(self.volta(ev(1), pin=2.0))

    def test_alerta_em_risco_e_gravacao(self):
        a = {"esporte": "Futebol", "evento_id": "k1", "jogo": "A x B", "tipo": "Gols", "selecao": "Over 2.5", "odd": 1.9, "minuto": 60, "detectada": "x"}
        self.volta(ev(1), pin=2.0, linhas=[a])
        self.volta(ev(1), pin=2.0, linhas=[a, dict(a, esporte="Basquete"), dict(a, evento_id="k9")])
        g.gravar()
        r = g.resumo()
        self.assertIn("com chave paga: 2 leituras, dispensaria 1 (50%), 2 alerta(s), em risco: 1", r)
        self.assertIn("RISCO: A x B Over 2.5 @ 1.9 (60)", r)
        confirmar._COTA["pago"] = None
        self.volta(ev(1), pin=2.0)
        g.gravar()
        self.assertIn("chave grátis: 1 leituras", g.resumo())

    def test_so_anota(self):
        """Com a sombra quebrada, a leitura do monitor sai igual; a foto dos cantos não entra na conta."""
        with mock.patch.object(aovivo, "_kambi_totais_ao_vivo", lambda i: {"gols": i}), mock.patch.object(economia, "odds_fut"), redirect_stdout(io.StringIO()):
            g.lista({}, [ev(7), ev(8)])
            aovivo._K_VOLTA.clear()
            aovivo.kambi_totais_ao_vivo(7, foto=True)
            self.assertNotIn("7", g._LIDO)
            aovivo.kambi_totais_ao_vivo(8)
            self.assertIn("8", g._LIDO)
            aovivo._K_VOLTA.clear()
            with mock.patch.object(g, "_AGORA", None):
                self.assertEqual(aovivo.kambi_totais_ao_vivo(8), {"gols": 8})
            aovivo._K_VOLTA.clear()
            g.lista({"gatilho_sombra": False}, [ev(8)])
            self.assertEqual(g._AGORA, {})
            g.lista({}, [{}, {"event": None}])


if __name__ == "__main__":
    unittest.main()
