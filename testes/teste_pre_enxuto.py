"""Pré-jogo com menos consultas: pacote de odds da Unibet, revisão só do jogo que mostrou valor e madrugada sem revisão."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import json
import re
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aviso_dono
import bot
import coletor
import nomes
import relogio

CFG = dict(json.load(open("config.json", encoding="utf-8")), ferias_ligas=False)
AGORA = datetime.now(timezone.utc)
z = lambda h: (AGORA + timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
CAMPOS = ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")
KP = {l[0]: l[2] for l in coletor.LIGAS + coletor.LIGAS_BASQ}


def oferta(i, odd=2100):
    return {"id": i * 10, "eventId": i, "criterion": {"label": "Total Goals"}, "outcomes": [
        {"type": "OT_OVER", "line": 2500, "odds": odd, "status": "OPEN"}, {"type": "OT_UNDER", "line": 2500, "odds": 1750, "status": "OPEN"}]}


class Pacote(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.pedidas, self.urls, self.erro, self.somem = [], [], None, set()
        self.listas = {KP["Premier League"]: [1, 2], KP["La Liga"]: [3], KP["NBA"]: list(range(10, 18))}
        for alvo, nome, v in ((coletor, "_json", self.json), (coletor, "LOTE", [True]), (coletor, "_LOTE", {}), (coletor, "PRE", [True]), (coletor, "PAUSA_ARQ", Path(t.name) / "l.json"), (coletor, "AGENDA_LIGAS", Path(t.name) / "a.json"),
                              (coletor, "_COM_JOGO", {}), (coletor.time, "sleep", lambda s: None), (coletor, "historico", lambda fd: None), (coletor, "modelo_chutes", lambda *a: None),
                              (coletor, "pinnacle", self.pin), (nomes, "aprender", lambda *a: None), (bot, "fim_do_dia", lambda *a: AGORA + timedelta(hours=10))):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def pin(self, liga):
        if liga in {l[1] for l in coletor.LIGAS_BASQ}:
            return {}  # só o futebol tem preço justo aqui: o perfil da NBA consultaria a ESPN
        return {i: {**{c: {} for c in CAMPOS}, "casa": f"Casa{i} Clube", "fora": f"Fora{i} Time", "inicio": z(2), "totals": {2.5: {"over": 1.95, "under": 1.95}}} for i in (1, 2, 3)}

    def json(self, url):
        if "/listView/" in url:
            k = url.split("/listView/")[1].split(".json")[0]
            if k not in self.listas:
                raise urllib.error.HTTPError(url, 404, "", {}, None)
            return {"events": [{"event": {"id": i, "homeName": f"Casa{i} Clube", "awayName": f"Fora{i} Time", "start": z(2), "state": "NOT_STARTED", "name": str(i), "sport": "BASKETBALL" if i >= 10 else "FOOTBALL"}} for i in self.listas[k]]}
        ids = url.split("/event/")[1].split(".json")[0].split(",")
        self.pedidas.append(ids)
        self.urls.append(url)
        if len(ids) > 1 and self.erro:
            raise self.erro
        return {"betOffers": [oferta(int(i)) for i in ids if len(ids) == 1 or i not in self.somem]}

    def buscar(self, **k):
        self.pedidas.clear()
        coletor._LOTE.clear()
        cfg = k.pop("cfg", CFG)
        with redirect_stdout(io.StringIO()):
            return coletor.buscar_gratis(cfg, **k)

    def test_acha_o_mesmo_com_menos_consultas(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        self.assertEqual((len(self.pedidas), len(antes[0]) >= 3), (11, True))
        self.assertEqual(self.buscar(), antes)
        self.assertEqual(self.pedidas[0], ["1", "2", "3"])  # junta ligas diferentes, nunca esportes
        self.assertEqual([len(p) for p in self.pedidas], [3, 3, 3, 2])
        self.assertEqual(len({i for p in self.pedidas for i in p}), 11)  # nenhum jogo pedido duas vezes

    def test_jogo_que_falta_no_pacote_e_lido_sozinho(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        self.somem = {"2", "12"}
        self.assertEqual(self.buscar()[0], antes[0])
        lidos = [i for p in self.pedidas for i in p]
        self.assertEqual({i for i in lidos if lidos.count(i) > 1}, {"2", "12"})

    def test_resposta_cortada_nao_vale(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        with mock.patch.object(coletor, "LOTE_CORTE", 3):
            self.assertEqual(self.buscar()[0], antes[0])
        self.assertEqual([len(p) for p in self.pedidas], [3] + [1] * 11)

    def test_erro_no_pacote_volta_a_ler_um_por_um(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        H = lambda c: urllib.error.HTTPError("u", c, "", {}, None)
        for erro, pausa in ((H(400), True), (H(404), False), (H(410), False), (TimeoutError(), False)):
            coletor.PAUSA_ARQ.unlink(missing_ok=True)
            coletor.LOTE[0], self.erro = True, erro
            self.assertEqual(self.buscar()[0], antes[0], erro)
            self.assertEqual([len(p) for p in self.pedidas], [3] + [1] * 11, erro)  # tenta o pacote uma vez só
            self.assertEqual(bool(coletor.pausa_unibet().get("so_pacote")), pausa, erro)
        coletor.pausar_unibet(400, "pacote", so_pacote=True)
        coletor.LOTE[0], self.erro = True, None  # rodada nova: sem prazo para voltar, só quando o dono decidir
        self.assertEqual((self.buscar()[0], {len(p) for p in self.pedidas}), (antes[0], {1}))

    def test_so_as_ofertas_usadas(self):
        self.buscar()
        for url in self.urls:
            nba = int(url.split("/event/")[1].split(",")[0].split(".")[0]) >= 10
            self.assertTrue(url.endswith("&type=1,2,6" if nba else "&type=1,2,6,7,18,21"), url)
        with mock.patch.object(coletor, "PRE", [False]):  # monitor ao vivo: consulta como sempre
            coletor.kambi_ofertas({"id": 1, "homeName": "a", "awayName": "b", "sport": "FOOTBALL"})
        self.assertNotIn("type=", self.urls[-1])

    def test_odd_velha_nao_vale(self):
        with redirect_stdout(io.StringIO()):
            coletor.adiantar_odds(CFG, [{"id": 1, "sport": "FOOTBALL"}, {"id": 2, "sport": "FOOTBALL"}])
        with mock.patch.object(coletor.time, "monotonic", lambda t=coletor.time.monotonic(): t + 61):
            coletor.kambi_ofertas({"id": 1, "homeName": "a", "awayName": "b"})
        coletor.kambi_ofertas({"id": 2, "homeName": "a", "awayName": "b"})
        coletor.kambi_ofertas({"id": 2, "homeName": "a", "awayName": "b"})  # usada uma vez: a releitura busca a odd de agora
        self.assertEqual(self.pedidas, [["1", "2"], ["1"], ["2"]])

    def test_so_o_jogo_pedido(self):
        ap, n, _ = self.buscar(so_jogos={"k2"}, so_ligas={"Premier League"})
        self.assertEqual((n, {a["evento_id"] for a in ap}, self.pedidas), (1, {"k2"}, [["2"]]))
        self.assertFalse(coletor.AGENDA_COMPLETA)


class Pausa(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.saidas, self.emails, self.cod = [], [], 403
        for alvo, nome, v in ((coletor, "PRE", [True]), (coletor, "PAUSA_ARQ", Path(t.name) / "p.json"), (coletor, "_abrir", self.abrir), (coletor, "_FONTE", {}), (coletor, "_SAUDE", {}),
                              (coletor, "LOTE", [True]), (coletor, "_LOTE", {}), (aviso_dono, "enviar", lambda *a: self.emails.append(a))):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def abrir(self, url, *a):
        self.saidas.append(url)
        raise urllib.error.HTTPError(url, self.cod, "", {}, io.BytesIO(b""))

    def ler(self, url=coletor.KAMBI + "/listView/basketball/nba.json"):
        with redirect_stdout(io.StringIO()):
            try:
                coletor._json(url)
            except Exception as e:
                return type(e).__name__

    def test_uma_recusa_para_tudo_ate_ele_decidir(self):
        for cod in coletor.RECUSAS:
            coletor.PAUSA_ARQ.unlink(missing_ok=True)
            self.cod = cod
            coletor._FONTE.clear()
            self.saidas.clear()
            self.emails.clear()
            self.assertEqual(self.ler(), "HTTPError")
            coletor._FONTE.clear()  # rodada nova, dias depois: não há prazo para voltar
            self.assertEqual(([self.ler(), self.ler()], len(self.saidas)), (["EmDescanso"] * 2, 1))
            for _ in range(3):
                coletor.avisar_pausa()
            self.assertEqual((len(self.emails), str(cod) in self.emails[0][1]), (1, True))
        coletor.PAUSA_ARQ.unlink()  # ele decidiu voltar
        self.ler()
        self.assertEqual(len(self.saidas), 2)

    def test_recusa_no_pacote_nao_tenta_um_por_um(self):
        with redirect_stdout(io.StringIO()):
            coletor.adiantar_odds(CFG, [{"id": i, "sport": "FOOTBALL"} for i in (1, 2, 3)])
        self.assertEqual((self.ler(coletor.KAMBI + "/betoffer/event/1.json"), len(self.saidas)), ("EmDescanso", 1))
        self.assertFalse(coletor.pausa_unibet()["so_pacote"])

    def test_o_que_nao_pausa(self):
        for cod in (404, 410, 500):
            self.cod = cod
            self.ler(f"{coletor.KAMBI}/betoffer/event/{cod}.json")
        self.cod = 401
        self.ler(coletor.PIN + "/leagues/1/matchups")  # Pinnacle sem cópia: rotina
        self.assertEqual(coletor.pausa_unibet(), {})
        with mock.patch.object(coletor, "PRE", [False]):  # o monitor ao vivo tem a proteção dele
            self.ler()
        self.assertFalse(coletor.PAUSA_ARQ.exists())

    def test_email_que_falha_e_tentado_de_novo(self):
        self.ler()

        def falha(*a):
            raise RuntimeError("sem e-mail")
        with mock.patch.object(aviso_dono, "enviar", falha), redirect_stdout(io.StringIO()):
            coletor.avisar_pausa()
        self.assertFalse(coletor.pausa_unibet()["avisado"])
        coletor.avisar_pausa()
        self.assertTrue(coletor.pausa_unibet()["avisado"])

    def test_rotinas_guardam_a_pausa_e_podem_avisar(self):
        for f in ("bot.yml", "varredura.yml"):
            t = Path(".github/workflows", f).read_text(encoding="utf-8")
            self.assertIn("dados/unibet_pausa.json", t)
            self.assertIn("RESEND_KEY", t.split("dados/unibet_pausa.json")[0])


class Revisao(unittest.TestCase):
    def test_jogos_pedidos(self):
        self.assertEqual(bot.jogos_pedidos(["--jogos", "k1:basketball_nba,k22:soccer_epl"]), ({"k1", "k22"}, {"basketball_nba", "soccer_epl"}))
        for a in ([], ["--jogos"], ["--jogos", ""], ["--jogos", "k1"], ["--jogos", "k1:x;rm"], ["--jogos", "k1:a,"]):
            self.assertEqual(bot.jogos_pedidos(a), (set(), set()), a)  # na dúvida, todos os jogos

    def test_rotina_passa_os_jogos_sem_colar_no_comando(self):
        t = Path(".github/workflows/bot.yml").read_text(encoding="utf-8")
        self.assertIn("JOGOS: ${{ inputs.jogos }}", t)
        self.assertEqual(t.count("inputs.jogos"), 1)
        self.assertIn('${JOGOS:+--jogos "$JOGOS"}', t)

    def test_todas_as_chaves_passam_no_filtro(self):
        for l in coletor.LIGAS + coletor.LIGAS_BASQ:
            self.assertTrue(re.fullmatch(r"[a-z0-9_]+", l[3]), l)


class Madrugada(unittest.TestCase):
    def test_so_1h_3h_e_5h(self):
        h = lambda u: datetime(2027, 1, 5, u, 15, tzinfo=timezone.utc)
        self.assertEqual([u for u in range(0, 24, 2) if relogio.pulada(CFG, "15 */2 * * *", h(u))], [4, 6, 8])
        self.assertFalse(relogio.pulada(CFG, "0 9 * * *", h(8)))
        self.assertFalse(relogio.pulada({}, "15 */2 * * *", h(4)))  # sem a lista no config: como antes

    def test_relogio_e_cron(self):
        for hora, faz in ((4, False), (6, False), (8, False), (10, True), (2, True)):
            t, pedidos = datetime(2027, 1, 5, hora, 16, tzinfo=timezone.utc), []
            relogio._RESOLVIDAS.clear()

            def sh(*a):
                pedidos.append(a[2])
                return mock.Mock(returncode=0, stdout="[]", stderr="")
            with redirect_stdout(io.StringIO()):
                relogio.bater(CFG, t, sh)
            self.assertEqual("run" in pedidos and "bot.yml" in str(pedidos) or faz, faz, hora)
            out = io.StringIO()
            with mock.patch.object(relogio, "rodadas", lambda w: []), mock.patch.object(relogio, "datetime", wraps=datetime) as d, mock.patch("sys.argv", ["r", "bot.yml", "15 */2 * * *"]), \
                    redirect_stdout(out), redirect_stderr(io.StringIO()):
                d.now.return_value = t
                relogio.main()
            self.assertEqual(out.getvalue().strip(), f"ligado={'true' if faz else 'false'}", hora)


if __name__ == "__main__":
    unittest.main()
