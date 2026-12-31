"""bet365 confirmando o alerta da NBA: 1 consulta antes e até 2 depois do envio, só avisa, nunca segura, e o preço dela não vai para a planilha pública."""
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
import nba_pre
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
        movi._FILA.clear()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for m in (mock.patch.object(movi, "ARQ", Path(d.name) / "c.json"), mock.patch.object(movi, "INICIO", datetime.now(timezone.utc) - timedelta(hours=1)), mock.patch.dict(os.environ, {"MOVIODDS_KEY": "segredo"}), mock.patch.object(movi, "_abrir", self.abrir), mock.patch.object(nba_pre, "_chave", lambda: "x"), mock.patch.object(movi.time, "sleep", self.esperas.append),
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

    def test_nao_confirmado_sai_sem_esperar(self):
        p, m = self.rodar(resp(250.5))
        self.assertEqual((p["movi"]["confirma"], self.esperas, len(self.pedidas)), (False, [], 1))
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
        self.assertEqual((p["movi"]["fonte"], p["movi"]["confirma"], self.creditos), ("outras casas", True, [el_vivo.RESERVA]))
        self.assertIn("outras casas confirma", m[-1][0])
        movi._EST.update(ate=0.0)
        self.rodar(resp(250.5))
        self.assertEqual(len(self.creditos), 1)                                # a bet365 respondeu: nenhum crédito
        self.outras = self.outras[:4]
        movi._EST.update(ate=0.0)
        self.assertEqual(self.rodar(OSError())[1], MSG)                        # só 2 casas: não opina

    def test_depois_do_envio_sem_parar_o_monitor(self):
        for fila, virou, n in (([resp()], True, 2), ([resp(250.5)], False, 2)):
            p, _ = self.rodar(resp(250.5), jogo="POR x BKN")
            self.fila, msgs, agora = list(fila), [], [1000.0]
            with mock.patch.object(bot, "enviar", lambda c, m, **k: msgs.append(m)), mock.patch.object(movi.time, "monotonic", lambda: agora[0]):
                movi.depois(CFG, [p])
                self.assertEqual(movi.rodada(CFG), [])                         # cedo demais: segue lendo os jogos
                for _ in range(3):
                    agora[0] += 18
                    movi.rodada(CFG)
            self.assertEqual((len(msgs), p["movi"]["confirma"], p["movi"]["depois"], len(p["movi"]["valores"]), self.esperas, movi._FILA), (0, False, virou, n, [], []))
        p, _ = self.rodar(resp())
        movi.depois(CFG, [p])                                                  # confirmado na 1ª: não gasta mais
        self.assertEqual(movi._FILA, [])

    def test_outras_casas_quando_a_bet365_nao_confirma(self):
        self.outras, msgs = [("A", 245.5), ("B", 246.5), ("C", 246.5)], []
        with mock.patch.object(bot, "enviar", lambda c, m, **k: msgs.append(m)):
            p, _ = self.rodar(resp(250.5), jogo="POR x BKN")
            movi.depois(CFG, [p])
            self.assertEqual((len(msgs), p["movi"]["outras"] > .03, movi.cota()["apoio"], len(self.creditos)), (0, True, 1, 1))
            p, _ = self.rodar(resp(250.5), sport_key=movi.EL)
            movi.depois(CFG, [p])                                              # sem jogo da EuroLeague na agenda, nenhum crédito é dela
            self.assertEqual((len(msgs), len(self.creditos), movi._FILA), (0, 1, [movi._FILA[0]]))
            with mock.patch.dict(el_vivo._AGENDA, {"jogos": [(1, 2026, movi._agora(), "A", "B")]}):
                p, _ = self.rodar(resp(250.5), sport_key=movi.EL, jogo="A x B")
                movi.depois(CFG, [p])
        self.assertEqual((len(msgs), len(self.creditos), movi.cota()["apoio_el"], len(movi._FILA)), (0, 2, 1, 1))     # 2ª opinião pelos créditos: não volta à bet365

    def test_quarenta_por_cento_da_euroleague(self):
        dia = lambda d: (d, 2026, datetime(2027, 1, d, 19, tzinfo=timezone.utc), "A", "B")
        limite = lambda sk: next(n for n in range(99) if movi.ARQ.write_text(json.dumps({**c, "apoio_el" if sk == movi.EL else "apoio": n}), encoding="utf-8") and (
            el_vivo._ODDS.update(resta=self.saldo - n), not movi.pode_apoio(sk))[1])
        with mock.patch.dict(el_vivo._ODDS, {"resta": 500}), mock.patch.object(movi, "_agora", lambda: datetime(2027, 1, 1, 15, tzinfo=timezone.utc)):
            c = movi.cota()
            for jogos, saldo, quer in ((range(1, 13), 505, (16, 9)),           # 12 dias de EuroLeague: 200 créditos dela, 300 da NBA em 31 dias
                                       ((1, 1, 2), 505, (17, 15)),             # só 2 dias: o que não cabe volta para a NBA
                                       ((), 505, (0, 16)), (range(1, 13), 5, (0, 0))):
                self.saldo = saldo
                with mock.patch.dict(el_vivo._AGENDA, {"jogos": [dia(d) for d in jogos]}):
                    self.assertEqual((limite(movi.EL), limite("basketball_nba")), quer, (jogos, saldo))

    def test_creditos_divididos_pelos_dias(self):
        with mock.patch.object(movi, "INICIO", datetime(2026, 12, 30, tzinfo=timezone.utc)), mock.patch.dict(el_vivo._ODDS, {"resta": 500}), \
                mock.patch.object(movi, "_agora", lambda: datetime(2027, 1, 1, 15, tzinfo=timezone.utc)):
            c = movi.cota()
            for usados, quer in ((0, True), (14, True), (15, False)):          # (500 - 5) / 31 dias = 15
                movi.ARQ.write_text(json.dumps({**c, "apoio": usados}), encoding="utf-8")
                el_vivo._ODDS["resta"] = 500 - usados
                self.assertEqual(movi.pode_apoio(), quer, usados)
            el_vivo._ODDS["resta"] = el_vivo.RESERVA
            movi.ARQ.write_text(json.dumps({**c, "apoio": 0}), encoding="utf-8")
            self.assertFalse(movi.pode_apoio())

    def test_sobra_da_euroleague_vai_para_a_nba(self):
        jogos = [(1, 2026, datetime(2027, 1, 1, 19, tzinfo=timezone.utc), "A", "B"), (2, 2026, datetime(2027, 1, 8, 19, tzinfo=timezone.utc), "A", "B")]
        agora = [datetime(2027, 1, 1, 20, tzinfo=timezone.utc)]
        with mock.patch.dict(el_vivo._ODDS, {"resta": 500}), mock.patch.object(movi, "_agora", lambda: agora[0]), mock.patch.dict(el_vivo._AGENDA, {"jogos": jogos}):
            c = movi.cota()
            def nba(n, m):
                el_vivo._ODDS["resta"] = 505 - n - m
                movi.ARQ.write_text(json.dumps({**c, "apoio": n, "apoio_el": m}), encoding="utf-8")
                return movi.pode_apoio()
            self.assertEqual((nba(14, 3), nba(15, 3)), (True, False))          # EuroLeague ainda jogando: só a parte da NBA
            agora[0] = datetime(2027, 1, 1, 22, tzinfo=timezone.utc)
            self.assertEqual((nba(28, 3), nba(29, 3)), (True, False))          # acabou: 15 + os 14 que ela não usou
            agora[0] = datetime(2027, 1, 3, 1, tzinfo=timezone.utc)
            c = {**c, "dia": "2027-01-02"}
            self.assertFalse(nba(17, 0))                                       # dia sem EuroLeague: a parte da NBA

    def test_grava_so_o_campo_movi(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(aovivo, "PLAN_SO", Path(d) / "so.json"), mock.patch.object(aovivo, "PLAN_AV", Path(d) / "av.json"):
            aovivo.PLAN_SO.write_text(json.dumps([{**L, "resultado": "ganhou"}, {**L, "evento_id": "k2"}]), encoding="utf-8")
            aovivo.salvar_movi([{**L, "movi": {"depois": True}}])
            a, b = json.loads(aovivo.PLAN_SO.read_text(encoding="utf-8"))
        self.assertEqual((a["resultado"], a["movi"], "movi" in b), ("ganhou", {"depois": True}, False))

    def test_cota_usa_tudo_e_nunca_passa(self):
        for alertas, minimo in ((48, 840), (100, 850), (150, 850), (2000, 950)):      # noite comum, cheia, alerta demais, disparada
            guardado = {"txt": "{}"}                                         # em memória: são milhares de contagens
            arq = mock.Mock(read_text=lambda **k: guardado["txt"], write_text=lambda x, **k: guardado.update(txt=x))
            with mock.patch.object(movi, "INICIO", datetime(2026, 12, 30, 12, tzinfo=timezone.utc)), mock.patch.object(movi, "ARQ", arq):
                for dia in range(3):
                    with mock.patch.object(movi, "_agora", lambda d=dia: datetime(2026, 12, 30, 23, tzinfo=timezone.utc) + timedelta(days=d)):
                        for _ in range(alertas):
                            if movi.cota()["gastas"] < movi.LIMITE:
                                movi._contar(False)
                        for _ in range(5000):
                            if not movi.sobra():
                                break
                            movi._contar(True)
                    total = json.loads(guardado["txt"])["gastas"]             # de um dia só: não junta com o de ontem
                    self.assertTrue(minimo <= total <= movi.LIMITE, (alertas, total))
                guardado["txt"] = json.dumps({**json.loads(guardado["txt"]), "pinn": {"n": 7}})
                with mock.patch.object(movi, "_agora", lambda: datetime(2027, 1, 30, 13, tzinfo=timezone.utc)):
                    c = movi.cota()
                self.assertEqual((c["gastas"], c["pinn"]), (0, {"n": 7}))      # dia novo, sem zerar a conta da PinnOdds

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
