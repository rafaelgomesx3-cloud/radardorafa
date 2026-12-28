"""Vencedor e handicap da NBA pela diferença (placar + handicap pré-jogo): a conta, de onde vem a linha e o que muda no alerta."""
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


def espn(linha="-6.5", casa=CASA, fora=FORA, **k):
    return {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "1", "displayName": casa}}, {"homeAway": "away", "team": {"id": "2", "displayName": fora}}]}]},
            "pickcenter": [{"spread": 99, "pointSpread": {"home": {"open": {"line": "+1.5"}, "close": {"line": linha}}}}], "plays": [], **k}


class Handicap(unittest.TestCase):
    def test_conta(self):
        d = projecao.diferenca
        self.assertAlmostEqual(d(0, 6.5, 24), 6.5 * 1.01 / 2)
        self.assertAlmostEqual(d(12, 0, 36), 12 * 0.72)
        self.assertAlmostEqual(d(-12, 4, 33), -12 * 0.735 + 0.955 * 4 * 33 / 48)  # entre dois minutos da tabela
        self.assertAlmostEqual(d(7, -3, 0), 7)
        for r in range(2, 43):
            self.assertAlmostEqual(d(9, -4, r), -d(-9, 4, r))  # mandante e visitante trocados
            self.assertLess(abs(d(9, -4, r) - d(9, -4, r - 1)), 1)  # sem salto de um minuto para o outro
        c, f = projecao.resultado(CFG, 60, 50, 24, 48, 6.5, (118, 112))
        self.assertAlmostEqual(c + f, 230)
        self.assertAlmostEqual(c - f, d(10, 6.5, 24))
        self.assertIsNone(projecao.resultado(CFG, 60, 50, 24, 48, None, (118, 112)))
        self.assertIsNone(projecao.resultado(dict(CFG, projecao_nova_resultado_el=False), 60, 50, 20, 40, 6.5, (90, 80)))  # EuroLeague
        self.assertIsNone(projecao.resultado(dict(CFG, projecao_nova_resultado=False), 60, 50, 24, 48, 6.5, (118, 112)))

    def test_linha_da_espn(self):
        L = lambda s, casa=CASA: projecao.linha_pre(s, casa, analista.casar)
        self.assertEqual((L(espn()), L(espn("+4.5"))), (6.5, -4.5))
        for ruim in (espn(casa=FORA, fora=CASA), espn("OFF"), espn(None), espn("-250"), espn(pickcenter=[]), espn(pickcenter=None), {}, espn(pickcenter=[{"spread": -3}])):
            self.assertIsNone(L(ruim))

    def rodar(self, resumo, cfg=CFG, liga="nba"):
        """Mandante favorito por 6,5 perde de 40 x 52 no intervalo. Conta antiga: perde de 18; nova: de 7."""
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST}, "liveData": {"matchClock": {"minute": 24, "second": 0, "running": False, "periodId": "Q2"}, "score": {"home": "40", "away": "52"}}}
        pin = {(CASA, FORA): {"totals": {}, "spreads": {9.5: {"home": 1.85, "away": 1.97}}, "h2h": {}, "times": {"home": {}, "away": {}}}}
        quase = []
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.dict(n.ESPN_ID, {7: "1"}), mock.patch.object(sincronia, "espn", lambda *a: json.dumps(resumo)), \
                mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x, url=None: {"h2h": {}, "totals": {}, "spreads": {9.5: self.uni}, "parciais": {}}), mock.patch.object(acompanhar, "basquete", lambda *a: None), \
                mock.patch.object(n, "quase", lambda av, ch, l, f: quase.append(dict(l, filtro=f))), mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), \
                mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0), mock.patch.object(nba_perfil, "q4_info", lambda *a: None):
            al = n.checar(cfg, [], {}, liga)
        return {p["selecao"]: p for p, _ in al}, {p["selecao"]: p for p in quase}, al

    uni = {"home": 2.02, "away": 1.8}

    def test_muda_o_alerta(self):
        al, qu, bruto = self.rodar(espn())
        p = al[f"{CASA} +9.5"]
        d = projecao.diferenca(-12, 6.5, 24)
        self.assertAlmostEqual(p["folga_placar"], d + 9.5, delta=0.06)
        self.assertAlmostEqual(p["proj_nova"][0] - p["proj_nova"][1], d, delta=0.11)
        self.assertEqual((p["regra_proj"], p["linha_pre"], p["aceita_nova"], p["aceita_antiga"]), ("nova", 6.5, True, False))
        self.assertIn("(placar + handicap pré-jogo)", p["momento"])
        # sem a linha, linha estragada ou desligada: a antiga, que barra
        for r, cfg in ((espn(pickcenter=[]), CFG), ({}, CFG), (espn(), dict(CFG, projecao_nova_resultado=False))):
            al, qu, _ = self.rodar(r, cfg)
            self.assertFalse(al)
            p = qu[f"{CASA} +9.5"]
            self.assertTrue(p["filtro"].startswith("projeção contra"))
            self.assertEqual(p["regra_proj"], "antiga")
            self.assertNotIn("linha_pre", p)

    def test_barra_e_guarda_a_antiga(self):
        """O outro lado: a antiga apostaria em quem lidera por 12; a nova barra e deixa anotado com aceita_antiga."""
        self.uni = {"home": 1.68, "away": 2.15}
        al, qu, _ = self.rodar(espn())
        p = qu.get(f"{FORA} -9.5")
        self.assertIsNotNone(p)
        self.assertEqual((p["aceita_antiga"], p["aceita_nova"], p["regra_proj"]), (True, False, "nova"))
        self.assertFalse(al)
        self.assertIn(f"{FORA} -9.5", self.rodar(espn(), dict(CFG, projecao_nova_resultado=False))[0])


if __name__ == "__main__":
    unittest.main()
