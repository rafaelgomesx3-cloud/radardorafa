"""NBA só no Telegram: alerta e green/red saem, a planilha do site não recebe nada (usuário, 29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import aovivo
import aovivo_nba
import bot
import tenis

CFG = {**bot.carregar_config(), "so_telegram": ["basketball_nba"], "telegram_resultados": True}


def aposta(sk, i="k1", **k):
    ini = (datetime.now(timezone.utc) - timedelta(minutes=50)).isoformat().replace("+00:00", "Z")
    basq = sk.startswith("basketball")
    return {"evento_id": i, "sport_key": sk, "esporte": "Basquete" if basq else "Futebol", "liga": "NBA" if basq else "Premier League", "jogo": "A x B", "casa_time": "A", "fora_time": "B", "tipo": "Total", "mercado": "totals",
            "selecao": "Over 210.5" if basq else "Over 2.5", "casa": "Betano", "odd": 1.9, "odd_justa": 1.8, "ev": .05, "stake": 50.0, "stake_pct": .005, "minuto": "Q3 9:00" if basq else 60, "placar_alerta": "60 x 50" if basq else "1 x 1",
            "inicio": ini, "detectada": datetime.now(timezone.utc).isoformat(), "placar": "", "resultado": "pendente", "lucro": 0.0, "lucro_unidade": 0.0, "projecao": 220.0, "folga": 9.0, "momento": "projeção", **k}


class SoTelegram(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p, self.msgs, self.tg = Path(d.name), [], []
        self.av, self.so, self.est = p / "av.json", p / "so.json", p / "push.json"
        self.est.write_text('{"resultados": [], "contagens": [], "telegram": []}', encoding="utf-8")
        for alvo, nome, v in ((aovivo, "PLAN_AV", self.av), (aovivo, "PLAN_AV_CSV", p / "av.csv"), (aovivo.sem_preco, "ARQ", p / "sem.json"), (aovivo, "PLAN_SO", self.so), (aovivo, "PLAN_QUASE", p / "q.json"), (aovivo_nba, "PLAN_QUASE", p / "q.json"), (aovivo, "AVISADOS", p / "a.json"), (aovivo, "PUSH_ESTADO", self.est),
                              (tenis, "PLAN_AV", p / "t.json"), (bot, "ler_planilha", lambda *a: []), (bot, "enviar", lambda c, m, **k: self.msgs.append(m)), (bot, "enviar_telegram", lambda c, t, **k: self.tg.append(t))):
            m = mock.patch.object(alvo, nome, v)
            m.start()
            self.addCleanup(m.stop)

    def ler(self, a):
        return json.loads(a.read_text(encoding="utf-8")) if a.exists() else []

    def test_nba_alerta_e_nao_entra_na_planilha(self):
        saiu = aovivo.despachar(CFG, [(aposta("basketball_nba"), [("nba", True)]), (aposta("soccer_epl", "k2"), [("fut", True)])], [])
        self.assertEqual((len(saiu), len(self.msgs)), (2, 2))
        self.assertEqual(([p["evento_id"] for p in self.ler(self.av)], [p["evento_id"] for p in self.ler(self.so)]), (["k2"], ["k1"]))
        self.assertEqual(aovivo.despachar(CFG, [(aposta("basketball_nba", selecao="Under 210.5"), [("x", True)])], []), [])     # o lado oposto continua barrado
        self.assertEqual(len(self.msgs), 2)

    def test_envio_que_falha_nao_leva_os_outros(self):
        """01/01/2027: a falha do 2º apagava da planilha o 1º, já enviado, e cancelava o 3º."""
        aovivo._FALHOU.clear()
        self.addCleanup(aovivo._FALHOU.clear)
        ruim, av = [True], ["nba|2|credito", "nba|1|credito"]

        def envia(c, m, **k):
            if ruim[0] and m[0][0] == "b":
                raise RuntimeError("Telegram recusou")
            self.msgs.append(m)
        al = lambda: [(aposta("basketball_nba", f"k{i}", jogo=f"A{i} x B{i}", casa_time=f"A{i}", fora_time=f"B{i}"), [(t, True)]) for i, t in ((1, "a"), (2, "b"), (3, "c"))]
        with mock.patch.object(bot, "enviar", envia):
            self.assertEqual([p["evento_id"] for p in aovivo.despachar(CFG, al(), av)], ["k1", "k3"])
            self.assertEqual(([p["evento_id"] for p in self.ler(self.so)], av), (["k1", "k3"], ["nba|1|credito"]))      # o que falhou ganha outra chance
            av.append("nba|2|credito")
            self.assertEqual((aovivo.despachar(CFG, al()[1:2], av), av), ([], ["nba|1|credito", "nba|2|credito"]))      # uma só
            ruim[0] = False
            self.assertEqual(len(aovivo.despachar(CFG, al()[1:2], av)), 1)

    def test_sem_preco_que_nao_saiu_nao_vira_green(self):
        r = {**aposta("basketball_nba", mercado="pontos_time", selecao="B Over 108.5"), "odd_minima": 1.86}
        with mock.patch.object(aovivo.sem_preco.bot, "enviar", mock.Mock(side_effect=RuntimeError("Telegram recusou"))), self.assertRaises(RuntimeError):
            aovivo.sem_preco.enviar(CFG, r, [("x", True)])
        self.assertTrue(aovivo.sem_preco.ler()[0]["so_anotado"])

    def test_green_no_telegram_sem_tocar_na_planilha(self):
        self.so.write_text(json.dumps([aposta("basketball_nba", so_telegram=True, inicio=(datetime.now(timezone.utc) - timedelta(minutes=150)).isoformat())]), encoding="utf-8")
        with mock.patch.object(analista, "resultado_espn", lambda p: ("112 x 111", "ganhou")), mock.patch.object(aovivo, "_numeros_firmes", lambda *a: True):
            self.assertEqual(aovivo.liquidar_av(aovivo.PLAN_SO), 1)
        self.assertEqual((aovivo.telegram_resultados(CFG), aovivo.telegram_resultados(CFG)), (1, 0))                                  # uma vez só
        self.assertIn("GREEN", self.tg[0])
        self.assertFalse(self.av.exists())

    def test_pontos_de_um_time_recebe_green(self):
        """Sem a odd da casa: o aviso diz a odd mínima; os de antes de 31/12/2026 à tarde não saem de uma vez."""
        r = {k: v for k, v in aposta("basketball_nba", mercado="pontos_time", selecao="B Over 108.5", placar="93 x 115 | time: 115", resultado="ganhou").items() if k not in ("odd", "stake", "lucro")}
        regs = [{**r, "odd_minima": 1.83, "detectada": d, "evento_id": d} for d in ("2026-12-31T04:26:00+00:00", "2026-12-31T20:01:59+00:00")]
        with mock.patch.object(aovivo.sem_preco, "ler", lambda: regs):
            self.assertEqual((aovivo.telegram_resultados(CFG), aovivo.telegram_resultados(CFG)), (1, 0))
        self.assertIn("mínima 1.83", self.tg[0])
        self.assertIn("GREEN", self.tg[0])

    def test_so_anotado_nao_vira_green_nem_red(self):
        """O que foi só anotado para medir (os dois lados do total, por exemplo) nunca foi alerta: nada sai no grupo."""
        r = {**aposta("basketball_nba", resultado="pendente"), "odd_minima": 1.86}
        with mock.patch.object(aovivo.sem_preco.bot, "enviar", lambda *a, **k: None):
            aovivo.sem_preco.enviar(CFG, [{**r, "evento_id": "k1-fim"}, {**r, "evento_id": "k1-fim", "selecao": "Under 214.5"}], [], manda=False)
            aovivo.sem_preco.enviar(CFG, {**r, "evento_id": "k2", "mercado": "pontos_time"}, [], manda=False)
            aovivo.sem_preco.enviar(CFG, {**r, "evento_id": "k3", "mercado": "pontos_time", "selecao": "B Over 108.5"}, [])
        plan = [{**p, "resultado": "ganhou", "placar": "93 x 115"} for p in aovivo.sem_preco.ler()]
        antigas = [{k: v for k, v in p.items() if k != "so_anotado"} for p in plan[:2]]       # gravadas antes da marca
        with mock.patch.object(aovivo.sem_preco, "ler", lambda: plan + antigas):
            self.assertEqual(aovivo.telegram_resultados(CFG), 1)
        self.assertEqual((len(plan), len(self.tg)), (4, 1))
        self.assertIn("B Over 108.5", self.tg[0])

    def test_sem_a_config_vai_para_a_planilha(self):
        aovivo.despachar({**CFG, "so_telegram": []}, [(aposta("basketball_nba"), [("nba", True)])], [])
        self.assertEqual((len(self.ler(self.av)), self.so.exists()), (1, False))


if __name__ == "__main__":
    unittest.main()
