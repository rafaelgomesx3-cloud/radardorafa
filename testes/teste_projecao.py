"""Projeção nova em modo sombra: a conta, os campos gravados e a garantia de que nenhum alerta muda."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import acompanhar
import analista
import aovivo_nba as n
import coletor
import nba_perfil
import projecao
import sincronia

CFG = json.load(open("config.json", encoding="utf-8"))
ST = (datetime.now(timezone.utc) - timedelta(minutes=50)).strftime("%Y-%m-%dT%H:%M:%SZ")
CASA, FORA = "Boston Celtics", "Miami Heat"
NOVOS = ("proj_atual", "proj_nova", "folga_atual", "folga_nova", "passa_ev")


class Projecao(unittest.TestCase):
    def test_conta(self):
        self.assertEqual(projecao.nova(44, 40, 31, 48, 73, 70), (117, 110))
        self.assertAlmostEqual(sum(projecao.nova(44, 40, 31, 48, esperado=225)), 84 + 225 * 31 / 48)  # sem perfil: linha pré-jogo
        self.assertIsNone(projecao.nova(44, 40, 31, 48))

    def test_folga(self):
        f = projecao.folga
        self.assertEqual(f("totals", "Over 229.5", "Over", 117, 110), -2.5)
        self.assertEqual(f("totals", "Under 229.5", "Under", 117, 110), 2.5)
        self.assertEqual(f("pontos_time", f"{FORA} Over 108.5", ("Over", "away"), 117, 110), 1.5)
        self.assertEqual(f("spreads", f"{FORA} +6.5", "away", 117, 110), -0.5)
        self.assertEqual(f("h2h", CASA, "home", 117, 110), 7)

    def rodar(self, cfg):
        """Início quente (50 x 46 aos 17 min): a regra atual projeta mais pontos que a nova."""
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST}, "liveData": {"matchClock": {"minute": 17, "second": 0, "running": False, "periodId": "Q2"}, "score": {"home": "50", "away": "46"}}}
        tot = lambda o, u: {"over": o, "under": u}   # Pinnacle
        uni = lambda o, u: {"Over": o, "Under": u}   # Unibet
        pin = {(CASA, FORA): {"totals": {240.5: tot(1.85, 1.97), 262.5: tot(1.85, 1.97)}, "spreads": {}, "h2h": {"home": 1.7, "away": 2.2}, "times": {"home": {110.5: tot(1.85, 1.97)}, "away": {}}}}
        of = {"h2h": {CASA: 1.8, FORA: 2.05}, "totals": {240.5: uni(2.02, 1.8), 262.5: uni(2.02, 1.8)}, "spreads": {}, "parciais": {}}
        quase = []
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.object(n, "_espn", lambda x: None), mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x: of), mock.patch.object(acompanhar, "basquete", lambda *a: None), mock.patch.object(n, "quase", lambda av, ch, l, f: quase.append(dict(l, filtro=f))), \
                mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0):
            return n.checar(cfg, [], {}), quase

    def test_grava_as_duas_sem_mudar_alerta(self):
        com, quase = self.rodar(CFG)
        sem, quase_sem = self.rodar(dict(CFG, projecao_sombra=False))
        limpa = lambda ps: [{k: v for k, v in p.items() if k not in (*NOVOS, "detectada")} for p in ps]
        self.assertTrue(com)
        self.assertEqual([t for _, t in com], [t for _, t in sem])  # texto do Telegram igual
        self.assertEqual(limpa([p for p, _ in com]), limpa([p for p, _ in sem]))
        self.assertEqual(limpa(quase), limpa(quase_sem))
        self.assertFalse([k for p in [p for p, _ in sem] + quase_sem for k in NOVOS if k in p])
        todas = [p for p, _ in com] + quase
        o = next(p for p in todas if p["selecao"] == "Over 240.5")
        self.assertAlmostEqual(sum(o["proj_nova"]), 96 + 2 * 28 * 31 / 12, delta=0.11)
        self.assertAlmostEqual(o["folga_atual"], o["folga"], delta=0.11)
        self.assertLess(sum(o["proj_nova"]), sum(o["proj_atual"]))
        for p in todas:
            self.assertTrue(all(k in p for k in NOVOS), p["selecao"])

    def test_erro_nao_derruba(self):
        l = {"mercado": "totals", "selecao": "estranha"}
        projecao.anotar(CFG, l, "Over", (1, 2), (1, 2), True)
        self.assertNotIn("folga_nova", l)

    def test_resumo(self):
        P = lambda i, r, fn, **k: dict({"evento_id": i, "mercado": "totals", "selecao": "Over 220.5", "odd": 2.0, "ev": 0.05, "detectada": "2026-12-26T01", "resultado": r, "folga_nova": fn, "passa_ev": True}, **k)
        q = "projeção de ritmo contra a aposta"
        t = [x for x, _ in projecao.resumo([P(1, "ganhou", 3), P(1, "ganhou", 2, selecao="Over 221.5"), P(2, "perdeu", -1), {"evento_id": 9}],
                                           [P(3, "ganhou", 1, filtro=q), P(4, "ganhou", 1, filtro=q, passa_ev=False), P(5, "perdeu", -2, filtro=q), P(6, "ganhou", 1, filtro="outro")])]
        self.assertIn("manteria: 1V 0D, +1.00 un", t[2])
        self.assertIn("barraria: 0V 1D, -1.00 un", t[3])
        self.assertIn("liberaria: 1V 0D, +1.00 un", t[4])
        self.assertIn("duas: 0V 1D, -1.00 un", t[5])


if __name__ == "__main__":
    unittest.main()
