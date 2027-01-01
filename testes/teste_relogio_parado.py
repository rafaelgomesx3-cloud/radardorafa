"""NBA: o alerta espera o relógio do jogo parar (usuário, 30/12/2026: "deixar perto dos 100%", "temos que passar confiança pros usuários")."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import aovivo_nba
import nba_creditos as n
import propline as p
import teste_nba_creditos as base
import teste_propline as tp

C = base.C


class Parado(tp.ComChave):
    for _n in [x for x in dir(tp.ComChave) if x.startswith("test_")]:
        locals()[_n] = None

    def setUp(self):
        super().setUp()
        self.cfg["nba_relogio_parado"], self.quase = 30, []
        p._PLACAR.clear()
        self.addCleanup(p._PLACAR.clear)
        m = mock.patch.object(aovivo_nba, "quase", lambda av, k, l, mot: self.quase.append((k, mot)))
        m.start()
        self.addCleanup(m.stop)

    def leu(self, *ls, jogo=1):
        """(segundos atrás, minuto, casa, visitante) das leituras anteriores."""
        agora = datetime.now(timezone.utc)
        p._PLACAR[jogo] = [(agora - timedelta(seconds=s), d, a, b) for s, d, a, b in ls]

    def test_o_padrao_esta_ligado(self):
        self.assertEqual(base.CFG["nba_relogio_parado"], 30)

    def test_andando_segura_e_nao_gasta_a_vez(self):
        self.leu((36, 41.4, 98, 98), (18, 41.7, 100, 98))
        self.assertEqual(self.volta(42), [])
        self.assertEqual((self.av, self.pagas, self.sem), ([], [], []))
        self.assertIn("esperando o relógio parar", self.quase[0][1])
        self.leu((36, 42, 100, 98), (18, 42, 100, 98))                         # parou: na volta seguinte sai
        (a, _), = self.volta(42)
        self.assertEqual((a["selecao"], a["casa"]), ("Over 224.5", "Unibet"))
        self.assertIn("nba|1|credito", self.av)
        self.assertEqual(self.volta(42), [])                                   # uma aposta, um alerta

    def test_parado_ha_pouco_espera(self):
        self.leu((36, 41.7, 100, 98), (18, 42, 100, 98))
        self.assertEqual(self.volta(42), [])

    def test_relogio_parado_mas_o_placar_mudou(self):
        self.leu((36, 42, 98, 98), (18, 42, 99, 98))                           # lances livres: cada ponto recomeça a contagem
        self.assertEqual(self.volta(42), [])

    def test_a_bet365_ja_viu_outro_placar(self):
        al = [{"jogo": "x", "selecao": "Over 224.5", "placar_alerta": "102 x 98"}, []]
        self.leu((40, 42, 100, 98), (0, 42, 100, 98))
        self.assertTrue(n.segurar(self.cfg, al, {"id": 1}, 100, 98, "totals", []))
        al[0]["placar_alerta"] = "100 x 98"
        self.assertFalse(n.segurar(self.cfg, al, {"id": 1}, 100, 98, "totals", []))

    def test_voltou_a_correr_na_releitura(self):
        self.leu((36, 42, 100, 98), (18, 42, 100, 98))
        def confere(cfg, al, e, *a):
            p.anotar(e["id"], 42.2, 100, 98)
            return al
        with mock.patch.object(n, "confirmar", confere):
            self.assertEqual(self.volta(42), [])
        self.assertEqual(self.av, [])

    def test_over_de_um_time_tambem_espera(self):
        preco = {"totals": {224.5: {"over": 1.9, "under": 1.9}}, "spreads": {-2.5: {"home": 1.9, "away": 1.9}}, "horas": {}}
        vai = lambda: n.pontos_de_um_time(self.cfg, {"id": 1, "homeName": "A", "awayName": "B"}, 28.7, 67, 66, (109, 108), 60)
        with mock.patch.object(aovivo_nba, "_time_sem_preco") as f, mock.patch.object(n.el_vivo, "precos", lambda *a, **k: [("Unibet", preco)]):
            self.leu((36, 28.2, 64, 66), (0, 28.7, 67, 66))                    # Bulls x Celtics de 30/12: a cesta acabou de cair
            self.assertFalse(vai())
            f.assert_not_called()
            self.leu((36, 28.7, 67, 66), (0, 28.7, 67, 66))
            vai()
            f.assert_called_once()

    def direta(self, over=1.95, idade=1, linha=224.5, viva=True, ate=5):
        """O jogo 1 correndo, com a ligação direta da bet365 de pé."""
        self.cfg.update(movi_fonte=True, nba_total365_correndo=ate)
        z = lambda s=0: (datetime.now(timezone.utc) - timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")
        q = lambda s, o: {"group_id": "112", "line": "Total", "side": s, "handicap": str(linha), "odds_dec": o}
        d = lambda sk: {"server_time": z(), "matches": [{"home": "TOR Raptors", "away": "DEN Nuggets", "in_play": True, "last_live_seen": z(idade), "quotes": [q("Over", over), q("Under", 1.85)]}]} if viva else None
        n.fonte365._LIDO.clear()
        self.addCleanup(n.fonte365._LIDO.clear)
        for m in (mock.patch.object(n.fonte365.movi_ws, "resposta", d), mock.patch.object(n.fonte365.movi, "_chave", lambda: "x"), mock.patch.object(n.fonte365.movi, "_abrir", lambda sk: {"matches": []}),
                  mock.patch.object(n.fonte365.movi, "_contar", lambda *a: None)):
            m.start()
            self.addCleanup(m.stop)
        self.leu((36, 41.4, 98, 98), (18, 41.7, 100, 98))
        return self.volta(42)

    def test_total_da_bet365_direta_nao_espera(self):
        (a, msg), = self.direta()
        self.assertEqual((a["selecao"], a["casa"], a["correndo"]), ("Over 224.5", "bet365", True))
        self.assertIn("Jogo correndo", msg[-1][0])
        i = next(i for i, (t, _) in enumerate(msg) if t.startswith("➡️"))         # a regra de entrada vem logo abaixo da aposta, com a mesma mínima
        self.assertEqual(msg[i + 1][0], f"🚫 Abaixo de {msg[i][0].split('mín ')[1]}, linha pior ou placar diferente: pule")
        self.assertEqual(self.volta(42), [])                                   # uma aposta, um alerta

    def test_sem_a_propline_tambem_avisa_que_corre(self):
        """Kings x Nets, 31/12/2026: sem a PropLine, o alerta da bet365 saiu com o jogo correndo e sem o aviso."""
        with mock.patch.object(p, "ativa", lambda: False), mock.patch.object(n, "MARCAS", (36, 39)):
            (a, msg), = self.direta()
        self.assertEqual((a["casa"], a["correndo"]), ("bet365", True))
        self.assertIn("Jogo correndo", msg[-1][0])

    def test_total_da_bet365_espera_se_o_preco_nao_e_de_agora(self):
        self.assertEqual(self.direta(idade=20), [])

    def test_total_espera_sem_a_ligacao_direta(self):
        self.assertEqual(self.direta(viva=False), [])

    def test_total_da_bet365_espera_se_desligado(self):
        self.assertEqual(self.direta(ate=0, idade=0), [])

    def test_ainda_paga(self):
        self.direta()
        al = {"sport_key": "basketball_nba", "casa": "bet365", "mercado": "totals", "casa_time": "Toronto Raptors", "fora_time": "Denver Nuggets", "selecao": "Over 224.5", "odd": 1.9}
        f = n.fonte365.ainda_paga
        self.assertEqual([f(al, 5), f({**al, "odd": 1.96}, 5), f({**al, "selecao": "Over 223.5"}, 5), f({**al, "casa": "Unibet"}, 5), f({**al, "mercado": "spreads"}, 5), f(al, 0)],
                         [True, False, False, False, False, False])

    def test_parado_ha(self):
        self.assertEqual(p.parado_ha(9), 0)
        self.leu((90, 42, 1, 1), (60, 41, 1, 1), (40, 42, 1, 1), (10, 42, 1, 1), jogo=9)
        self.assertAlmostEqual(p.parado_ha(9), 30, delta=.5)                   # só o trecho seguido conta

    def test_handicap_tambem_espera(self):
        self.dois(-4.5, (100, -120))
        self.leu((36, 19.4, 47, 46), (18, 19.7, 50, 46))
        self.assertEqual((self.joga(20, 50, 46), self.av), ([], []))
        self.leu((36, 20, 50, 46), (18, 20, 50, 46))
        (a, _), = self.joga(20, 50, 46)
        self.assertEqual(a["selecao"], f"{C} -4.5")
        self.assertIn("nba|1|hcp", self.av)

    def test_desligado_sai_na_hora(self):
        self.cfg["nba_relogio_parado"] = 0
        self.assertEqual(len(self.volta(42)), 1)


if __name__ == "__main__":
    unittest.main()
