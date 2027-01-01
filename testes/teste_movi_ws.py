"""Ligação direta com a bet365 (movi_ws.py): preço, placar e relógio da mesma leitura; caiu ou atrasou, volta à consulta comum. Mensagens no formato da documentação."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import fluxo
import fonte365
import movi
import movi_ws as w

NBA, BUL, BOS = "basketball_nba", "Chicago Bulls", "Boston Celtics"
CFG = {"movi_fonte": True, "movi_placar": True, "movi_direto": True}
z = lambda s=0: (datetime.now(timezone.utc) - timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%S.123456Z")


def q(lado, odd, linha=219.5, **k):
    return {"group_id": "112", "sel_id": lado, "line": "Total", "side": lado, "handicap": str(linha), "odds_dec": odd, "phase": "inplay", "ts": z(), **k}


class Direta(unittest.TestCase):
    def setUp(self):
        w._J.clear()
        w._NOMES.clear()
        w._NOMES["7"] = NBA, "CHI Bulls", "BOS Celtics"
        w._EST.update(fio=object(), ouviu=time.monotonic(), nomes={}, recusada=False)
        self.addCleanup(lambda: (w._J.clear(), w._NOMES.clear(), w._EST.update(fio=None, ouviu=-1e9, nomes={}), fonte365._LIDO.clear()))
        fonte365._LIDO.clear()
        self.comum = []
        for m in (mock.patch.object(movi, "_abrir", self.abrir), mock.patch.object(movi, "_contar", lambda *a: None), mock.patch.object(movi, "_chave", lambda: "segredo"), mock.patch.object(fluxo, "leitura365", lambda *a: None)):
            m.start()
            self.addCleanup(m.stop)

    def abrir(self, sk):
        self.comum.append(sk)
        return {"server_time": z(), "matches": [{"id": "8", "home": "UTA Jazz", "away": "NY Knicks", "in_play": True, "last_live_seen": z(), "quotes": []}]}

    def foto(self, jogo="7", visto=0, pontos=(67, 66)):
        w.tratar({"type": "snapshot", "fixture": jogo, "polled_at": z(), "group_status": {"112": {"polled_at": z(visto)}}, "quotes": [q("Over", 1.87), q("Under", 1.87)]})
        w.tratar({"type": "stats", "fixture": jogo, "server_time": z(), "stats": {"home": {"points": pontos[0]}, "away": {"points": pontos[1]},
                  "clock": {"minute": 7, "second": 18, "ref_minute": 7, "ref_second": 18, "ref": z(), "ticking": False, "counts_down": True, "period": 3}}})

    def test_le_preco_e_placar_sem_gastar_cota(self):
        self.foto()
        self.assertEqual(movi.preco(movi._ler(NBA), BUL, BOS, "totals")[:3], (219.5, 1.87, 1.87))
        dec, a, b = fonte365.frente(CFG, NBA, BUL, BOS, 28.4, 64, 66, 12)
        self.assertEqual((round(dec, 1), a, b), (28.7, 67, 66))                # a cesta que o nosso placar ainda não tinha
        self.assertEqual(self.comum, [])

    def test_preco_e_placar_saem_da_mesma_leitura(self):
        self.foto()
        fonte365.frente(CFG, NBA, BUL, BOS, 28.4, 64, 66, 12)
        w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.70), q("Under", 2.05)]})
        ((nome, g),) = fonte365.precos(CFG, NBA, 1, BUL, BOS, "totals", 28.7, None)
        self.assertEqual((nome, g["totals"]), ("bet365", {219.5: {"over": 1.87, "under": 1.87}}))
        fonte365._LIDO[NBA] = (time.monotonic() - 5, *fonte365._LIDO[NBA][1:])
        ((_, g),) = fonte365.precos(CFG, NBA, 1, BUL, BOS, "totals", 28.7, None)
        self.assertEqual(g["totals"][219.5], {"over": 1.70, "under": 2.05})    # na conta seguinte, o preço novo

    def test_delta_so_muda_o_que_trouxe_e_remove_tira(self):
        self.foto()
        w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.80)]})
        self.assertEqual(movi.preco(w.resposta(NBA), BUL, BOS, "totals")[:3], (219.5, 1.8, 1.87))
        w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.80, suspended=True)]})
        self.assertIsNone(movi.preco(w.resposta(NBA), BUL, BOS, "totals"))     # suspensa não vira alerta
        w.tratar({"type": "remove", "fixture": "7", "quotes": [{"group_id": "112", "market_id": "", "sel_id": "Over"}]})
        self.assertEqual(len(w.resposta(NBA)["matches"][0]["quotes"]), 1)
        w.tratar({"type": "remove", "fixture": "7"})
        self.assertIsNone(w.resposta(NBA))

    def test_velha_muda_ou_com_perda_nao_vale(self):
        self.foto(visto=60)
        self.assertIsNone(w.resposta(NBA))
        w.tratar({"type": "polled", "fixtures": {"7": z()}})
        self.assertIsNone(w.resposta(NBA))                                     # releu o jogo, não o preço
        w.tratar({"type": "polled", "fixtures": {"7": z()}, "groups": {"7": {"112": z()}}})
        self.assertIsNotNone(w.resposta(NBA))
        w.tratar({"type": "lagged", "dropped": 3})
        self.assertIsNone(w.resposta(NBA))
        self.foto()
        w._EST["ouviu"] = time.monotonic() - 60                                 # ligação morta
        self.assertIsNone(w.resposta(NBA))
        self.assertEqual((movi._ler(NBA)["matches"][0]["id"], self.comum), ("8", [NBA]))     # segue pela consulta comum

    def test_sem_a_foto_inteira_o_preco_nao_vale(self):
        """Depois de perder mensagens, um pedaço novo não pode trazer de volta o preço velho do outro lado (01/01/2027)."""
        pedaco = {"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.70)]}
        self.foto()
        w.tratar({"type": "lagged", "dropped": 3})
        w.tratar(pedaco)
        w.tratar({"type": "polled", "groups": {"7": {"112": z()}}})
        self.assertIsNone(w.resposta(NBA))
        self.foto()
        self.assertIsNotNone(w.resposta(NBA))
        w._J.clear()                                                           # o placar chegou antes da foto
        w.tratar({"type": "stats", "fixture": "7", "stats": {}})
        w.tratar(pedaco)
        self.assertIsNone(w.resposta(NBA))

    def test_jogo_novo_busca_o_nome_uma_vez(self):
        self.foto("8")
        self.assertEqual(w.resposta(NBA)["matches"][0]["home"], "UTA Jazz")
        self.foto("9")
        w.resposta(NBA)
        w.resposta(NBA)
        self.assertEqual(self.comum, [NBA])
        w._EST["nomes"][NBA] = time.monotonic() - 200, {"9"}                    # já procurado: é de outra liga
        w.resposta(NBA)
        self.assertEqual(self.comum, [NBA])

    def test_pedaco_sem_foto_e_mensagem_estranha(self):
        w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.8)]})
        w.tratar({"type": "pong"})
        w.tratar({"type": "error", "error": "x"})
        self.assertIsNone(w.resposta(NBA))

    def test_ligada_so_com_a_chave_da_config(self):
        self.assertIs(json.loads((Path(w.__file__).parent / "config.json").read_text(encoding="utf-8"))["movi_direto"], True)
        w._EST["fio"] = None
        with mock.patch.object(w.threading, "Thread") as t:
            w.ligar({**CFG, "movi_direto": False})
            t.assert_not_called()
            w.ligar(CFG)
            w.ligar(CFG)
            t.assert_called_once()

    def test_acorda_quando_a_linha_muda_com_o_relogio_parado(self):
        self.foto()
        w._MUDOU.clear()
        relogio = w._J["7"]["st"]["clock"]
        dorme = []
        with mock.patch.object(w.time, "sleep", dorme.append):
            relogio["ticking"] = True
            hcp = q("CHI Bulls", 1.8, -2.5, line="Line")
            w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [hcp]})
            self.assertFalse(w.dormir(5.05))                                   # handicap com o jogo correndo: a trava seguraria, não adianta
            w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.8)]})
            self.assertTrue(w.dormir(15))                                      # o total não espera o relógio
            relogio["ticking"] = False
            w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", None, suspended=True)]})
            self.assertFalse(w.dormir(5.05))                                   # suspensa não é preço
            w.tratar({"type": "delta", "fixture": "7", "server_time": z(), "quotes": [q("Over", 1.9)]})
            self.assertTrue(w.dormir(15))
            self.assertFalse(w.dormir(5.05))                                   # uma mudança acorda uma vez só
            self.assertEqual(dorme, [5] * 5)
            w._EST["fio"] = None
            w.dormir(15)
            self.assertEqual(dorme[-1], 15)                                    # sem a ligação direta, a espera de sempre

    def test_recusa_nao_insiste(self):
        e = Exception()
        e.response = mock.Mock(status_code=403)
        with mock.patch.object(w, "_uma", side_effect=e) as u:
            w._laco("segredo")
        u.assert_called_once()
        self.assertTrue(w._EST["recusada"])


if __name__ == "__main__":
    unittest.main()
