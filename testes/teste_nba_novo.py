"""NBA ao vivo do modelo de 30/12: placar e odds da balldontlie, preço justo pela nossa conta, pontos de um time sem preço e 5 consultas por minuto."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import time
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import aovivo_nba as n
import balldontlie
import bot
import coletor
import fontes
import linha_pre
import nba_perfil
import sem_preco

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "basquete_atual": False, "so_fontes_pagas": False, "nba_sem_odd": True}
AGORA = datetime.now(timezone.utc)
CASA, FORA = "Boston Celtics", "Miami Heat"


class Nba(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        for x in (fontes._COPIA, fontes._VEZ, coletor.LIDAS, n.PLACARES, n.PONTOS, n.PRE_TOTAL, n.LINHA_PRE, n._ULTIMA):
            x.clear()
        antes = balldontlie.POR_MINUTO
        self.addCleanup(setattr, balldontlie, "POR_MINUTO", antes)
        fontes.ligar(CFG)
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        self.enviados, self.quase, self.lidas, self.odd = [], [], [], {}
        for m in (mock.patch.object(balldontlie, "dia_ao_vivo", lambda d: self.jogos), mock.patch.object(balldontlie, "odds", self.odds), mock.patch.object(sem_preco, "ARQ", t / "sp.json"),
                  mock.patch.object(linha_pre, "ARQ", t / "lp.json"), mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("saiu para a internet")),
                  mock.patch.object(analista, "_get", side_effect=AssertionError("leu a ESPN")), mock.patch.object(n.sincronia, "lista_vazia", lambda u: False),
                  mock.patch.object(n.agenda, "pular_basquete", lambda *a: False), mock.patch.object(n.economia, "pula_basquete", lambda *a: False),
                  mock.patch.object(n.contexto, "necessidade_nba", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 28.0), mock.patch.object(nba_perfil, "q4_info", lambda *a: None),
                  mock.patch.object(n, "quase", lambda av, ch, l, m: self.quase.append((l["mercado"], l["selecao"], m))),
                  mock.patch.object(bot, "enviar", lambda c, l, push=None: self.enviados.append("\n".join(x for x, _ in l)))):
            m.start()
            self.addCleanup(m.stop)
        self.jogo(38, 92, 85)

    def odds(self, i):
        self.lidas.append(i)
        return [{"game_id": i, "vendor": "betrivers", "updated_at": AGORA.strftime("%Y-%m-%dT%H:%M:%SZ"), **self.odd}]

    def jogo(self, minuto, casa, fora, relogio=None, i=9, inicio=None):
        q = int(minuto // 12) + 1
        j = {"id": i, "datetime": (inicio or AGORA - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "home_team": {"full_name": CASA}, "visitor_team": {"full_name": FORA},
             "home_team_score": casa, "visitor_team_score": fora, "period": q, "status": f"Q{q}", "time": relogio or f"Q{q} {int(12 * q - minuto)}:00"}
        self.jogos = [j]
        return j

    def linhas(self, total, over, under, hcp=None, h=1.91, a=1.91):
        am = lambda d: round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))
        self.odd = {"total_value": str(total), "total_over_odds": am(over), "total_under_odds": am(under)}
        if hcp is not None:
            self.odd.update(spread_home_value=str(hcp), spread_away_value=str(-hcp), spread_home_odds=am(h), spread_away_odds=am(a))

    def rodar(self):
        coletor.LIDAS.clear()
        coletor.RITMO.update(jogos=0, falha=False)
        return n.checar(CFG, [], {})

    def test_total_pela_nossa_conta(self):
        self.linhas(220.5, 1.95, 1.85)                                # projeção: 92+85 + 2 x 28 x 10/12 = 223,7
        al = self.rodar()
        reg = next(a for a, _ in al if a["mercado"] == "totals")
        self.assertEqual((reg["selecao"], round(reg["odd"], 2), reg["casa"], reg["conta_propria"]), ("Over 220.5", 1.95, "BetRivers (confira na sua casa)", True))
        self.assertTrue(any("⭐" in t for a, l in al for t, _ in l))
        self.assertEqual((coletor.RITMO["jogos"], coletor.RITMO["falha"]), (1, False))

    def test_bola_rolando_pede_4(self):
        """Valor entre 4 e 6% alerta com a bola rolando; abaixo de 4%, não. Fora do modelo novo continua 6%."""
        self.assertEqual(CFG["nba_ev_rolando"], .04)
        antigo = {"fontes_diretas": True, "nba_ev_rolando": .06, "nba_ev_rolando_novo": .04}
        fontes.ligar(antigo)
        self.assertEqual(antigo["nba_ev_rolando"], .06)
        fontes.ligar(CFG)
        vistos = {}
        for total in (220.5, 221.5, 222.5):
            for over in (1.8, 1.85, 1.9, 1.95):
                for x in (fontes._COPIA, fontes._VEZ, coletor.LIDAS, n.PLACARES, n.PONTOS, n._ULTIMA):
                    x.clear()
                self.linhas(total, over, 1.85)
                al = [a for a, _ in self.rodar() if a["mercado"] == "totals" and a["selecao"].startswith("Over")]
                if al:
                    vistos[total, over] = al[0]["ev"]
        self.assertTrue(any(.04 <= v < .06 for v in vistos.values()), vistos)
        self.assertTrue(all(v >= .04 for v in vistos.values()), vistos)

    def test_filtro_de_qualidade(self):
        f = lambda dec, merc, lado, h=0, dif=0, pre=None, liga="nba", cfg=CFG: n.fora_do_filtro(cfg, liga, dec, merc, lado, h, dif, pre)
        for dec, lado, fora in ((10, "Over", True), (23.9, "Over", True), (24, "Over", False), (30, "Under", True), (36, "Under", False), (43, "Over", False)):
            self.assertEqual(f(dec, "totals", lado), fora, (dec, lado))
        for lado, h, dif, pre, fora in (("home", -5.5, 8, 6, False), ("away", -3.5, -5, 4, False),             # quem dá pontos: sempre
                                        ("away", 9.5, 10, 6, False), ("home", 9.5, -10, -6, False),              # zebra perdendo
                                        ("away", 2.5, -3, 6, True), ("home", 2.5, -3, 6, True), ("away", 9.5, 10, None, True)):   # zebra ganhando, favorito perdendo, sem linha
            self.assertEqual(f(10, "spreads", lado, h, dif, pre), h > 0, (lado, h, dif, pre))                    # no ar: só quem dá pontos
            self.assertEqual(f(10, "spreads", lado, h, dif, pre, cfg=dict(CFG, nba_filtro={**CFG["nba_filtro"], "zebra_perdendo": True})), fora, (lado, h, dif, pre))
        self.assertFalse(f(10, "totals", "Over", liga="euroleague"))
        self.assertFalse(f(10, "totals", "Over", cfg=dict(CFG, nba_filtro=None)))
        self.assertFalse(f(10, "pontos_time", "Under"))                                                         # tem a regra própria

    def test_filtro_no_monitor(self):
        """O total que sairia no 1º tempo só fica anotado e não toma a vaga; dos 24 min em diante, sai."""
        saiu = {}
        for minuto, casa, fora in ((18, 46, 42), (38, 92, 85)):
            for x in (fontes._COPIA, fontes._VEZ, coletor.LIDAS, n.PLACARES, n.PONTOS, n._ULTIMA, n.PRE_TOTAL):
                x.clear()
            self.quase.clear()
            self.jogo(minuto, casa, fora)
            self.linhas({18: 222.5, 38: 220.5}[minuto], 1.95, 1.85)
            vagas = {}
            coletor.RITMO.update(jogos=0, falha=False)
            al = [a for a, _ in n.checar(CFG, [], vagas) if a["mercado"] == "totals"]
            saiu[minuto] = (len(al), sum(vagas.values()), [m for k, _, m in self.quase if k == "totals"])
        self.assertEqual(saiu[18][:2], (0, 0))
        self.assertIn(n.FILTRO_NBA, saiu[18][2])
        self.assertEqual(saiu[38][:2], (1, 1))

    def test_revisao_da_nba(self):
        plan = [{"filtro_nba": True, "odd": 1.9, "resultado": "ganhou" if i < 50 else "perdeu"} for i in range(100)]
        cartas = []
        n.revisao.FEITAS.clear()
        self.addCleanup(n.revisao.FEITAS.clear)
        self.linhas(220.5, 1.95, 1.85)
        import aviso_dono
        with mock.patch.object(n, "_ao_vivo", lambda: plan), mock.patch.object(aviso_dono, "enviar", lambda t, x: cartas.append(t)):
            r = self.rodar()
        self.assertEqual((len(cartas), r[0][0]["filtro_nba"], r[0][0]["filtro_nba_revisto"]), (1, True, 2))      # avisa e o alerta segue

    def test_linha_no_lugar_nao_alerta(self):
        self.linhas(223.5, 1.91, 1.91)
        self.assertEqual(self.rodar(), [])
        self.assertEqual(self.enviados, [])

    def test_handicap_precisa_da_linha_de_antes(self):
        self.linhas(223.5, 1.91, 1.91, -5.5, 1.95, 1.85)
        self.assertEqual(self.rodar(), [])
        n.LINHA_PRE.clear()
        linha_pre.ARQ.write_text(json.dumps({"9": {"linha": 8.0, "inicio": AGORA.isoformat()}}), encoding="utf-8")
        fontes._COPIA.clear(), fontes._VEZ.clear()
        r = self.rodar()
        self.assertEqual([a["selecao"] for a, _ in r], [f"{CASA} -5.5"])

    def test_linha_de_antes_fica_guardada(self):
        self.jogo(1, 0, 0, inicio=AGORA + timedelta(minutes=15))
        self.jogos[0].update(period=0, time=None, status="7:30 pm ET")
        self.linhas(223.5, 1.91, 1.91, -6.5)
        fontes.pre_nba()
        fontes.pre_nba()
        self.assertEqual((linha_pre.pinnacle(9), self.lidas), (6.5, [9]))   # uma leitura só

    def test_pontos_do_time_sem_preco(self):
        self.linhas(211.5, 1.91, 1.91, -3.5)                           # casa espera 107,5 do Celtics; a nossa conta, 115
        self.rodar()
        self.assertEqual(len(self.enviados), 1)
        self.assertIn(f"{CASA} Over 107.5 pontos: entre só com odd 1.", self.enviados[0])
        self.assertEqual(len(__import__("re").findall(r"\d\.\d\d", self.enviados[0])), 1)      # uma odd só
        p = sem_preco.ler()[0]
        self.assertGreaterEqual(p["prob"] * p["odd_minima"], 1.09)
        self.assertNotIn("odd", p)
        fontes._COPIA.clear(), fontes._VEZ.clear()
        self.rodar()
        self.assertEqual(len(self.enviados), 1)                        # um por jogo

    def test_pontos_do_time_sem_odd_so_anota(self):
        self.linhas(211.5, 1.91, 1.91, -3.5)
        with mock.patch.dict(CFG, nba_sem_odd=False):
            self.rodar()
        self.assertEqual((self.enviados, len(sem_preco.ler())), ([], 1))

    def test_sem_preco_so_na_janela(self):
        self.jogo(18, 50, 40)
        self.linhas(211.5, 1.91, 1.91, -3.5)
        self.rodar()
        self.assertEqual(self.enviados, [])

    def test_odd_parada_nao_vale(self):
        self.linhas(216.5, 1.95, 1.85)
        self.odd["updated_at"] = (AGORA - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(self.rodar(), [])

    def test_cinco_por_minuto(self):
        balldontlie.POR_MINUTO = 5                                   # plano grátis: as odds só têm 2 vagas por minuto
        ids = [(i, i == 3) for i in range(1, 6)]
        t = [1000.0]
        with mock.patch.object(time, "monotonic", lambda: t[0]):
            a = fontes.vez_nba(ids)
            self.assertEqual(len(a), 2)
            self.assertIn(3, a)                                        # a janela boa passa na frente
            self.assertEqual(fontes.vez_nba(ids), set())
            t[0] += 61
            b = fontes.vez_nba([(i, False) for i, _ in ids])
            self.assertFalse(a & b)                                    # depois, quem ainda não leu
            balldontlie.POR_MINUTO = 600
            self.assertEqual(len(fontes.vez_nba(ids)), 5)

    def test_euroleague_nao_quebra_o_ritmo(self):
        coletor.RITMO.update(jogos=0, falha=False)
        self.assertEqual(n.checar(CFG, [], {}, "euroleague"), [])
        self.assertFalse(coletor.RITMO["falha"])


if __name__ == "__main__":
    unittest.main()
