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
        self.pedidas, self.erro, self.somem, self.tam = [], None, set(), {}
        self.listas = {KP["Premier League"]: [1, 2], KP["La Liga"]: [3], KP["NBA"]: list(range(10, 18))}
        for alvo, nome, v in ((coletor, "_json", self.json), (coletor, "LOTE", [True]), (coletor, "_LOTE", {}), (coletor, "LOTE_ARQ", Path(t.name) / "l.json"), (coletor, "AGENDA_LIGAS", Path(t.name) / "a.json"),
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
            return {"events": [{"event": {"id": i, "homeName": f"Casa{i} Clube", "awayName": f"Fora{i} Time", "start": z(2), "state": "NOT_STARTED", "name": str(i), "nonLiveBoCount": self.tam.get(i, 1)}} for i in self.listas[k]]}
        ids = url.split("/event/")[1].split(".json")[0].split(",")
        self.pedidas.append(ids)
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
        self.assertEqual([len(p) for p in self.pedidas], [6, 5])  # junta ligas diferentes
        self.assertEqual(len({i for p in self.pedidas for i in p}), 11)  # nenhum jogo pedido duas vezes

    def test_jogo_que_falta_no_pacote_e_lido_sozinho(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        self.somem = {"2", "12"}
        self.assertEqual(self.buscar()[0], antes[0])
        lidos = [i for p in self.pedidas for i in p]
        self.assertEqual({i for i in lidos if lidos.count(i) > 1}, {"2", "12"})

    def test_pacote_pelo_tamanho(self):
        """NBA: ~700 ofertas por jogo, 2 por pacote. Só o tamanho informado muda: aqui o que volta incompleto é lido sozinho."""
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        self.tam = {i: 700 for i in range(10, 18)}
        self.assertEqual(self.buscar()[0], antes[0])
        self.assertEqual([p for p in self.pedidas if len(p) > 1][0], ["1", "2", "3", "10", "11"])
        self.assertEqual(max(len(set(map(int, p)) & set(range(10, 18))) for p in self.pedidas), 2)
        self.assertTrue(all([str(i)] in self.pedidas for i in range(10, 18)))
        self.tam = {i: 0 for i in range(1, 18)}  # lista sem o tamanho: um por um
        self.assertEqual(self.buscar()[0], antes[0])
        self.assertEqual({len(p) for p in self.pedidas}, {1})

    def test_resposta_cortada_nao_vale(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        with mock.patch.object(coletor, "LOTE_CORTE", 6):
            self.assertEqual(self.buscar()[0], antes[0])
        self.assertEqual([len(p) for p in self.pedidas], [6] + [1] * 11)

    def test_recusa_volta_a_ler_um_por_um_e_descansa_24_h(self):
        antes = self.buscar(cfg=dict(CFG, lote_unibet=False))
        H = lambda c: urllib.error.HTTPError("u", c, "", {}, None)
        for erro, guarda in ((H(403), True), (H(429), True), (H(400), True), (H(404), False), (H(410), False), (TimeoutError(), False)):
            coletor.LOTE_ARQ.unlink(missing_ok=True)
            coletor.LOTE[0], self.erro = True, erro
            self.assertEqual(self.buscar()[0], antes[0], erro)
            self.assertEqual([len(p) for p in self.pedidas], [6] + [1] * 11, erro)  # tenta o pacote uma vez só
            self.assertEqual(coletor.LOTE_ARQ.exists(), guarda, erro)
        coletor.LOTE[0], self.erro = True, None
        coletor.LOTE_ARQ.write_text(json.dumps({"recusou": (AGORA - timedelta(hours=23)).isoformat()}), encoding="utf-8")
        self.assertFalse(coletor._lote_ligado(CFG))
        coletor.LOTE_ARQ.write_text(json.dumps({"recusou": (AGORA - timedelta(hours=25)).isoformat()}), encoding="utf-8")
        self.assertTrue(coletor._lote_ligado(CFG))

    def test_odd_velha_nao_vale(self):
        with redirect_stdout(io.StringIO()):
            coletor.adiantar_odds(CFG, [{"id": 1, "nonLiveBoCount": 1}, {"id": 2, "nonLiveBoCount": 1}])
        with mock.patch.object(coletor.time, "monotonic", lambda t=coletor.time.monotonic(): t + 61):
            coletor.kambi_ofertas({"id": 1, "homeName": "a", "awayName": "b"})
        coletor.kambi_ofertas({"id": 2, "homeName": "a", "awayName": "b"})
        coletor.kambi_ofertas({"id": 2, "homeName": "a", "awayName": "b"})  # usada uma vez: a releitura busca a odd de agora
        self.assertEqual(self.pedidas, [["1", "2"], ["1"], ["2"]])

    def test_so_o_jogo_pedido(self):
        ap, n, _ = self.buscar(so_jogos={"k2"}, so_ligas={"Premier League"})
        self.assertEqual((n, {a["evento_id"] for a in ap}, self.pedidas), (1, {"k2"}, [["2"]]))
        self.assertFalse(coletor.AGENDA_COMPLETA)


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
