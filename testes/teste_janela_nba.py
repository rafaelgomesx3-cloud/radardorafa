"""Pontos de um time na NBA: alerta só dos 36 aos 44 min; fora disso fica anotado, com resultado. Total e handicap seguem o jogo todo."""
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
import sincronia

CFG = json.load(open("config.json", encoding="utf-8"))
ST = (datetime.now(timezone.utc) - timedelta(minutes=110)).strftime("%Y-%m-%dT%H:%M:%SZ")
CASA, FORA = "Boston Celtics", "Miami Heat"


class Janela(unittest.TestCase):
    def test_limites(self):
        f = lambda d, liga="nba", cfg=CFG: n.janela_forte(cfg, liga, d)
        self.assertEqual([f(d) for d in (6, 35.9, 35.99, 36, 40, 44, 44.1, 47)], [False, False, True, True, True, True, False, False])
        self.assertIsNone(f(20, "euroleague"))                       # não medida: não muda
        self.assertIsNone(f(20, cfg=dict(CFG, nba_janela=None)))     # desligada

    def rodar(self, minuto, casa, fora, cfg=CFG):
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST},
              "liveData": {"matchClock": {"minute": minuto, "second": 0, "running": False, "periodId": "Q"}, "score": {"home": str(casa), "away": str(fora)}}}
        lt, lj = casa + 28 * (48 - minuto) / 12 // 1 - 3.5, casa + fora + 56 * (48 - minuto) / 12 // 1 - 4.5   # linhas pouco abaixo da projeção: Over com folga
        p, u = {"over": 1.85, "under": 1.97}, {"Over": 2.02, "Under": 1.8}
        pin = {(CASA, FORA): {"totals": {lj: p}, "spreads": {}, "h2h": {}, "times": {"home": {lt: p}, "away": {}}}}
        of = {"h2h": {}, "totals": {lj: u}, "spreads": {}, "parciais": {(0, "home"): {lt: u}}}
        quase = []
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.object(n, "_espn", lambda x: None), mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x, url=None: of), mock.patch.object(acompanhar, "basquete", lambda *a: None), mock.patch.object(n, "quase", lambda av, ch, l, f: quase.append((l["mercado"], f))), \
                mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0):
            al = n.checar(cfg, [], {})
        return {l["mercado"]: [t for t, _ in ls] for l, ls in al}, quase

    def test_no_monitor(self):
        al, qu = self.rodar(24, 58, 54)
        self.assertIn("totals", al)                                   # o total segue alertando no jogo todo
        self.assertNotIn("pontos_time", al)
        self.assertIn(("pontos_time", n.FILTRO_JANELA), qu)           # e o do time fica anotado
        self.assertFalse([t for t in al["totals"] if t.startswith("⭐")])
        al, qu = self.rodar(38, 88, 84)
        self.assertEqual({"totals", "pontos_time"}, set(al))
        self.assertTrue(all(any(t.startswith("⭐") for t in ls) for ls in al.values()))
        self.assertIn("pontos_time", self.rodar(24, 58, 54, dict(CFG, nba_janela=None))[0])


if __name__ == "__main__":
    unittest.main()
