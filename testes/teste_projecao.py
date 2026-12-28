"""Projeção do basquete ao vivo: a conta nova, que vale nos pontos, e os campos gravados para comparar com a antiga."""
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
NOVOS = ("proj_atual", "proj_nova", "folga_atual", "folga_nova", "passa_ev", "regra_proj", "aceita_antiga", "aceita_nova")


class Projecao(unittest.TestCase):
    def test_conta(self):
        self.assertEqual(projecao.nova(CFG, 44, 40, 31, 48, 73, 70), (117, 110))
        self.assertAlmostEqual(sum(projecao.nova(CFG, 44, 40, 31, 48, esperado=225)), 84 + 225 * 31 / 48)  # sem perfil: linha pré-jogo
        self.assertIsNone(projecao.nova(CFG, 44, 40, 31, 48))

    def test_fim_parelho(self):
        f = lambda dec, a, b, tot=48, cfg=CFG: projecao.fim_parelho(cfg, a, b, tot - dec, tot)
        for r, x in ((0, f(36, 90, 90)), (0, f(24, 60, 58)), (1.5, f(42, 100, 95)), (2.5, f(46, 110, 102)), (2.5, f(47.5, 110, 109)),
                     (0.75, f(42, 100, 90)), (0, f(42, 100, 88)), (0, f(30, 70, 70, 40)), (1.25, f(34, 80, 78, 40)), (2.5, f(38, 80, 72, 40)), (0, f(34, 80, 68, 40)), (0, f(42, 100, 95, cfg=dict(CFG, projecao_fim_parelho=False)))):
            self.assertAlmostEqual(x, r)
        self.assertAlmostEqual(sum(projecao.nova(CFG, 100, 95, 6, 48, 14, 14)), 195 + 28 + 1.5)  # metade para cada time

    def test_folga(self):
        f = projecao.folga
        self.assertEqual(f("totals", "Over 229.5", "Over", 117, 110), -2.5)
        self.assertEqual(f("totals", "Under 229.5", "Under", 117, 110), 2.5)
        self.assertEqual(f("pontos_time", f"{FORA} Over 108.5", ("Over", "away"), 117, 110), 1.5)
        self.assertEqual(f("spreads", f"{FORA} +6.5", "away", 117, 110), -0.5)
        self.assertEqual(f("h2h", CASA, "home", 117, 110), 7)

    def rodar(self, cfg, uni240=None):
        """Início quente (50 x 46 aos 17 min): a regra atual projeta mais pontos que a nova."""
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST}, "liveData": {"matchClock": {"minute": 17, "second": 0, "running": False, "periodId": "Q2"}, "score": {"home": "50", "away": "46"}}}
        tot = lambda o, u: {"over": o, "under": u}   # Pinnacle
        uni = lambda o, u: {"Over": o, "Under": u}   # Unibet
        pin = {(CASA, FORA): {"totals": {240.5: tot(1.85, 1.97), 262.5: tot(1.85, 1.97)}, "spreads": {}, "h2h": {"home": 1.7, "away": 2.2}, "times": {"home": {110.5: tot(1.85, 1.97)}, "away": {}}}}
        of = {"h2h": {CASA: 1.8, FORA: 2.05}, "totals": {240.5: uni240 or uni(2.02, 1.8), 262.5: uni(2.02, 1.8)}, "spreads": {}, "parciais": {}}
        quase = []
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.object(n, "_espn", lambda x: None), mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x, url=None: of), mock.patch.object(acompanhar, "basquete", lambda *a: None), mock.patch.object(n, "quase", lambda av, ch, l, f: quase.append(dict(l, filtro=f))), \
                mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0):
            return n.checar(cfg, [], {}), quase

    def test_gravacao_nao_muda_alerta(self):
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
        self.assertAlmostEqual(o["folga_nova"], o["folga"], delta=0.11)
        self.assertLess(sum(o["proj_nova"]), sum(o["proj_atual"]))
        for p in todas:
            self.assertTrue(all(k in p for k in NOVOS), p["selecao"])

    def test_nova_vale_nos_pontos(self):
        """Antiga projeta 256 (96 + metade do ritmo) e a nova 241: linhas entre as duas mudam de lado."""
        def lados(cfg):
            al, qu = self.rodar(cfg)
            return {p["selecao"]: p for p, _ in al}, {p["selecao"]: p for p in qu if p["filtro"].startswith("projeção de ritmo")}, al
        al, barr, bruto = lados(CFG)
        o = al["Over 240.5"]
        self.assertAlmostEqual(o["folga"], 0.17, delta=0.11)
        self.assertEqual(o["regra_proj"], "nova")
        self.assertIn("= 241 (pontos feitos + perfil por quarto)", o["momento"])
        self.assertTrue(any("= 241 (folga de 0 pts" in t for _, ls in bruto for t, _ in ls))
        velha = lados(dict(CFG, projecao_nova_pontos=False))
        self.assertGreater(velha[0]["Over 240.5"]["folga"], 10)
        self.assertEqual(velha[0]["Over 240.5"]["regra_proj"], "antiga")
        self.assertTrue(all(projecao.escolher(CFG, m, (1, 2), (3, 4), "x")[:2] == (1, 2) for m in ("h2h", "spreads")))  # resultado não muda
        self.assertEqual(projecao.escolher(CFG, "totals", (1, 2), None, "x"), (1, 2, "x"))                               # sem a nova: antiga
        self.assertIn("Over 262.5", {**barr, **velha[1]})

    def test_sombra_da_antiga(self):
        """Valor baixo (EV ~2%), longe da linha só na conta antiga: ela alertaria, a nova não. Fica anotada em silêncio."""
        uni = {"Over": 1.98, "Under": 1.84}
        al, qu = self.rodar(CFG, uni)
        self.assertFalse([p for p, _ in al if p["selecao"] == "Over 240.5"])
        p = next(p for p in qu if p["selecao"] == "Over 240.5")
        self.assertEqual((p["filtro"], p["aceita_antiga"], p["aceita_nova"]), (projecao.FILTRO_ANTIGA, True, False))
        self.assertTrue([p for p, _ in self.rodar(dict(CFG, projecao_nova_pontos=False), uni)[0] if p["selecao"] == "Over 240.5"])  # a antiga alertava mesmo
        self.assertFalse([p for p in self.rodar(dict(CFG, projecao_sombra=False), uni)[1] if p["selecao"] == "Over 240.5"])

    def test_erro_nao_derruba(self):
        l = {"mercado": "totals", "selecao": "estranha"}
        projecao.anotar(CFG, l, "Over", (1, 2), (1, 2), True, 0.05)
        self.assertNotIn("folga_nova", l)

    def test_resumo(self):
        P = lambda i, r, fa, fn, **k: dict({"evento_id": i, "mercado": "totals", "selecao": "Over 220.5", "odd": 2.0, "ev": 0.05, "detectada": "2026-12-26T01", "resultado": r, "folga_atual": fa, "folga_nova": fn, "aceita_antiga": fa >= 0, "aceita_nova": fn >= 0, "regra_proj": "nova"}, **k)
        q = "projeção de ritmo contra a aposta"
        t = [x for x, _ in projecao.resumo([P(1, "ganhou", 3, 3), P(1, "ganhou", 2, 2, selecao="Over 221.5"), P(3, "ganhou", -1, 1), {"evento_id": 9}, P(7, "ganhou", 1, 1, mercado="h2h", selecao="A")],
                                           [P(2, "perdeu", 4, -1, filtro=q), P(4, "ganhou", -1, 1, filtro="mesmo tipo já apostado no jogo"), P(5, "perdeu", -3, -2, filtro=q), P(6, "ganhou", 1, 1, filtro="outro")])]
        self.assertIn("Pontos, as duas aceitam: 1V 0D, +1.00 un", t[2])
        self.assertIn("Pontos, só a nova aceita: 1V 0D, +1.00 un", t[3])
        self.assertIn("Pontos, só a antiga aceita: 0V 1D, -1.00 un", t[4])
        self.assertIn("Pontos, as duas barram: 0V 1D, -1.00 un", t[5])
        self.assertIn("Vencedor e handicap sem a linha pré-jogo (vale a antiga), as duas aceitam: 1V 0D", t[6])


if __name__ == "__main__":
    unittest.main()
