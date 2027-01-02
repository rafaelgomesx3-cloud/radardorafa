"""Futebol ao vivo do modelo de 30/12: só o API-Football. Gols pela nossa conta, canto limite com o acréscimo previsto pelos lances e alerta sem preço no 1º tempo."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import api_futebol
import aovivo
import bot
import canto_limite as cl
import coletor
import fontes
import fotos_cantos
import sem_preco

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "basquete_atual": False, "so_fontes_pagas": False}
COM_AVISO = {**CFG, "canto_limite_aviso": True}   # desligado desde 29/12/2026, a pedido do usuário
AGORA = datetime.now(timezone.utc)
V = {"id": 7, "liga": "Brasileirão Série A", "jogo": "A x B", "inicio": AGORA.isoformat(), "per": "FIRST_HALF", "min": 39, "placar": [1, 1], "corre": True, "cantos": [3, 2], "verm": [0, 0]}
LANCES = [("gol", 10, 0, "c"), ("gol", 20, 0, "f"), ("var", 25, 0, "c"), ("amar", 30, 0, "f")]


def odd(nome, linha, over, under):
    return {"name": nome, "values": [{"value": "Over", "odd": str(over), "handicap": str(linha)}, {"value": "Under", "odd": str(under), "handicap": str(linha)}]}


class Vivo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        for x in (fontes._COPIA, fontes.VISTOS_FIM, coletor.LIDAS, aovivo.HIST, aovivo._K_VOLTA, cl.NARRACAO):
            x.clear()
        cl.FILA.clear()
        fontes.ligar(CFG)
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        self.enviados, self.pedidos, self.fx, self.odds, self.gols_odds = [], [], None, [], None
        self.avisados = []
        self.fav = {"x": {"casa": "Casa Pia", "fora": "Famalicao", "liga": "Primeira Liga", "inicio": AGORA.isoformat(), "odd_casa": 2.5, "odd_fora": 2.8, "over25": .58}}
        for m in (mock.patch.object(api_futebol, "pegar", self.api), mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("saiu para a internet")),
                  mock.patch.object(sem_preco, "ARQ", t / "sp.json"), mock.patch.object(cl, "ARQ", t / "cl.json"), mock.patch.object(fotos_cantos, "PASTA", t),
                  mock.patch.object(fotos_cantos, "salvar_placares", lambda a: None), mock.patch.object(cl, "FAV", self.fav), mock.patch.object(cl, "PERFIL", [None]),
                  mock.patch.object(cl, "contexto_jogo", lambda v, t: []), mock.patch.object(bot, "enviar", lambda c, l, push=None: self.enviados.append("\n".join(x for x, _ in l)))):
            m.start()
            self.addCleanup(m.stop)

    def api(self, rota, essencial=False, **p):
        self.pedidos.append(rota)
        if rota == "fixtures":
            return [self.fx] if "ids" in p or self.fx["fixture"]["date"].startswith(p["date"]) else []
        if rota == "odds/live":
            g = self.gols_odds or (self.fx["goals"]["home"], self.fx["goals"]["away"])
            return [{"fixture": {"id": 7}, "status": {}, "teams": {"home": {"goals": g[0]}, "away": {"goals": g[1]}}, "odds": self.odds}]
        self.fail(rota)

    def jogo(self, minuto, gols=(1, 1), chutes=(5, 4), no_gol=(2, 1), cantos=(3, 2), short=None, eventos=()):
        st = lambda i: [{"type": "Total Shots", "value": chutes[i]}, {"type": "Shots on Goal", "value": no_gol[i]}, {"type": "Corner Kicks", "value": cantos[i]}, {"type": "Goalkeeper Saves", "value": 1}]
        self.fx = {"fixture": {"id": 7, "date": (AGORA - timedelta(minutes=minuto + 10)).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                               "status": {"short": short or ("1H" if minuto <= 45 else "2H"), "elapsed": minuto, "extra": None}},
                   "league": {"id": 94, "season": 2026}, "teams": {"home": {"id": 1, "name": "Casa Pia"}, "away": {"id": 2, "name": "Famalicao"}},
                   "goals": {"home": gols[0], "away": gols[1]}, "statistics": [{"team": {"id": 1}, "statistics": st(0)}, {"team": {"id": 2}, "statistics": st(1)}],
                   "events": [{"type": t, "detail": d, "team": {"id": 1}, "time": {"elapsed": m, "extra": None}} for t, d, m in eventos]}

    def volta(self):
        fontes._COPIA.clear()
        coletor.LIDAS.clear()
        aovivo._K_VOLTA.clear()
        coletor.RITMO.update(jogos=0, falha=False)
        return aovivo.checar(CFG, self.fav, self.avisados)

    def test_gols_pela_nossa_conta(self):
        self.jogo(50)
        self.assertEqual(self.volta(), [])
        self.assertNotIn("odds/live", self.pedidos)                  # sem pressão conhecida, não lê odds
        self.jogo(60, chutes=(10, 7), no_gol=(4, 3), cantos=(5, 3))
        p = aovivo.chance_mais(1, 60, .58)
        self.odds = [odd("Over/Under Line", 2.5, round(1.12 / p, 2), 3.2)]
        al = self.volta()
        self.assertEqual([(a["selecao"], a["casa"], a["sem_pinnacle"]) for a, _ in al], [("Over 2.5", "bet365", True)])
        self.assertFalse(coletor.RITMO["falha"])                     # a falta da Pinnacle não deixa o monitor lento
        self.assertEqual(self.pedidos.count("odds/live"), 1)

    def test_over_so_pela_nossa_conta_fica_anotado(self):
        """Trocação, favorito perdendo, over à frente e over limite: valor de 5% só na nossa conta não alerta; com a odd da casa junto, alerta."""
        self.fav["x"].update(odd_casa=1.6, odd_fora=5.0)                 # Casa Pia favorito e perdendo por 1
        p, q = aovivo.chance_mais(1, 60, .58), []
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append((l["selecao"], m))):
            for odd_over, odd_under, sai in ((1.07 / p, 2.4, 0), (1.14 / p, 2.3, 1)):
                aovivo.HIST.clear()
                self.avisados = []
                self.jogo(50, gols=(0, 1))
                self.volta()
                self.jogo(60, gols=(0, 1), chutes=(10, 7), no_gol=(4, 3))
                self.odds = [odd("Over/Under Line", 1.5, round(odd_over, 2), odd_under)]
                al = self.volta()
                if not sai:
                    self.assertEqual(al, [])
                    self.assertIn(("Over 1.5", aovivo.SO_NOSSA), q)
                else:
                    self.assertEqual([(a["selecao"], a["odd_propria"]) for a, _ in al], [("Over 1.5", True)])
                    self.assertGreaterEqual(al[0][0]["ev"], .03)

    def _valor(self, alvo, gols, minuto, placar=(1, 1), under=1.8, cfg=None, forca=(10, 7), no_gol=(4, 3), liga=False):
        """Uma volta com a odd de mais `gols` que dá o valor `alvo`; devolve (alertas, anotações do teste)."""
        c = {**CFG, **(cfg or {})}
        p, q = aovivo.chance_mais(gols, minuto, .58, fator=aovivo.gols_da_liga(c, "Primeira Liga") if gols == 2 or liga else 1), []
        o = min((abs(aovivo.odd_propria.mista(p, x / 100, under) * x / 100 - 1 - alvo), x / 100) for x in range(150, 351))[1]
        aovivo.HIST.clear()
        aovivo._GOLS_VISTOS.clear()       # "jogo louco" de outro teste
        self.avisados = []
        self.jogo(minuto - 10, gols=placar)
        self.volta()
        self.jogo(minuto, gols=placar, chutes=forca, no_gol=no_gol)
        self.odds = [odd("Over/Under Line", sum(placar) + gols - .5, o, under)]
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append((l["selecao"], m, round(l["ev"], 2)))), mock.patch.dict(CFG, cfg or {}):
            al = [a["selecao"] for a, _ in self.volta()]
        self.notas = q
        return al, [x[:2] for x in q if "(teste)" in x[1] and "0 a 3%" in x[1]]

    def test_over_a_frente_de_0_a_3_so_anota(self):
        """Teste silencioso (usuário, 02/01/2027): mais 2 gols, 46 a 65', valor de 0 a 3%: anota e não alerta."""
        sim = [("Over 3.5", aovivo.FRENTE_TESTE)]
        self.assertEqual(self._valor(.015, 2, 56), ([], sim))
        self.assertEqual(self._valor(-.02, 2, 56), ([], []))
        self.assertEqual(self._valor(.05, 2, 56), (["Over 3.5"], []))                                   # 3%+: o alerta de sempre
        self.assertEqual(self._valor(.015, 2, 56, cfg={"teste_valor_0_3": False}), ([], []))
        self.assertEqual(self._valor(.015, 2, 56, forca=(5, 4), no_gol=(2, 1)), ([], []))                               # sem pressão: fora dos critérios
        self.assertEqual(self._valor(.015, 2, 67, under=1.3)[1], [])                                     # depois dos 65'
        self.assertEqual(self._valor(.015, 2, 56, placar=(0, 0))[1], [])                                 # 0 x 0 segue barrado

    def test_over_limite_de_0_a_3_anota_so_sem_alerta(self):
        """Mesmo teste no over limite, 70 a 80': o alerta pelo método já aceita essa faixa; o que ele manda não é anotado de novo."""
        sem = {"over_limite_metodo": False}
        self.assertEqual(self._valor(.015, 1, 74), (["Over 2.5"], []))
        self.assertEqual(self._valor(.015, 1, 74, cfg=sem), ([], [("Over 2.5", aovivo.LIMITE_TESTE)]))
        self.assertEqual(self._valor(-.02, 1, 74, cfg=sem), ([], []))
        self.assertEqual(self._valor(.015, 1, 68, cfg=sem)[1], [])
        self.assertEqual(aovivo._TESTE_VALOR, [])

    def test_odd_justa_por_campeonato(self):
        """Usuário, 02/01/2027: no over à frente o campeonato entra na conta e alerta; no over limite só anota; liga não medida fica como era."""
        mx = mock.patch.dict(aovivo.GOLS_LIGA, {"soccer_portugal_primeira_liga": 1.25})
        m = lambda *a, **k: round(aovivo.chance_mais(*a, **k), 4)
        self.assertGreater(m(2, 56, .58, fator=1.1), m(2, 56, .58))
        self.assertEqual((aovivo.gols_da_liga(CFG, "Liga MX"), aovivo.gols_da_liga(CFG, "Liga Saudita"), aovivo.gols_da_liga({}, "Liga MX")), (1.108, 1, 1))
        self.assertTrue(set(aovivo.GOLS_LIGA) <= set(aovivo.SPORT.values()))
        with mx:
            self.assertEqual(self._valor(.04, 2, 56)[0], ["Over 3.5"])                           # 4% com o campeonato, abaixo de 3% sem ele
            o = self.odds
        self.avisados = []
        self.odds = o
        with mock.patch.dict(CFG, {"ajuste_campeonato": False}):
            self.assertEqual(self.volta(), [])                                                   # a mesma odd, sem o ajuste: nada
        with mx:
            self.avisados = []
            a = self.volta()[0][0]
            self.assertEqual((a["gols_liga"], a["ev"] >= .03 > a["ev_sem_liga"]), (1.25, True))
            self.assertEqual(self._valor(.01, 1, 74, cfg={"over_limite_metodo": False}, liga=True)[0], [])
            self.assertEqual([x[:2] for x in self.notas if x[1] == aovivo.LIMITE_LIGA], [("Over 2.5", aovivo.LIMITE_LIGA)])
            p = aovivo.chance_mais(1, 60, .58)                                                   # mais 1 gol dos 46 aos 65': conta de sempre
            self.assertFalse(aovivo.na_frente(CFG, 60, 2, 2.5) or aovivo.na_frente(CFG, 66, 2, 3.5) or aovivo.na_frente(CFG, 60, 0, 1.5))
            self.assertEqual(p, aovivo.chance_mais(1, 60, .58, fator=1))

    def test_erro_no_teste_nao_derruba_o_alerta(self):
        with mock.patch.object(aovivo, "_teste_valor", side_effect=ValueError):
            self.assertEqual(self._valor(.05, 2, 56)[0], ["Over 3.5"])

    def test_limite_do_primeiro_tempo(self):
        """A odd do 1º tempo vem do API-Football e precisa concordar com a nossa conta."""
        p, q = aovivo.chance_1t(25, .58), []
        with mock.patch.object(aovivo, "quase", lambda av, ch, l, m: q.append((l["mercado"], m))):
            for x, under, sai in ((1.07, 1.75, 0), (1.14, 1.75, 1)):
                aovivo.HIST.clear()
                self.avisados = []
                self.jogo(15, gols=(0, 0), chutes=(1, 1), no_gol=(0, 0), cantos=(0, 0))
                self.volta()
                self.jogo(25, gols=(0, 0), chutes=(6, 4), no_gol=(3, 1), cantos=(0, 0))
                self.odds = [odd("Over/Under Line (1st Half)", 0.5, round(x / p, 2), under)]
                al = [a for a, _ in self.volta() if a["mercado"] == "gols_1t"]
                # sem valor junto com a casa: só o alerta de qualidade (6+ chutes em liga medida), com a aposta menor; com valor: o over limite normal
                self.assertEqual([(a["selecao"], a["casa"], a.get("odd_propria"), a.get("qualidade_1t"), a["stake"] == 25) for a in al],
                                 [("Over 0.5", "bet365", True if sai else None, None if sai else True, not sai)])
        self.assertEqual(q, [("gols_1t", aovivo.SO_NOSSA)])

    def test_preco_de_antes_do_gol_nao_vale(self):
        self.jogo(50)
        self.volta()
        self.jogo(60, chutes=(10, 7), no_gol=(4, 3))
        self.odds, self.gols_odds = [odd("Over/Under Line", 2.5, 1.9, 1.9)], (1, 0)
        self.assertEqual(self.volta(), [])

    def test_canto_limite_no_fim(self):
        """Acréscimo longo previsto pelos lances + odd que paga: entra. Sem os lances, não."""
        ev = [("Var", "Goal cancelled", 60), ("Var", "Penalty confirmed", 70), ("Goal", "Normal Goal", 30), ("Goal", "Normal Goal", 72)]
        for lances, sai in ((ev, 1), ([], 0)):
            self.setUp()
            for m in (75, 85):
                self.jogo(m, cantos=(5, 4), eventos=lances)
                self.odds = [odd("Asian Corners", 9.5, 1.60, 2.2)]
                self.volta()
                fotos_cantos.gravar(CFG, aovivo._K_VOLTA, lambda i: aovivo.kambi_totais_ao_vivo(i, foto=True), aovivo.momento)
            al = cl.alertas(CFG, aovivo._msg)
            self.assertEqual([(a["selecao"], a["odd"]) for a, _ in al], [("Over 9.5", 1.6)] * sai)
        self.assertEqual(self.enviados, [])                          # no fim do jogo não há alerta sem preço

    def test_canto_odd_estimada(self):
        import ponte
        cl.lances_api(7, LANCES)
        hora = lambda s: (datetime.now(timezone.utc) - timedelta(seconds=s)).isoformat()
        tres = lambda l, o, e: {"name": "Total Corners (3 way) (1st Half)", "values": [{"value": k, "odd": str(x), "handicap": str(l)} for k, x in (("Over", o), ("Exactly", e), ("Under", 3))]}
        ler = lambda s, *odds: ponte.odds_futebol({"fixture": {"id": 7}, "status": {}, "update": hora(s), "odds": list(odds)})
        vazio, cheio = {"escanteios_1t": {}}, {"escanteios_1t": {5.5: {"Over": 1.70, "Under": 2.0}}}
        self.addCleanup(ponte.CANTOS.clear)
        ler(60)
        self.assertEqual(cl.odd_agora(CFG, V, cheio, "1T", 5.5), (1.83, 1.70, "atraso"))        # 60 s: +7,7%
        self.assertEqual(cl.odd_agora(CFG, V, vazio, "1T", 5.5), (1.70, None, "minuto"))        # nenhum mercado de canto do 1T: odd típica dos 39'
        self.assertEqual(cl.odd_agora({**CFG, "canto_odd_estimada": False}, V, cheio, "1T", 5.5), (1.70, 1.70, None))
        ler(0, tres(6, 3.0, 4.0))                                                              # 6 exatos + mais de 6 = Over 5,5
        self.assertEqual(cl.odd_agora(CFG, V, vazio, "1T", 5.5), (1.71, None, "3 opções"))
        ler(0, tres(5, 1.8, 4.0))                                                              # "Over 5" = Over 5,5
        self.assertEqual(cl.odd_agora(CFG, V, vazio, "1T", 5.5)[0], 1.80)
        ler(0, tres(8, 3.0, 4.0))                                                              # a casa já está em outra linha: saiu canto, não estima
        self.assertEqual(cl.odd_agora(CFG, V, vazio, "1T", 5.5)[0], None)
        ponte.odds_futebol({"fixture": {"id": 7}, "status": {"blocked": True}, "update": hora(0), "odds": []})
        self.assertEqual(cl.odd_agora(CFG, V, vazio, "1T", 5.5)[0], None)                       # jogo bloqueado (gol, VAR)
        ler(0, tres(5, 1.8, 4.0))
        self.assertEqual(cl.rodar(CFG, [(V, vazio)], lambda i: None), 1)
        (a, msg), = cl.alertas(CFG, aovivo._msg)
        self.assertEqual((a["odd"], a["odd_origem"], a["odd_lida"]), (1.8, "3 opções", None))
        txt = "\n".join(x for x, _ in msg)
        self.assertIn("@ 1.80 · mín ", txt)
        self.assertNotIn("estimad", txt)

    def test_le_mais_depressa_na_janela_do_canto(self):
        for m, sim in ((30, False), (40, True), (60, False), (85, True)):
            self.jogo(m)
            fontes._COPIA[("ao vivo",)] = (0, [self.fx])
            self.assertEqual(fontes.janela_canto(), sim, m)
            coletor.RITMO.update(jogos=1, falha=False)
            self.assertEqual(aovivo.pausa(CFG), 15 if sim else 30, m)

    def test_primeiro_tempo_sem_preco(self):
        cl.lances_api(7, LANCES)
        n = [cl.alertas_sem_preco(CFG, [(dict(V, min=m), None)], lambda i: None) for m in (37, 38, 39)]
        self.assertEqual(n, [0, 1, 0])                               # um por jogo, só na janela
        self.assertIn("Over 5.5 cantos no 1º tempo: entre só com odd ", self.enviados[0])
        p = sem_preco.ler()[0]
        self.assertGreaterEqual(p["prob"] * p["odd_minima"], 1.045)
        self.assertGreaterEqual(p["odd_minima"], 1.57)
        depois = [float(x.split(" ")[1]) for x in self.enviados[0].split("maior: ")[1].split("\n")[0].split(", ")]
        self.assertEqual(depois, sorted(depois))                     # quanto mais tarde, maior a odd pedida
        self.assertNotIn("odd", p)                                   # sem odd de verdade não entra em conta de lucro

    def test_aviso_antes_da_odd(self):
        cl.lances_api(7, LANCES)
        K = lambda o: {"escanteios_1t": {5.5: {"Over": o, "Under": 2.0}}}
        p = cl.chance(V, "1T", None)[0]
        minima = max(1.57, 1.05 / p)
        r = lambda o, **k: cl.rodar(k.pop("cfg", COM_AVISO), [(dict(V, **k), K(o))], lambda i: None)
        for o, k in ((minima * .85, {}), (minima * .92, {}), (minima * .95, {"min": 42}), (minima * .95, {"verm": [1, 0]}), (minima * .95, {"placar": [3, 0]}), (minima * .95, {"min": 30}), (minima * .95, {"cfg": CFG})):
            r(o, **k)
            self.assertEqual(self.enviados, [], (o, k))
        r(minima * .95)
        r(minima * .96)                                              # um por jogo e tempo
        self.assertEqual(len(self.enviados), 1)
        m = self.enviados[0]
        for x in ("Canto limite do 1º tempo", "Over 5.5 cantos no 1º tempo: entre só com odd ", "Campeonato de muitos cantos", "R$ 50", "não entre"):
            self.assertIn(x, m)
        reg = sem_preco.ler()[0]
        self.assertNotIn("odd", reg)
        self.assertTrue(reg["aviso_canto"])
        r(minima * 1.04)                                             # a odd chegou: o aviso não segura o alerta de verdade
        (linha, _), = cl.alertas(CFG, aovivo._msg)
        self.assertEqual((linha["selecao"], linha["canto_novo"]), ("Over 5.5", True))
        self.assertEqual(len(self.enviados), 1)

    def test_aviso_nao_sai_no_modelo_antigo(self):
        fontes.LIGADO[0] = False
        cl.lances_api(7, LANCES)
        o = max(1.57, 1.05 / cl.chance(V, "1T", None)[0]) * .95
        with mock.patch.object(coletor, "_novas", lambda: False):
            cl.rodar(COM_AVISO, [(V, {"escanteios_1t": {5.5: {"Over": o, "Under": 2.0}}})], lambda i: None)
        self.assertEqual(self.enviados, [])

    def test_quinto_aviso_so_acompanha(self):
        cl.lances_api(7, LANCES)
        sem_preco._salvar([{"evento_id": str(i), "mercado": "totals", "tipo": "Over limite", "resultado": "pendente", "detectada": AGORA.isoformat()} for i in range(COM_AVISO["janela_max_abertas"])])
        cl.avisar_antes(COM_AVISO, V, {"escanteios_1t": {5.5: {"Over": max(1.57, 1.05 / cl.chance(V, "1T", None)[0]) * .95}}}, None)
        self.assertIn("só acompanhe este", self.enviados[0])

    def test_revisao_avisa_e_nao_desliga(self):
        import aviso_dono
        import revisao
        cartas, rever = [], lambda p: revisao.rever(p, "canto_novo", "Canto limite")
        plan = [{"canto_novo": True, "odd": 1.75, "resultado": "ganhou" if i < 55 else "perdeu"} for i in range(100)]
        revisao.FEITAS.clear()
        self.addCleanup(revisao.FEITAS.clear)
        with mock.patch.object(aviso_dono, "enviar", lambda t, x: cartas.append(x)):
            self.assertIsNone(rever(plan[:99]))
            self.assertEqual(rever(plan), 2)                     # 55% com empate em 57%
            self.assertIsNone(rever(plan))                           # um e-mail só
            revisao.FEITAS.clear()
            self.assertIsNone(rever(plan + [{"canto_novo_revisto": 2}]))   # nem depois de reiniciar
            for x in plan[55:60]:
                x["resultado"] = "ganhou"
            self.assertIsNone(rever(plan))
        self.assertIn("55%", cartas[0])
        self.assertEqual(len(cartas), 1)

    def test_sem_odd_nada_sai(self):
        cl.lances_api(7, LANCES)
        for m in (37, 38, 39, 40):
            cl.rodar(CFG, [(dict(V, min=m), None)], lambda i: None)
        self.assertEqual((self.enviados, sem_preco.ler()), ([], []))

    def test_sem_preco_segue_os_criterios(self):
        cl.lances_api(7, LANCES)
        com = {"escanteios_1t": {5.5: {"Over": 1.7, "Under": 2.0}}}
        for v, K in ((dict(V, verm=[1, 0]), None), (dict(V, placar=[3, 0]), None), (dict(V, cantos=None), None), (dict(V, corre=False), None), (V, com), (dict(V, per="SECOND_HALF", min=85), None)):
            self.assertIsNone(cl.sem_preco(CFG, v, K, None), v)
        cl.lances_api(7, [])
        self.assertIsNone(cl.sem_preco(CFG, dict(V, liga="Serie A"), None, None))   # acréscimo curto previsto

    def test_resultado_do_sem_preco(self):
        cl.lances_api(7, LANCES)
        cl.alertas_sem_preco(CFG, [(V, None)], lambda i: None)
        self.assertEqual(sem_preco.liquidar(AGORA + timedelta(hours=1), lambda p: ("1 x 1", "ganhou")), 0)
        self.assertEqual(sem_preco.liquidar(AGORA + timedelta(hours=3), lambda p: ("1 x 1", "ganhou")), 1)
        self.assertIn("1 de 1", sem_preco.resumo())

    def test_modelo_antigo_nao_muda(self):
        fontes.LIGADO[0] = False
        cl.NARRACAO[7] = {"lances": [], "placa": {}, "lida": False}
        self.assertIsNone(cl.acrescimo(V, "1T"))
        with mock.patch.object(cl, "alertas_sem_preco", side_effect=AssertionError):
            cl.rodar(CFG, [], lambda i: None)
        self.assertEqual(coletor.casa_ao_vivo(), "Unibet (Kambi)")


if __name__ == "__main__":
    unittest.main()
