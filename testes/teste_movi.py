"""bet365 confirmando o alerta da NBA: até 2 consultas, só avisa, nunca segura, e o preço dela não vai para a planilha pública."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import unittest
from unittest import mock

import aovivo
import coletor
import fluxo
import movi
import teste_so_telegram as base

CFG = {**base.CFG, "movi_confirma": True, "movi_minimo": .01}
L = {"sport_key": "basketball_nba", "evento_id": "k1", "casa_time": "Portland Trail Blazers", "fora_time": "Brooklyn Nets", "mercado": "totals", "selecao": "Under 248.5", "casa": "Betano",
     "odd": 1.847, "quartos": 3.0}
MSG = [("alerta", True)]


def resp(total=246.5, hcp=-10.5, visto="2026-12-30T04:57:20Z", susp=None, casa="POR Trail Blazers"):
    q = lambda m, s, h, o: {"group_id": "112", "line": m, "side": s, "handicap": h, "odds_dec": o, "suspended": susp}
    return {"server_time": "2026-12-30T04:57:32.1234Z", "matches": [{"home": casa, "away": "BKN Nets", "in_play": True, "last_live_seen": visto, "quotes": [
        q("Total", "Over", str(total), 1.8696), q("Total", "Under", str(total), 1.8696), q("Line", "BKN Nets", f"{-hcp:+}", 1.8696), q("Line", casa, f"{hcp:+}", 1.8696)]}]}


class Movi(unittest.TestCase):
    def setUp(self):
        self.fila, self.esperas, self.gravado = [], [], []
        movi._EST.update(feitas=0, ate=0.0)
        for m in (mock.patch.dict(os.environ, {"MOVIODDS_KEY": "segredo"}), mock.patch.object(movi, "_abrir", self.abrir), mock.patch.object(movi.time, "sleep", self.esperas.append),
                  mock.patch.object(fluxo, "bet365", lambda *a: self.gravado.append(a)), mock.patch.dict(coletor._SAUDE, {}, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def abrir(self):
        x = self.fila.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def rodar(self, *fila, **k):
        self.fila, linha = list(fila), {**L, **k}
        return linha, movi.confirmar(CFG, linha, MSG)

    def test_confirmou_na_primeira_sai_na_hora(self):
        p, m = self.rodar(resp())
        self.assertEqual((p["movi"]["confirma"], self.esperas, movi._EST["feitas"]), (True, [], 1))
        self.assertAlmostEqual(p["movi"]["valores"][0], .08, delta=.03)      # em 30/12, pela bet365 de verdade: +8,6%
        self.assertIn("✅", m[-1][0])

    def test_segunda_consulta_confirma_ou_nao(self):
        p, _ = self.rodar(resp(250.5), resp())
        self.assertEqual((p["movi"]["confirma"], len(p["movi"]["valores"]), self.esperas), (True, 2, [movi.ESPERA]))
        p, m = self.rodar(resp(250.5), resp(250.5))
        self.assertIs(p["movi"]["confirma"], False)
        self.assertEqual((len(m), "⚠️" in m[-1][0]), (2, True))                # avisa, não segura

    def test_lados_e_handicap(self):
        v = lambda sel, merc="totals", **k: movi.valor(movi.preco(resp(**k), L["casa_time"], L["fora_time"], merc), {**L, "mercado": merc, "selecao": sel, "odd": 1.9})
        self.assertGreater(v("Under 248.5"), 0)
        self.assertLess(v("Over 248.5"), 0)
        self.assertGreater(v("Portland Trail Blazers -7.5", "spreads"), 0)
        self.assertLess(v("Brooklyn Nets +7.5", "spreads"), 0)
        self.assertGreater(v("Brooklyn Nets +13.5", "spreads"), 0)
        self.assertAlmostEqual(v("Portland Trail Blazers -10.5", "spreads"), -.05, places=6)   # mesma linha: metade de 1,90

    def test_sem_preco_nao_opina(self):
        for r in (resp(susp=True), resp(visto="2026-12-30T04:55:00Z"), resp(casa="LA Lakers"), {"matches": []}):
            p, m = self.rodar(r, r)
            self.assertEqual((p["movi"]["confirma"], m), (None, MSG))

    def test_falha_recusa_teto_e_sem_chave(self):
        erro = OSError("segredo")
        erro.code = 429
        p, m = self.rodar(erro)
        self.assertEqual((m, "movi" in p, self.esperas), (MSG, False, []))
        self.assertEqual((self.rodar()[1], coletor._SAUDE[movi.NOME]["recusas"]), (MSG, 1))     # descansa: não tenta de novo
        movi._EST.update(feitas=movi.TETO, ate=0.0)
        self.assertEqual(self.rodar()[1], MSG)
        with mock.patch.dict(os.environ, {"MOVIODDS_KEY": ""}):
            self.assertEqual(self.rodar()[1], MSG)

    def test_so_nba_e_so_com_a_config(self):
        self.assertEqual(self.rodar(sport_key="basketball_euroleague")[1], MSG)
        self.assertEqual(movi.confirmar({}, dict(L), MSG), MSG)
        self.assertEqual(movi._EST["feitas"], 0)


class NoAlerta(base.SoTelegram):
    """O caminho inteiro (e os testes de antes, de novo): sai no Telegram com o aviso, mesmo sem confirmar."""

    def test_nao_confirmado_sai_e_o_preco_nao_fica_publico(self):
        movi._EST.update(feitas=0, ate=0.0)
        p = base.aposta("basketball_nba", casa_time="Portland Trail Blazers", fora_time="Brooklyn Nets", selecao="Under 248.5", quartos=3.0)
        with mock.patch.dict(os.environ, {"MOVIODDS_KEY": "x"}), mock.patch.object(movi, "_abrir", lambda: resp(251.5)), mock.patch.object(movi.time, "sleep", lambda s: None):
            self.assertEqual(len(aovivo.despachar(CFG, [(p, [("nba", True)])], [])), 1)
        self.assertIn("não confirma", self.msgs[0][-1][0])
        salvo = self.ler(self.so)[0]
        self.assertIs(salvo["movi"]["confirma"], False)
        self.assertNotIn("251.5", json.dumps(salvo))


if __name__ == "__main__":
    unittest.main()
