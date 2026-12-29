"""NBA: pontos de um time só alerta Over dos 36 aos 44 min (o resto fica anotado); total e handicap seguem o jogo todo; estrela nos lados que se provaram."""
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
        f = lambda d, lado="Over", merc="pontos_time", liga="nba", cfg=CFG: n.fora_da_janela(cfg, liga, d, merc, lado)
        self.assertEqual([f(d) for d in (6, 24, 35.9, 35.99, 36, 44, 44.1, 47)], [True, True, True, False, False, False, True, True])
        self.assertTrue(f(38, "Under"))
        self.assertFalse(f(10, merc="totals") or f(10, "home", "spreads") or f(10, "Under", "totals"))   # seguem o jogo todo
        self.assertFalse(f(10, liga="euroleague") or f(10, cfg=dict(CFG, nba_time_over=None)))            # não medida / desligada

    def test_estrela(self):
        f = lambda d, merc, lado, h=0, liga="nba": n.destaque(CFG, liga, d, merc, lado, h)
        self.assertTrue(f(38, "totals", "Over") and f(38, "pontos_time", "Over") and f(26, "spreads", "home", -4.5) and f(38, "spreads", "away", -2.5))
        for x in ((30, "totals", "Over"), (38, "totals", "Under"), (38, "spreads", "home", 4.5), (12, "spreads", "home", -4.5), (46, "totals", "Over"), (38, "h2h", "home"), (38, "totals", "Over", 0, "euroleague")):
            self.assertIsNone(f(*x), x)

    def rodar(self, minuto, casa, fora, cfg=CFG, liga="nba", quarto=28.0):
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
                mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: quarto), mock.patch.object(n.contexto, "necessidade_euroleague", lambda t: None):
            al = n.checar(cfg, [], {}, liga)
        return {l["mercado"]: [t for t, _ in ls] for l, ls in al}, quase

    def test_no_monitor(self):
        al, qu = self.rodar(18, 46, 42)
        self.assertIn("totals", al)                                   # o total segue alertando no jogo todo
        self.assertNotIn("pontos_time", al)
        self.assertIn(("pontos_time", n.FILTRO_JANELA), qu)           # e o do time fica anotado
        al, _ = self.rodar(26, 62, 58)
        self.assertEqual({"totals"}, set(al))                         # dos 24 aos 35 o de um time só fica anotado
        self.assertFalse([t for ls in al.values() for t in ls if t.startswith("⭐")])
        al, _ = self.rodar(38, 88, 84)
        self.assertEqual({"totals", "pontos_time"}, set(al))
        self.assertTrue(all(any(t.startswith("⭐") for t in ls) for ls in al.values()))
        self.assertIn("pontos_time", self.rodar(18, 46, 42, dict(CFG, nba_time_over=None))[0])

    def test_euroleague_sem_pontos_de_um_time(self):
        """Só anota o de um time; o total segue alertando. Com a chave ligada, volta."""
        al, qu = self.rodar(31, 72, 68, liga="euroleague", quarto=60.0)
        self.assertEqual({"totals"}, set(al))
        self.assertIn(("pontos_time", n.FILTRO_EL_TIME), qu)
        self.assertIn("pontos_time", self.rodar(31, 72, 68, dict(CFG, el_pontos_time=True), "euroleague", 60.0)[0])


if __name__ == "__main__":
    unittest.main()
