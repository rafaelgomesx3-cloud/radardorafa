"""Posse efetiva ao vivo: a conta, a classificação e a garantia de que nenhum alerta muda."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import aovivo
import coletor
import posse

CFG = dict(json.load(open("config.json", encoding="utf-8")), escanteios_total_ao_vivo=True, futebol_under_vivo=True)  # desligados no ar (28/12/2026 e 01/01/2027): aqui só servem de exemplo de quase entrada
ST = (datetime.now(timezone.utc) - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
CASA, FORA = "Arsenal", "Chelsea"


def S(posse_c, gol=(0, 0), chutes=(0, 0), cantos=(0, 0)):
    s = {"verm_c": 0, "verm_f": 0}
    for k, v in (("posse", (posse_c, None if posse_c is None else 100 - posse_c)), ("gol", gol), ("chutes", chutes), ("cantos", cantos)):
        s[f"{k}_c"], s[f"{k}_f"] = v
    return s


HIST = [(20, S(50, (0, 1), (2, 2))), (30, S(60, (3, 1), (8, 3), (3, 0)))]


class Posse(unittest.TestCase):
    def test_conta_da_janela(self):
        d = posse.medir(HIST)  # 50% até os 20' e 60% até os 30': 80% nos últimos 10
        self.assertEqual((d["minutos"], d["posse"], d["gol"], d["chutes"], d["posse_jogo"]), (10, [80.0, 20.0], [3, 0], [6, 1], [60, 40]))
        self.assertEqual(posse.medir([(20, S(50)), (30, S(80))])["posse"], [100.0, 0.0])  # arredondamento da ESPN nunca passa de 100

    def test_sem_dados(self):
        for h in (None, [], HIST[:1], [(20, S(None)), (30, S(None))], [(20, S(50)), (30, S(None))], [(27, S(50)), (30, S(50))], [(5, S(50)), (30, S(50))]):
            self.assertIsNone(posse.medir(h))
        self.assertEqual(posse.classe(None), (None, None))

    def test_classe(self):
        c = lambda p, g: posse.classe({"posse": [p, 100 - p], "gol": g})
        self.assertEqual([c(80, [1, 0]), c(80, [0, 2]), c(30, [0, 1]), c(52, [3, 3]), c(80, [None, None])],
                         [("efetiva", 0), ("esteril", 0), ("efetiva", 1), ("dividida", None), (None, None)])

    def rodar(self, cfg):
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST}, "liveData": {"matchClock": {"minute": 30, "periodId": "FIRST_HALF", "running": True}, "score": {"home": "0", "away": "0"}}}
        P = {"placar": (0, 0), "idade": 10, "gols": {1.5: {"over": 1.85, "under": 2.0}}, "escanteios": {8.5: {"over": 1.9, "under": 1.9}}, "gols_1t": {}, "h2h": {}, "cantos": (3, 0)}
        K = {"gols": {1.5: {"Over": 2.05, "Under": 1.75}}, "escanteios": {8.5: {"Over": 1.72, "Under": 2.12}}, "gols_1t": {}, "escanteios_1t": {}}
        quase, nada = [], lambda *a, **k: None
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(aovivo, "_liga_de", lambda e: "Premier League"), mock.patch.dict(aovivo.HIST, {7: HIST}, clear=True), \
                mock.patch.object(aovivo.agenda, "pular_futebol", lambda c: False), mock.patch.object(aovivo.agenda, "anotar", nada), mock.patch.object(aovivo, "economia"), mock.patch.object(aovivo, "fotos_cantos"), \
                mock.patch.object(aovivo, "registrar_momento", nada), mock.patch.object(aovivo, "pinnacle_ao_vivo", lambda: {(CASA, FORA): P}), mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K), \
                mock.patch.object(aovivo.acompanhar, "futebol", nada), mock.patch.object(aovivo.sincronia, "recente", lambda *a: False), mock.patch.object(aovivo.sincronia, "diferenca", lambda *a: 10), \
                mock.patch.object(aovivo.contexto, "necessidade", nada), mock.patch.object(aovivo, "perfil_times", nada), mock.patch.object(aovivo, "quase", lambda av, ch, l, f: quase.append(dict(l, filtro=f))):
            return aovivo.checar(cfg, {}, []), quase

    def test_nao_muda_alerta(self):
        com, q_com = self.rodar(CFG)
        sem, q_sem = self.rodar(dict(CFG, posse_sombra=False))
        limpa = lambda ps: [{k: v for k, v in p.items() if k not in ("detectada", "posse_efetiva")} for p in ps]
        self.assertTrue(com and q_com)  # o caso cobre uma alertada e uma quase entrada
        self.assertEqual([t for _, t in com], [t for _, t in sem])
        self.assertEqual(limpa([p for p, _ in com]), limpa([p for p, _ in sem]))
        self.assertEqual(limpa(q_com), limpa(q_sem))
        self.assertTrue(all(p["posse_efetiva"]["posse"] == [80.0, 20.0] for p in [p for p, _ in com] + q_com))
        self.assertFalse([p for p in [p for p, _ in sem] + q_sem if "posse_efetiva" in p])
        with mock.patch.object(posse, "medir", side_effect=ValueError("x")):  # erro na sombra não derruba o alerta
            self.assertEqual([t for _, t in self.rodar(CFG)[0]], [t for _, t in com])

    def test_resumo(self):
        d = posse.medir(HIST)
        P = lambda i, sel, r, merc="totals", **k: {"evento_id": i, "mercado": merc, "selecao": sel, "resultado": r, "odd": 2.0, "ev": 0.05, "detectada": "2026-12-27", "posse_efetiva": d, "casa_time": CASA, "fora_time": FORA, **k}
        t = "\n".join(x for x, _ in posse.resumo(("Alertada", [P(1, "Over 1.5", "ganhou"), P(1, "Over 2.5", "perdeu", ev=0.04), P(2, "Over 2.5", "perdeu"), P(3, FORA, "perdeu", "h2h"),
                                                              P(4, "Over 9.5", "pendente", "escanteios", posse_efetiva=None), {"evento_id": 9}])))
        self.assertIn("Alertada, Over de gols, posse efetiva (55%+ e chute no gol): 1V 1D, +0.00 un, 2 jogo(s)", t)
        self.assertIn("Vitória do time, a bola era do adversário: 0V 1D", t)
        self.assertIn("Over de escanteios, sem dados da ESPN: 0V 0D, +0.00 un, 0 jogo(s), 1 sem green/red", t)
        self.assertIn("nenhuma aposta anotada", posse.resumo(("Quase", []))[-1][0])


if __name__ == "__main__":
    unittest.main()
