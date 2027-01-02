"""Linha da Pinnacle que contradiz as vizinhas não vira valor (Al-Faisaly -1.5, 02/01/2027)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import copy
import io
import unittest
from unittest import mock

import coletor
import escada_pin
import teste_fontes as base

HCP = {-.5: (2.43, 1.57), -.75: (2.89, 1.42), -1.5: (3.6, 1.3), -.25: (2.11, 1.76), 0.: (1.79, 2.08), .25: (1.57, 2.46)}
RANGERS = {-1.75: (3.82, 1.277), -1.5: (3.09, 1.384), -1.25: (2.77, 1.471), -1.: (2.43, 1.595), -.75: (2.04, 1.84), -.5: (1.806, 2.06), -.25: (1.574, 2.46), 0.: (1.344, 3.31)}
jogo = lambda h, t=(), r=None: {"h2h": r or {}, "totals": {l: {"over": a, "under": b} for l, (a, b) in dict(t).items()}, "spreads": {l: {"home": a, "away": b} for l, (a, b) in h.items()}}
tortas = lambda j: {m: list(ls) for m, ls in escada_pin.tortas(j, coletor._shin).items()}


class Escada(unittest.TestCase):
    def test_al_faisaly(self):
        j = jogo(HCP)
        antes = copy.deepcopy(j)
        novo, fora = escada_pin.limpar(j, coletor._shin)
        self.assertEqual(fora, {"spreads": [-1.5]})
        self.assertEqual(set(novo["spreads"]), set(HCP) - {-1.5})
        self.assertAlmostEqual(novo["_prevista"]["spreads"][-1.5], 1 / 5.2, delta=.02)      # ~5,2 de odd justa, pelas vizinhas
        self.assertEqual(j, antes)                     # a cópia da leitura não muda

    def test_linhas_boas_ficam(self):
        j = jogo(RANGERS)
        self.assertEqual(tortas(j), {"totals": [], "spreads": []})
        self.assertIs(escada_pin.limpar(j, coletor._shin)[0], j)

    def test_gols(self):
        bons = {1.5: (1.30, 3.60), 2.: (1.52, 2.55), 2.5: (1.95, 1.93), 3.: (2.70, 1.47), 3.5: (3.45, 1.32)}
        self.assertEqual(tortas(jogo({}, bons))["totals"], [])
        self.assertEqual(tortas(jogo({}, {**bons, 3.: (2.05, 1.80)}))["totals"], [3.])

    def test_sem_vizinhas_nada_sai(self):
        for h in ({}, {-1.5: (3.6, 1.3)}, {-1.5: (3.6, 1.3), -.5: (2.43, 1.57)}):
            self.assertEqual(tortas(jogo(h)), {"totals": [], "spreads": []})

    def test_1x2_serve_de_vizinho(self):
        r = {"home": 2.43, "draw": 3.35, "away": 2.75}
        self.assertEqual(tortas(jogo({-1.5: (3.6, 1.3)}, r=r))["spreads"], [-1.5])
        self.assertEqual(tortas(jogo({-1.5: (4.9, 1.17)}, r=r))["spreads"], [])


class NoColetor(unittest.TestCase):
    """O caminho inteiro: da resposta da API-Football à lista de apostas."""
    setUp, api = base.Fontes.setUp, base.Fontes.api

    def buscar(self, **mais):
        x = copy.deepcopy(base.PRE)
        for b in x["bookmakers"]:
            b["bets"] = [m for m in b["bets"] if m["id"] not in (1, 4)]
            if b["name"] in ("Pinnacle", "Bet365"):
                pr = HCP if b["name"] == "Pinnacle" else {**HCP, -1.5: (4.5, 1.22), -.75: (2.72, 1.60)}
                b["bets"].append({"id": 4, "name": "Asian Handicap", "values": [{"value": f"{n} {l:+g}", "odd": str(o)} for l, par in pr.items() for n, o in zip(("Home", "Away"), par)]})
        cfg = {**base.CFG, "ev_minimo": .02, "agenda_ligas": False, **mais}
        with mock.patch.object(base, "PRE", x), contextlib.redirect_stdout(io.StringIO()) as s:
            ap, _, erros = coletor.buscar_gratis(cfg, so_hoje=False, so_ligas=["Primeira Liga"])
        self.assertEqual(erros, [])
        self.ap = {a["selecao"].split()[-1]: a for a in ap if a["mercado"] == "spreads"}
        return [a["selecao"] for a in ap if a["mercado"] == "spreads" and a["selecao"].endswith(" -1.5")], s.getvalue()

    def test_torta_nao_vira_aposta(self):
        ap, log = self.buscar()
        self.assertEqual(ap, [])
        self.assertIn("linha torta", log)

    def test_vizinha_de_quarto_segue(self):
        """O corte do -1.5 não leva o +0.75 junto: a devolução sai da chance prevista."""
        self.buscar()
        com = self.ap["+0.75"]
        self.assertEqual((com["odd"], com["casa"]), (1.60, "Bet365"))
        self.buscar(escada_pinnacle=False)
        self.assertAlmostEqual(com["ev"], self.ap["+0.75"]["ev"], delta=.01)

    def test_desligada_sai_como_antes(self):
        self.assertEqual(len(self.buscar(escada_pinnacle=False)[0]), 1)


if __name__ == "__main__":
    unittest.main()
