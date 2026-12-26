"""Trocação leve alerta (critério 1 dos gols), a regra anterior só anota, e o favorito é o critério 2."""
import json
import unittest
from unittest import mock

import apoio
import aovivo
import prioridade

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
LIGA = next(n for n, k in aovivo.SPORT.items() if k == "soccer_epl")
E = {"event": {"id": 1, "homeName": "A", "awayName": "B", "start": "2027-01-05T14:00:00Z"}}
K = {"gols": {2.5: {"Over": 2.0, "Under": 1.8}}}
P = {"gols": {2.5: {"over": 1.85, "under": 2.0}}}


def mom(c, f, gol=0, verm=0):
    return {"minutos": 10, "verm_c": verm, "verm_f": 0, "chutes_c": c, "chutes_f": f, "gol_c": gol, "gol_f": 0, "cantos_c": 0, "cantos_f": 0}


class Trocacao(unittest.TestCase):
    def rodar(self, m, gc=1, gf=1, minuto=35, cen="dois ataques fortes", precisa=False, av=None, p=P, fav=None):
        self.q, av = [], [] if av is None else av
        with mock.patch.object(aovivo, "quase", lambda a, ch, l, f: self.q.append(f)), mock.patch.object(aovivo, "perfil_times", lambda *a: {"cenario": cen}), mock.patch.object(aovivo, "HIST", {}):
            return [l["selecao"] for l, _ in aovivo._trocacao(CFG, E, LIGA, "A", "B", gc, gf, minuto, K, p, m, {"casa": precisa, "fora": False}, av, fav)]

    def test_leve(self):
        self.assertEqual([aovivo.trocacao_leve(mom(*x)) for x in ((1, 2), (2, 1), (1, 1), (3, 0), (4, 4))], [True, True, False, False, True])
        self.assertFalse(aovivo.trocacao_leve(mom(3, 3, verm=1)))
        self.assertFalse(aovivo.trocacao_leve(None))
        self.assertFalse(aovivo.trocacao_leve(dict(mom(3, 3), chutes_f=None)))

    def test_alerta_sem_precisar_do_resultado(self):
        self.assertEqual((self.rodar(mom(1, 2)), self.q), (["Over 2.5"], []))
        self.assertEqual(self.rodar(mom(1, 2), cen=None), [])                                    # sem times ofensivos nem contexto, não
        self.assertEqual(self.rodar(mom(1, 2), 2, 1), [])                                        # só no empate
        self.assertEqual([len(self.rodar(mom(1, 2), minuto=x)) for x in (14, 15, 70, 71)], [0, 1, 1, 0])
        self.assertEqual(self.rodar(mom(1, 2), p={"gols": {2.5: {"over": 2.1, "under": 1.75}}}), [])   # sem valor na Pinnacle, não

    def test_contexto_basta(self):
        for k in ({"precisa": True}, {"fav": "fora"}):
            self.assertEqual((self.rodar(mom(3, 3), cen=None, **k), self.q), (["Over 2.5"], []))   # sem dados da temporada; a regra antiga não pegaria
        baixo = {"gols": {2.5: {"over": 1.87, "under": 1.97}}}                                      # valor entre 2% e 3%
        self.assertEqual([len(self.rodar(mom(1, 2), p=baixo, **k)) for k in ({}, {"cen": None, "precisa": True})], [1, 0])

    def test_regra_antiga_so_anota(self):
        av = []
        self.assertEqual((self.rodar(mom(1, 2), precisa=True, av=av), self.q), (["Over 2.5"], []))
        self.assertEqual((self.rodar(mom(3, 3), precisa=True, av=av), self.q), ([], ["trocação: regra antiga (modo sombra)"]))   # já alertou: só anota
        self.assertEqual((self.rodar(mom(3, 3), av=av), self.q), ([], []))
        self.assertIn("1|gols|Over|1-1", av)

    def test_ordem_dos_gols(self):
        l = lambda tipo, ev, merc="totals", sel="Over 2.5": ({"tipo": tipo, "mercado": merc, "selecao": sel, "ev": ev}, ["m"])
        troc, fav, comum, canto = l("Trocação", 0.02), l("Jogo aberto", 0.03), l("Gols", 0.09), l("Canto limite", 0.05, "canto_limite", "Over 9.5")
        aovivo._criterio([troc], False)
        aovivo._criterio([fav, canto], True)
        aovivo._criterio([comum], False)
        self.assertEqual([x[0].get("criterio") for x in (troc, fav, comum, canto)], [1, 2, None, None])
        self.assertEqual([x[0]["tipo"] for x in prioridade.ordenar([comum, canto, fav, troc])], ["Trocação", "Canto limite", "Jogo aberto", "Gols"])


if __name__ == "__main__":
    unittest.main()
