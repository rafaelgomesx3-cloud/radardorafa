"""Basquete no modelo atual com o futebol no novo ("basquete_atual"), e o modelo novo da NBA só anotando (29/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aovivo_nba as n
import coletor
import fontes
import oddspapi
import sem_preco
import sombra_nba
from teste_nba_novo import Nba

BASE = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
CFG = {**BASE, "fontes_diretas": False, "basquete_atual": True, "so_fontes_pagas": False, "nba_sombra": True}
PIN, KAMBI = coletor.PIN, coletor.KAMBI


def desligar():
    fontes.LIGADO[0] = fontes.BASQ_ATUAL[0] = False
    fontes.JOGOS_BASQ.clear()


class Porta(unittest.TestCase):
    def setUp(self):
        self.addCleanup(desligar)
        coletor.LIDAS.clear()
        coletor._FONTE.clear()
        self.saiu = []
        lista = {"events": [{"event": {"id": 1028754267}}]}
        m = mock.patch.object(coletor, "_abrir", lambda u, t, f: self.saiu.append(u) or lista)
        m.start()
        self.addCleanup(m.stop)

    def test_so_o_basquete_sai_direto(self):
        fontes.ligar(dict(CFG))
        jogo = f"{KAMBI}/betoffer/event/1028754267.json?lang=en_GB"
        futebol = (f"{PIN}/sports/29/matchups/live", f"{PIN}/leagues/1980/matchups", f"{PIN}/leagues/4871/matchups", f"{PIN}/sports/33/leagues", f"{KAMBI}/listView/tennis.json", f"{KAMBI}/listView/all/all/all/all/in-play.json", jogo)
        for u in futebol:                                             # o jogo ainda não foi visto em lista nenhuma de basquete
            self.assertFalse(fontes.direta(u), u)
        for u in (n.KAMBI_NBA, f"{PIN}/sports/4/markets/live/straight", f"{PIN}/leagues/487/matchups", f"{PIN}/leagues/382/markets/straight"):
            coletor._json(u)
        self.assertEqual(len(self.saiu), 4)
        coletor._json(jogo)
        self.assertEqual(self.saiu[-1], jogo)
        self.assertFalse(fontes.direta(f"{KAMBI}/betoffer/event/1028754267,99.json"))    # pacote com jogo de outro esporte

    def test_sem_a_chave_nada_sai(self):
        fontes.ligar({**CFG, "basquete_atual": False})
        for u in (n.KAMBI_NBA, f"{PIN}/sports/4/matchups/live", f"{PIN}/leagues/487/matchups"):
            self.assertFalse(fontes.direta(u))
        self.assertIsNotNone(coletor._novas(basquete=True))

    def test_quem_pergunta_pelo_esporte(self):
        fontes.ligar(dict(CFG))
        self.assertIsNone(coletor._novas(basquete=True))
        self.assertIsNotNone(coletor._novas())
        self.assertEqual((coletor.casa_ao_vivo(True), coletor.casa_ao_vivo()), ("Unibet (Kambi)", "API-Football (confira na sua casa)"))
        self.assertTrue(oddspapi._vale("basketball_nba"))
        self.assertFalse(oddspapi._vale("soccer_epl"))

    def test_regras_de_cada_modelo(self):
        c = dict(CFG)
        fontes.ligar(c)
        self.assertEqual((c["nba_ev_rolando"], c["nba_time_over"], c["tenis_ativo"], c["aovivo_confirma_futebol"], c["aovivo_confirma_dia"]), (.06, [36, 44], False, 0, BASE["aovivo_confirma_dia"]))
        c = {**CFG, "basquete_atual": False}
        fontes.ligar(c)
        self.assertEqual((c["nba_ev_rolando"], c["nba_time_over"], c["aovivo_confirma_dia"]), (.04, [24, 44], 0))

    def test_pontos_de_um_time_so_dos_36(self):
        fora = lambda t, lado="Over": n.fora_da_janela(CFG, "nba", t, "pontos_time", lado)
        self.assertEqual([fora(t) for t in (24, 35.9, 36, 44, 44.1)], [True, True, False, False, True])
        self.assertTrue(fora(40, "Under"))
        self.assertFalse(n.fora_da_janela(CFG, "nba", 10, "totals", "Under"))
        self.assertIsNotNone(n.destaque(CFG, "nba", 25, "spreads", "home", -3.5))          # a estrela do handicap segue desde os 24

    def test_lista_da_conferencia_marca_o_jogo(self):
        fontes.ligar(dict(CFG))
        p = {"evento_id": "k777", "casa": "Unibet (Kambi)", "esporte": "Basquete", "casa_time": "A", "fora_time": "B", "mercado": "totals", "selecao": "Over 200.5"}
        with mock.patch.object(coletor.time, "sleep", lambda s: None):
            coletor.conferir_kambi([p, {**p, "evento_id": "k888", "esporte": "Futebol"}])
        self.assertEqual([("777" in u, "888" in u) for u in self.saiu], [(True, False)])


class Sombra(Nba):
    """Os mesmos jogos simulados de teste_nba_novo.py, agora com o basquete no modelo atual."""
    def setUp(self):
        super().setUp()
        self.addCleanup(desligar)
        self.cfg = dict(CFG)
        fontes.ligar(self.cfg)
        m = mock.patch.object(sombra_nba, "ARQ", Path(self.tmp.name) / "sombra.json")
        m.start()
        self.addCleanup(m.stop)

    def test_so_anota(self):
        self.linhas(220.5, 1.95, 1.85)
        coletor.RITMO.update(jogos=0, falha=False)
        linhas = []
        with mock.patch.object(n.linhas_nba, "anotar", lambda *a: linhas.append(1)), mock.patch.object(n.turno, "basquete", lambda *a: linhas.append(1)):
            self.assertGreaterEqual(sombra_nba.rodar(self.cfg), 1)
            self.assertEqual(sombra_nba.rodar(self.cfg), 0)                    # a mesma vaga não se repete
        plan = sombra_nba.ler()
        self.assertIn(("totals", "Over 220.5", "pendente"), [(p["mercado"], p["selecao"], p["resultado"]) for p in plan])
        self.assertEqual((self.enviados, linhas, coletor.RITMO["jogos"], coletor.RITMO["falha"], sem_preco.ler()), ([], [], 0, False, []))
        self.assertIn("modelo novo (só anota)", sombra_nba.resumo(plan, []))

    def test_erro_nao_atrapalha_e_desliga(self):
        with mock.patch.object(n, "checar", side_effect=RuntimeError("x")):
            self.assertEqual(sombra_nba.rodar(self.cfg), 0)
        self.assertEqual(sombra_nba.rodar({**self.cfg, "nba_sombra": False}), 0)

    def test_modelo_atual_sem_espn(self):
        """Unibet contra a Pinnacle, com a linha de antes do jogo guardada e nenhuma leitura da ESPN."""
        agora = datetime.now(timezone.utc)
        ev = {"event": {"id": 1028, "homeName": "Boston Celtics", "awayName": "Miami Heat", "start": (agora - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")},
              "liveData": {"matchClock": {"minute": 38, "second": 0, "periodId": "QUARTER4", "running": False}, "score": {"home": "92", "away": "85"}}}
        P = {("Boston Celtics", "Miami Heat"): {"h2h": {}, "spreads": {}, "totals": {220.5: {"over": 1.80, "under": 2.05}}, "times": {"home": {}, "away": {}}}}
        of = {"h2h": {}, "spreads": {}, "totals": {220.5: {"Over": 2.0, "Under": 1.8}}, "parciais": {}}
        n.IDADE_PIN["s"] = 10
        self.addCleanup(n.IDADE_PIN.clear)
        with mock.patch.object(coletor, "_json", lambda u, t=25: {"events": [ev]}), mock.patch.object(n, "pinnacle_nba", lambda i: P), mock.patch.object(coletor, "kambi_ofertas", lambda e, u=None: of), \
             mock.patch.object(n.sincronia, "adiantar", lambda u: None), mock.patch.object(n.sincronia, "diferenca", lambda *a: 5), mock.patch.object(n.acompanhar, "basquete", lambda *a: None), \
             mock.patch.object(n.linha_pre, "pinnacle", lambda i: 6.5), mock.patch.object(n.linhas_nba, "anotar", lambda *a: None), mock.patch.object(n, "_espn", side_effect=AssertionError("leu a ESPN")):
            al = n.checar(self.cfg, [], {})
        self.assertEqual([(a["selecao"], a["casa"]) for a, _ in al], [("Over 220.5", "Unibet (Kambi)")])
        self.assertNotIn("conta_propria", al[0][0])
        self.assertEqual(n.LINHA_PRE[1028], 6.5)


for _k in dir(Nba):
    if _k.startswith("test_"):
        setattr(Sombra, _k, None)                                        # os testes dele rodam no arquivo próprio
del Nba

if __name__ == "__main__":
    unittest.main()
