"""bet365 confirmando o alerta da NBA: 2 consultas antes e 1 depois do envio, só avisa, nunca segura, e o preço dela não vai para a planilha pública."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aovivo
import bot
import coletor
import el_vivo
import fluxo
import movi
import nba_creditos
import teste_so_telegram as base

CFG = {**base.CFG, "movi_confirma": True, "movi_minimo": .03, "movi_apoio": True}
L = {"sport_key": "basketball_nba", "evento_id": "k1", "casa_time": "Portland Trail Blazers", "fora_time": "Brooklyn Nets", "mercado": "totals", "selecao": "Under 248.5", "casa": "Betano",
     "odd": 1.847, "quartos": 3.0}
MSG = [("alerta", True)]


def resp(total=246.5, hcp=-10.5, visto="2026-12-30T04:57:20Z", susp=None, casa="POR Trail Blazers"):
    q = lambda m, s, h, o: {"group_id": "112", "line": m, "side": s, "handicap": h, "odds_dec": o, "suspended": susp}
    return {"server_time": "2026-12-30T04:57:32.1234Z", "matches": [{"home": casa, "away": "BKN Nets", "in_play": True, "last_live_seen": visto, "quotes": [
        q("Total", "Over", str(total), 1.8696), q("Total", "Under", str(total), 1.8696), q("Line", "BKN Nets", f"{-hcp:+}", 1.8696), q("Line", casa, f"{hcp:+}", 1.8696)]}]}


class Movi(unittest.TestCase):
    def setUp(self):
        self.fila, self.esperas, self.gravado, self.creditos, self.outras, self.pedidas = [], [], [], [], [], []
        movi._EST.update(ate=0.0)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (mock.patch.object(movi, "ARQ", Path(d.name) / "c.json"), mock.patch.object(movi, "INICIO", datetime.now(timezone.utc) - timedelta(hours=1)), mock.patch.dict(os.environ, {"MOVIODDS_KEY": "segredo"}), mock.patch.object(movi, "_abrir", self.abrir), mock.patch.object(movi.time, "sleep", self.esperas.append),
                  mock.patch.object(fluxo, "bet365", lambda *a: self.gravado.append(a)), mock.patch.dict(coletor._SAUDE, {}, clear=True), mock.patch.object(el_vivo, "_casas", self.casas)):
            m.start()
            self.addCleanup(m.stop)

    def casas(self, copia, sk, merc, nome, reserva):
        self.creditos.append(reserva)
        return [(n, {"1": {"casa": L["casa_time"], "fora": L["fora_time"], "totals": {l: {"over": 1.87, "under": 1.87}}}}) for n, l in self.outras]

    def abrir(self, sk):
        self.pedidas.append(sk)
        x = self.fila.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def rodar(self, *fila, **k):
        self.fila, linha = list(fila), {**L, **k}
        return linha, movi.confirmar(CFG, linha, MSG)

    def test_confirmou_na_primeira_sai_na_hora(self):
        p, m = self.rodar(resp())
        self.assertEqual((p["movi"]["confirma"], self.esperas, movi.cota()["gastas"]), (True, [], movi.JA + 1))
        self.assertAlmostEqual(p["movi"]["valores"][0], .08, delta=.03)      # em 30/12, pela bet365 de verdade: +8,6%
        self.assertIn("✅", m[-1][0])

    def test_segunda_consulta_confirma_ou_nao(self):
        p, _ = self.rodar(resp(250.5), resp())
        self.assertEqual((p["movi"]["confirma"], len(p["movi"]["valores"]), self.esperas), (True, 2, [movi.ESPERA]))
        p, m = self.rodar(resp(250.5), resp(250.5))
        self.assertIs(p["movi"]["confirma"], False)
        self.assertEqual((len(m), "⚠️" in m[-1][0]), (2, True))                # avisa, não segura

    def test_lados_e_handicap(self):
        v = lambda sel, merc="totals", **k: (lambda p: movi.valor(movi.centro(movi.preco(resp(**k), L["casa_time"], L["fora_time"], merc), p), p))({**L, "mercado": merc, "selecao": sel, "odd": 1.9})
        self.assertGreater(v("Under 248.5"), 0)
        self.assertLess(v("Over 248.5"), 0)
        self.assertGreater(v("Portland Trail Blazers -7.5", "spreads"), 0)
        self.assertLess(v("Brooklyn Nets +7.5", "spreads"), 0)
        self.assertGreater(v("Brooklyn Nets +13.5", "spreads"), 0)
        self.assertAlmostEqual(v("Portland Trail Blazers -10.5", "spreads"), -.05, places=6)   # mesma linha: metade de 1,90

    def test_sem_preco_nao_opina(self):
        for r in (resp(susp=True), resp(visto="2026-12-30T04:55:00Z"), resp(casa="LA Lakers"), {"matches": []}):
            p, m = self.rodar(r, r)
            self.assertEqual(("movi" in p, m), (False, MSG))

    def test_falha_recusa_teto_e_sem_chave(self):
        erro = OSError("segredo")
        erro.code = 429
        p, m = self.rodar(erro)
        self.assertEqual((m, "movi" in p, self.esperas), (MSG, False, []))
        self.assertEqual((self.rodar()[1], coletor._SAUDE[movi.NOME]["recusas"]), (MSG, 1))     # descansa: não tenta de novo
        movi._EST.update(ate=0.0)
        movi.ARQ.write_text(json.dumps({**movi.cota(), "gastas": movi.LIMITE}), encoding="utf-8")
        self.assertEqual(self.rodar()[1], MSG)
        with mock.patch.dict(os.environ, {"MOVIODDS_KEY": ""}):
            self.assertEqual(self.rodar()[1], MSG)

    def test_apoio_da_the_odds_api(self):
        self.outras = [("Betano", 260.5), ("Unibet", 246.5), ("Unibet (Suécia)", 246.5), ("Betway", 245.5), ("Coolbet", 246.5)]      # a casa do alerta não julga a si mesma
        p, m = self.rodar(OSError("fora do ar"))
        self.assertEqual((p["movi"]["fonte"], p["movi"]["confirma"], self.creditos), ("outras casas", True, [el_vivo.RESERVA + nba_creditos.guardar()]))
        self.assertIn("outras casas confirma", m[-1][0])
        movi._EST.update(ate=0.0)
        self.rodar(resp(250.5), resp(250.5))
        self.assertEqual(len(self.creditos), 1)                                # a bet365 respondeu: nenhum crédito
        self.outras = self.outras[:4]
        movi._EST.update(ate=0.0)
        self.assertEqual(self.rodar(OSError())[1], MSG)                        # só 2 casas: não opina

    def test_terceira_depois_do_envio(self):
        for total, avisos in ((246.5, 1), (250.5, 0)):
            p, _ = self.rodar(resp(250.5), resp(250.5), jogo="POR x BKN")
            self.fila, msgs = [resp(total)], []
            with mock.patch.object(bot, "enviar", lambda c, m, **k: msgs.append(m)):
                movi.terceira(CFG, [p])
            self.assertEqual((len(msgs), p["movi"]["confirma"], p["movi"]["terceira"], len(p["movi"]["valores"])), (avisos, False, bool(avisos), 3))
        p, _ = self.rodar(resp())
        movi.terceira(CFG, [p])                                                # confirmado na 1ª: não gasta mais
        self.assertEqual((len(p["movi"]["valores"]), self.fila), (1, []))

    def test_euroleague(self):
        el = {"sport_key": movi.EL, "casa_time": "Virtus Bologna", "fora_time": "Real Madrid Baloncesto", "mercado": "spreads", "selecao": "Real Madrid Baloncesto -2.5", "odd": 1.9}
        r = resp(hcp=6.5)
        r["matches"].append({**r["matches"][0], "home": "Virtus Bologna", "away": "Real Madrid", "quotes": [{**q, "side": {"POR Trail Blazers": "Virtus Bologna", "BKN Nets": "Real Madrid"}.get(q["side"], q["side"])} for q in r["matches"][0]["quotes"]]})
        p, _ = self.rodar(r, **el)
        self.assertEqual((p["movi"]["confirma"], self.pedidas), (True, [movi.EL]))
        for merc, sel in (("spreads", "Real Madrid Baloncesto -6.5"), ("totals", "Over 246.5"), ("totals", "Under 246.5")):   # mesma linha da bet365: metade de 1,90
            linha = {**L, **el, "mercado": merc, "selecao": sel}
            self.assertAlmostEqual(movi.valor(movi.centro(movi.preco(r, el["casa_time"], el["fora_time"], merc, movi.EL), linha), linha), -.05, places=6)
        self.assertIsNone(movi.preco(resp(), el["casa_time"], el["fora_time"], "spreads", movi.EL))   # jogo errado não serve

    def test_cota_usa_tudo_e_nunca_passa(self):
        for alertas, minimo in ((48, 4850), (0, 4700), (150, 4850)):          # noite cheia, sem alerta nenhum, alerta demais
            guardado = {"txt": "{}"}                                         # em memória: são milhares de contagens
            arq = mock.Mock(read_text=lambda **k: guardado["txt"], write_text=lambda x, **k: guardado.update(txt=x))
            with mock.patch.object(movi, "INICIO", datetime(2026, 12, 30, tzinfo=timezone.utc)), mock.patch.object(movi, "ARQ", arq):
                for dia in range(30):
                    with mock.patch.object(movi, "_agora", lambda d=dia: datetime(2026, 12, 30, 23, tzinfo=timezone.utc) + timedelta(days=d)):
                        for _ in range(alertas):
                            if movi.cota()["gastas"] < movi.LIMITE:
                                movi._contar(False)
                        for _ in range(5000):
                            if not movi.sobra():
                                break
                            movi._contar(True)
                total = json.loads(guardado["txt"])["gastas"]
                self.assertTrue(minimo <= total <= movi.LIMITE, (alertas, total))
                with mock.patch.object(movi, "_agora", lambda: datetime(2027, 1, 30, tzinfo=timezone.utc)):
                    self.assertEqual(movi.cota()["gastas"], 0)                # ciclo novo

    def test_nomes_da_euroleague(self):
        for nosso, deles in (("Anadolu Efes Istanbul", "Anadolu Efes"), ("FC Barcelona", "Barcelona"), ("FC Bayern Munich", "Bayern Munich"), ("Besiktas Fuzul Istanbul", "Besiktas"),
                             ("LDLC ASVEL Villeurbanne", "Asvel Lyon-Villeurbanne"), ("Olympiacos Piraeus", "Olympiacos"), ("Virtus Bologna", "Virtus Bologna"), ("Armani Olimpia Milan", "Milano"),
                             ("Paris Basketball", "Paris"), ("Crvena Zvezda Meridianbet Belgrade", "Crvena Zvezda")):
            self.assertTrue(movi._mesmo(movi.EL, nosso, deles), (nosso, deles))

    def test_so_basquete_e_so_com_a_config(self):
        self.assertEqual(self.rodar(sport_key="soccer_epl")[1], MSG)
        self.assertEqual(movi.confirmar({}, dict(L), MSG), MSG)
        self.assertEqual(self.pedidas, [])


class NoAlerta(base.SoTelegram):
    """O caminho inteiro (e os testes de antes, de novo): sai no Telegram com o aviso, mesmo sem confirmar."""

    def test_nao_confirmado_sai_e_o_preco_nao_fica_publico(self):
        movi._EST.update(ate=0.0)
        p = base.aposta("basketball_nba", casa_time="Portland Trail Blazers", fora_time="Brooklyn Nets", selecao="Under 248.5", quartos=3.0)
        with mock.patch.dict(os.environ, {"MOVIODDS_KEY": "x"}), mock.patch.object(movi, "_abrir", lambda sk: resp(251.5)), mock.patch.object(movi, "ARQ", self.av.parent / "c.json"), mock.patch.object(movi.time, "sleep", lambda s: None):
            self.assertEqual(len(aovivo.despachar(CFG, [(p, [("nba", True)])], [])), 1)
        self.assertIn("não confirma", self.msgs[0][-1][0])
        salvo = self.ler(self.so)[0]
        self.assertIs(salvo["movi"]["confirma"], False)
        self.assertNotIn("251.5", json.dumps(salvo))


if __name__ == "__main__":
    unittest.main()
