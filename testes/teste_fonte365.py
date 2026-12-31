"""bet365 como fonte de alerta: só no total da NBA e no handicap da EuroLeague, só com valor à vista, sem preço dela em lugar público, e crédito da The Odds API só na dúvida."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aovivo
import bot
import coletor
import cota_propline
import el_vivo
import fluxo
import fontes
import fonte365
import movi
import nba_pre
import propline
import teste_caca
import teste_el_creditos as el
import teste_movi
import teste_nba_creditos as nba
import teste_so_telegram as so

NBA = "basketball_nba"


def resposta(casa, fora, merc, linha, a, b, idade=4):
    t = datetime(2027, 1, 6, 2, 0, 30, tzinfo=timezone.utc)
    lado = ("Over", "Under") if merc == "totals" else (casa, fora)
    q = lambda s, h, o: {"group_id": "112", "line": "Total" if merc == "totals" else "Line", "side": s, "handicap": h, "odds_dec": o}
    return {"server_time": t.isoformat(), "matches": [{"home": casa, "away": fora, "in_play": True, "last_live_seen": (t - timedelta(seconds=idade)).isoformat(),
                                                       "quotes": [q(lado[0], linha, a), q(lado[1], linha if merc == "totals" else -linha, b)]}]}


class Limpo:
    """Estado limpo, cota própria e a bet365 de mentira."""
    def preparar(self):
        self.d, self.lidas, self.privado = None, [], []
        for x in (fonte365._LIDO, fonte365._EV, fonte365._REAL, movi._FILA, movi._COPIA):
            x.clear()
        movi._EST.update(ate=0.0)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for m in (mock.patch.object(movi, "ARQ", Path(t.name) / "c.json"), mock.patch.object(movi, "INICIO", datetime.now(timezone.utc) - timedelta(hours=1)), mock.patch.dict(os.environ, {"MOVIODDS_KEY": "segredo"}),
                  mock.patch.object(movi, "_abrir", self.abrir), mock.patch.object(fluxo, "bet365", lambda *a: self.privado.append(a)), mock.patch.dict(coletor._SAUDE, {}, clear=True)):
            m.start()
            self.addCleanup(m.stop)

    def abrir(self, sk):
        self.lidas.append(sk)
        return self.d


class NBA365(Limpo, nba.Vivo):
    for _n in [x for x in dir(nba.Vivo) if x.startswith("test_")]:
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.preparar()
        self.odd, self.d = (1.80, 1.95), resposta("TOR Raptors", "DEN Nuggets", "totals", 224.5, 1.95, 1.87)     # a Unibet paga pouco; a bet365 paga bem

    def test_alerta_com_a_odd_fresca(self):
        (p, msg), = self.volta(42.1)
        txt = " ".join(t for t, _ in msg)
        self.assertEqual((p["casa"], p["selecao"], self.lidas), ("bet365", "Over 224.5", [NBA]))
        self.assertIn("@ 1.95 (bet365)", txt)                                  # no Telegram, a odd de verdade
        self.assertNotIn("⏱️", txt)
        self.assertTrue(p["odd_minima"] and p["odd"] < 1.95 and p["ev"] == self.cfg["nba_total_ev"], p)
        self.assertNotIn("1.95", json.dumps(p))                                # na aposta que vai para o repositório público, não
        self.assertEqual((fonte365.real(p)["odd"], self.privado[0][0]["odd"]), (1.95, 1.95))

    def test_mesma_conta_e_mesmos_limites(self):
        for a, b in ((1.80, 1.95), (3.4, 1.3)):                                # sem valor; e valor demais (acima de 15%)
            self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", 224.5, a, b)
            self.assertEqual(self.volta(42.1), [])
            for x in (nba.n._LIDAS, nba.n._FIM, fonte365._LIDO):
                x.clear()

    def test_desligada_ou_com_erro_nada_muda(self):
        self.cfg["movi_fonte"] = False
        self.assertEqual((self.volta(42.1), self.lidas), ([], []))
        self.cfg["movi_fonte"], self.d = True, {"matches": 7}
        nba.n._LIDAS.clear()
        self.assertEqual(self.volta(42.1), [])

    def test_a_melhor_odd_ganha(self):
        self.odd = (2.0, 1.83)
        (p, _), = self.volta(42.1)
        self.assertEqual(p["casa"], "Unibet")


class SemPropLine(NBA365):
    """A PropLine acabou: a bet365 segue olhando o total a cada volta, sem crédito da The Odds API."""
    for _n in [x for x in dir(NBA365) if x.startswith("test_")]:
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        m = mock.patch.object(fonte365, "_direta", self.direta)
        m.start()
        self.addCleanup(m.stop)

    def direta(self, sk):
        if self.d:
            fonte365._LIDO[sk] = time.monotonic(), self.d, datetime.now(timezone.utc)
        return bool(self.d)

    def test_alerta_fora_das_marcas(self):
        for dec in (30, 38):                                                   # antes dos 36 e entre duas marcas
            self.av.clear()
            achou = [self.preco(o, dec) for o in (1.75, 1.85, 1.95, 2.05, 2.15, 2.3)]
            self.assertIn(1, achou, dec)
        self.assertEqual((self.pagas, self.lidas), ([], []))                   # nem crédito nem consulta

    def preco(self, over, dec):
        self.av.clear()
        linha = round(sum(nba.n.projetar(self.cfg, nba.C, nba.F, dec, 100, 98))) - .5      # perto da nossa projeção
        self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", linha, over, 1.7)
        r = self.volta(dec)
        self.assertTrue(all(p["casa"] == "bet365" and p["mercado"] == "totals" for p, _ in r))
        return len(r)

    def test_sem_a_ligacao_direta_pergunta_antes_dos_36(self):
        with mock.patch.object(fonte365, "_direta", lambda sk: False):
            for fut, gastas, quer in ((0, 0, 1), (500, 0, 1), (0, movi.LIMITE - movi.POR_DIA, 0)):      # futebol parado ou no teto: ainda há cota; dia gasto: não
                fonte365._LIDO.clear()
                self.lidas.clear()
                c = movi.cota()
                c.update(fut=fut, gastas=gastas)
                movi.ARQ.write_text(json.dumps(c), encoding="utf-8")
                self.volta(30)
                self.assertEqual((len(self.lidas), self.pagas), (quer, []), (fut, gastas))

    def test_o_que_o_futebol_nao_usa_e_do_basquete(self):
        c = movi.cota()
        for fut in (0, 133, movi.TETO_FUT):
            self.assertEqual(movi.livres({**c, "fut": fut, "gastas": 0}), movi.LIMITE - movi.POR_DIA - fut)
        self.assertEqual(c["pode"], movi.LIMITE - movi.POR_DIA)                # o limite próprio do basquete não desconta o teto do futebol

    def test_um_por_jogo(self):
        over = next(o for o in (1.75, 1.85, 1.95, 2.05, 2.15, 2.3) if self.preco(o, 38))
        self.assertTrue(over and self.av)
        self.assertEqual(self.volta(38.3), [])

    def test_sem_preco_dela_nao_gasta_nem_alerta(self):
        self.d = None
        self.assertEqual((self.volta(30), self.volta(38), self.pagas), ([], [], []))

    def test_espera_o_relogio_como_sempre(self):
        with mock.patch.object(nba.n, "segurar", lambda *a: True):
            self.assertEqual([self.preco(o, 38) for o in (1.85, 1.95, 2.05, 2.15)], [0] * 4)


class EL365(Limpo, el.Creditos):
    for _n in [x for x in dir(el.Creditos) if x.startswith("test_")]:
        locals()[_n] = None

    def test_handicap(self):
        self.preparar()
        self.odd, self.d = (2.12, 1.72), resposta("Real Madrid", "Dubai Basketball", "spreads", -4.5, 2.35, 1.62)
        (p, msg), = self.volta(30)
        self.assertEqual((p["casa"], p["selecao"], self.lidas, p["odd_minima"]), ("bet365", "Real Madrid -4.5", [movi.EL], True))
        self.assertIn("@ 2.35 (bet365)", " ".join(t for t, _ in msg))
        self.assertNotIn("2.35", json.dumps(p))


def com_placar(d, placar, minuto=5, seg=54, **k):
    d["matches"][0].update(score=placar, clock={"min": minuto, "sec": seg, "ticking": False, "ref": d["server_time"], **k})
    return d


class Placar(Limpo, unittest.TestCase):
    """O placar da bet365 só entra quando está à frente do nosso; qualquer dúvida, vale o nosso."""
    def setUp(self):
        self.preparar()

    def ve(self, placar, nosso=(42.0, 100, 98), cfg=True, passou=0, **k):
        d = com_placar(resposta("POR Trail Blazers", "BKN Nets", "totals", 224.5, 1.9, 1.9, k.pop("idade", 4)), placar, **k)
        fonte365._LIDO[NBA] = time.monotonic() - passou, d, None
        return fonte365.frente({"movi_placar": cfg}, NBA, "Portland Trail Blazers", "Brooklyn Nets", *nosso, 12)

    def test_a_frente(self):
        self.assertEqual(self.ve("103-98", minuto=5, seg=30), (42.5, 103, 98))
        self.assertEqual(self.ve("100-100", (35.9, 100, 98), minuto=11, seg=45), (36.25, 100, 100))      # virou o quarto antes do nosso
        self.assertEqual(self.ve("103-98", minuto=9, seg=0), (42.0, 103, 98))                             # relógio que não encaixa: placar dela, minuto nosso
        self.assertEqual(self.ve("103-98", minuto=None), (42.0, 103, 98))

    def test_relogio_andando(self):
        self.assertAlmostEqual(self.ve("103-98", minuto=5, seg=30, ticking=True, ref="2027-01-06T02:00:15Z")[0], 42.75)

    def test_na_duvida_vale_o_nosso(self):
        for p, k in (("100-98", {}), ("99-98", {}), ("98-103", {}), ("120-98", {}), ("", {}), (None, {}), ("x", {}), ("103-98", {"cfg": False}), ("103-98", {"passou": 70}), ("103-98", {"idade": 90})):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertIsNone(self.ve(p, **k), (p, k))


class PlacarNBA(NBA365):
    for _n in [x for x in dir(NBA365) if x.startswith("test_")]:
        locals()[_n] = None

    def com(self, pontos, minuto=5, seg=54, **k):
        """Um alerta com o placar da bet365 `pontos` à frente do nosso, na casa e fora."""
        import nba_creditos as n
        visto, dentro = [], n._com_preco
        def espia(cfg, e, d, c, f, *a, **kk):
            visto.append((round(d, 2), c, f))
            r = dentro(cfg, e, d, c, f, *a, **kk)
            if len(visto) == 1 and self.d:
                com_placar(self.d, f"{c + pontos[0]}-{f + pontos[1]}", minuto, seg)
            return r
        with mock.patch.object(n, "_com_preco", espia):
            r = self.volta(42.1, **k)
        return r, visto

    def test_sem_placar_dela_o_under_sairia(self):
        self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", 228.5, 1.75, 2.08)
        r, v = self.com((0, 0))
        self.assertEqual(([p["selecao"] for p, _ in r], len(v)), (["Under 228.5"], 1))

    def test_valor_falso_nao_sai(self):
        self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", 228.5, 1.75, 2.08)
        r, v = self.com((2, 1))
        self.assertEqual((r, v[1][1] - v[0][1], v[1][2] - v[0][2]), ([], 2, 1))

    def test_nas_outras_casas_so_derruba(self):
        """A odd da Unibet ainda não andou com a cesta: o placar novo sozinho não cria valor nela."""
        self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", 228.5, 1.75, 2.08)
        r, v = self.com((2, 0))
        self.assertEqual((r, len(v)), ([], 2))

    def test_mensagem_com_o_placar_novo(self):
        self.d = resposta("TOR Raptors", "DEN Nuggets", "totals", 226.5, 1.95, 1.87)
        r, v = self.com((2, 0))
        (p, msg), = r
        c, f = v[-1][1:]
        self.assertEqual((p["placar_alerta"], c - v[0][1]), (f"{c} x {f}", 2))
        self.assertIn(f" {c}x{f} ", " ".join(t for t, _ in msg))
        self.assertEqual(len(self.lidas), 1)                                   # nenhuma consulta a mais


class PlacarEL(EL365):
    test_handicap = None

    def test_refaz_com_o_placar_dela(self):
        self.preparar()
        import el_vivo as e
        dentro, visto = e._com_preco, []
        def espia(cfg, j, d, c, f, *a):
            visto.append((c, f))
            r = dentro(cfg, j, d, c, f, *a)
            com_placar(self.d, f"{visto[0][0]}-{visto[0][1] + 6}", 9, 50)
            return r
        self.odd, self.d = (2.12, 1.72), resposta("Real Madrid", "Dubai Basketball", "spreads", -4.5, 2.35, 1.62)
        with mock.patch.object(e, "_com_preco", espia):
            r = self.volta(30)
        self.assertEqual((visto[1][1] - visto[0][1], len(visto), len(self.lidas)), (6, 2, 1))
        self.assertNotIn("Real Madrid -4.5", [p["selecao"] for p, _ in r])     # com 6 pontos a mais do Dubai, o valor era falso


class Gravacao(Limpo, unittest.TestCase):
    def test_guarda_a_liga_toda_no_privado(self):
        self.preparar()
        self.d, regs = resposta("TOR Raptors", "DEN Nuggets", "totals", 224.5, 1.95, 1.87), []
        self.d["matches"] += resposta("POR Trail Blazers", "BKN Nets", "totals", 230.5, 1.9, 1.9)["matches"]
        with mock.patch.object(fluxo, "_gravar", regs.extend), mock.patch.dict(os.environ, {"LINHAS_PASTA": "x"}):
            movi._ler(NBA)
        self.assertEqual([(r["casa"], r["odds"][0]) for r in regs], [("TOR Raptors", ["Total", "Over", 224.5, 1.95, False]), ("POR Trail Blazers", ["Total", "Over", 230.5, 1.9, False])])


class Quando(Limpo, unittest.TestCase):
    """A cota só sai com valor à vista."""
    def setUp(self):
        self.preparar()
        self.t, self.d = 1000.0, resposta("POR Trail Blazers", "BKN Nets", "totals", 224.5, 1.87, 1.87)
        m = mock.patch.object(fonte365.time, "monotonic", lambda: self.t)
        m.start()
        self.addCleanup(m.stop)

    def pede(self, melhor, dec=40, sk=NBA, merc="totals", passa=18, **k):
        n = len(self.lidas)
        self.t += passa
        fonte365.precos({"movi_fonte": True}, sk, 7, "Portland Trail Blazers", "Brooklyn Nets", merc, dec, melhor, **k)
        return len(self.lidas) - n

    def gastar(self, resta):
        c = movi.cota()
        movi.ARQ.write_text(json.dumps({**c, "caca": c["pode"] - resta}), encoding="utf-8")
        fonte365._LIDO.clear()

    def test_ritmo(self):
        self.assertEqual([self.pede(-.02, 28, passa=21) for _ in range(3)], [1, 1, 1])            # perto de ter valor: toda volta
        self.t += 500
        self.assertEqual([self.pede(-.03, 28), self.pede(None, 28)], [0, 0])                      # antes dos 36', longe do valor ou sem preço de casa: nada
        self.assertEqual([self.pede(-.03, passa=21) for _ in range(3)], [1, 1, 1])                # dos 36', com cota sobrando: toda volta
        self.gastar(30)
        self.assertEqual(sum(self.pede(-.03, passa=21) for _ in range(12)), 2)                    # cota curta: de rotina, a cada 2 min
        self.gastar(30)
        self.assertEqual([self.pede(None, passa=25) for _ in range(4)], [1, 0, 1, 0])             # sem preço de casa no fim: a cada 45 s
        self.assertEqual(self.pede(.01, passa=21), 1)                                             # valor à vista passa na frente

    def test_nao_pode_faltar(self):
        """Cota curta e muito jogo pela frente: aperta, mas sobra até o fim."""
        agora = movi._agora()
        jogos = [{"id": i, "status_state": "pre", "datetime": f"{agora + timedelta(minutes=30 * i):%Y-%m-%dT%H:%M:%SZ}"} for i in range(1, 6)]
        with mock.patch.dict(fontes._COPIA, {("NBA",): (0, jogos)}):
            self.assertEqual(fonte365._freio(NBA, 40), 0)                                         # cota inteira: sem freio
            self.gastar(20)
            a, b = fonte365._freio(NBA, 30), fonte365._freio(NBA, 40)
            self.assertTrue(a > 480 and b > 120, (a, b))
            self.assertEqual(self.pede(.03, passa=21), 1)
            self.assertEqual([self.pede(.03, passa=21) for _ in range(4)], [0] * 4)               # valor à vista também espera a vez
        with mock.patch.object(cota_propline, "resta_hoje", side_effect=KeyError), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(fonte365._freio(NBA, 40), 0)                                         # erro na conta nunca para as consultas

    def test_euroleague(self):
        self.d = resposta("POR Trail Blazers", "BKN Nets", "spreads", -4.5, 1.87, 1.87)
        r = lambda melhor, **k: self.pede(melhor, 33, movi.EL, "spreads", **k)
        self.assertEqual([r(None, passa=25) for _ in range(4)], [1, 0, 1, 0])
        self.t += 500
        self.assertEqual(sum(r(-.05, passa=21) for _ in range(12)), 2)

    def test_fora_do_combinado_nunca(self):
        for k in ({"merc": "spreads"}, {"dec": 20}, {"dec": 45}, {"sk": movi.EL}, {"sk": movi.EL, "merc": "spreads", "dec": 25}):
            self.assertEqual(self.pede(.05, passa=60, **k), 0, k)

    def test_uma_resposta_serve_a_todos_e_a_conferencia(self):
        self.assertEqual([self.pede(.05), self.pede(.05, passa=1), self.pede(.05, passa=20, rele=True), self.pede(.05, passa=60, rele=True)], [1, 0, 0, 0])

    def test_cota(self):
        c = movi.cota()
        terco = int(c["pode"] * movi.PARTE_EL) + 1
        for usadas, el_, sk, merc, dec, quer in ((c["pode"] - 1, 0, NBA, "totals", 40, 1), (c["pode"], 0, NBA, "totals", 40, 0), (terco, terco, movi.EL, "spreads", 33, 0), (terco, terco, NBA, "totals", 40, 1)):
            movi.ARQ.write_text(json.dumps({**c, "caca": usadas, "caca_el": el_}), encoding="utf-8")
            fonte365._LIDO.clear()
            self.assertEqual(self.pede(.05, dec, sk, merc, 60), quer, (usadas, sk))
        self.assertEqual((movi.sobra(guarda=c["pode"] - 10), movi.sobra()), (False, True))                    # a caça em silêncio cede a vez


class Creditos(Limpo, unittest.TestCase):
    """Os ~15 créditos por dia: primeiro as casas de graça, crédito só na dúvida."""
    L = {**teste_movi.L, "jogo": "POR x BKN", "odd_justa": 1.7, "ev": .06}
    CFG = {**teste_movi.CFG, "movi_fonte": True}

    def setUp(self):
        self.preparar()
        self.creditos, self.outras, self.msgs = [], [], []
        for m in (mock.patch.object(nba_pre, "_chave", lambda: "x"), mock.patch.object(el_vivo, "_casas", self.casas), mock.patch.dict(propline._COPIA, {}, clear=True), mock.patch.object(propline, "COM_CANDIDATAS", [True]),
                  mock.patch.object(bot, "enviar", lambda c, m, **k: self.msgs.append(m[0][0]))):
            m.start()
            self.addCleanup(m.stop)

    def casas(self, *a):
        self.creditos.append(1)
        return [(n, {"1": {"casa": self.L["casa_time"], "fora": self.L["fora_time"], "totals": {l: {"over": 1.87, "under": 1.87}}}}) for n, l in self.outras]

    def gratis(self, linha):
        js = teste_caca.jogos(linha)
        for b in js[0]["bookmakers"]:
            b["markets"][0]["outcomes"] = [{**o, "point": linha} for o in b["markets"][0]["outcomes"]]
        propline._COPIA[NBA, "x", ()] = (time.monotonic(), js)

    def alerta(self):
        self.msgs.clear(), self.creditos.clear()
        movi._COPIA.clear()
        p = fonte365.guardar({**self.L, "casa": "bet365"}, .05)
        linhas = movi.confirmar(self.CFG, p, [("alerta", True)])
        movi.depois(self.CFG, [p])
        return p, [t for t, _ in linhas[1:]], len(self.creditos)

    def test_casas_gratis_resolvem_sem_gastar(self):
        for linha, sinal in ((246.5, "✅"), (250.5, "⚠️")):
            self.gratis(linha)
            p, extra, gastos = self.alerta()
            self.assertEqual((sinal in extra[0], gastos, self.msgs, self.lidas, movi._FILA), (True, 0, [], [], []), linha)    # nem pergunta à bet365 sobre ela mesma

    def test_na_duvida_gasta_um(self):
        self.outras = [("A", 245.5), ("B", 246.5), ("C", 246.5)]
        meio = next(x / 2 for x in range(486, 500) for v in [self.valor_gratis(x / 2)] if 0 <= v < .03)
        self.gratis(meio)
        p, extra, gastos = self.alerta()
        self.assertEqual((gastos, "⚠️" in extra[0], self.msgs, p["movi"]["outras"] >= .03), (1, True, [], True))

    def valor_gratis(self, linha):
        self.gratis(linha)
        return movi._gratis(self.L)

    def test_sem_casa_gratis_gasta_um_e_so_anota(self):
        for ls, quer in ((246.5, True), (252.5, False)):
            self.outras = [(n, ls) for n in "ABC"]
            p, extra, gastos = self.alerta()
            self.assertEqual((extra, gastos, self.msgs, p["movi"]["outras"] >= .03), ([], 1, [], quer))

    def test_euroleague_nunca_gasta_credito(self):
        self.assertIsNone(movi._outras(self.CFG, {**self.L, "sport_key": movi.EL}))
        self.assertEqual(self.creditos, [])

    def test_alerta_comum_tambem_olha_o_gratis_antes(self):
        self.gratis(250.5)
        p = {**self.L, "movi": {"confirma": False, "fonte": "bet365", "valores": [-.02]}}
        movi.depois(self.CFG, [p])
        self.assertEqual((self.creditos, self.msgs, p["movi"]["outras"] < 0, len(movi._FILA)), ([], [], True, 1))


class Publico(Limpo, so.SoTelegram):
    for _n in [x for x in dir(so.SoTelegram) if x.startswith("test_")]:
        locals()[_n] = None

    def test_nem_planilha_nem_log_mostram_a_odd(self):
        self.preparar()
        p = fonte365.guardar({**so.aposta(NBA), "casa": "bet365", "odd": 1.937, "odd_justa": 1.8}, .05)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            enviadas = aovivo.despachar({**so.CFG, "movi_apoio": False}, [(p, [("➡️ Over 210.5 @ 1.937 (bet365)", True)])], [])
        self.assertEqual(len(enviadas), 1)
        self.assertIn("1.937", str(self.msgs))
        self.assertNotIn("1.937", saida.getvalue() + self.so.read_text(encoding="utf-8"))
        self.assertEqual(self.ler(self.so)[0]["odd"], 1.89)


if __name__ == "__main__":
    unittest.main()
