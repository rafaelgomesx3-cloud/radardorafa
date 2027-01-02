"""Aviso de janela de over limite (15-33' e 70-80') e a pressão comum no over do 1º tempo, no modelo de 30/12/2026."""
import apoio
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import aovivo
import bot
import coletor
import sem_preco

REAL = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
CFG = {**REAL, "janela_limite": True}   # o aviso está desligado desde 29/12/2026; o código fica testado
COMUM = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 3, "chutes_f": 1, "gol_c": 1, "gol_f": 1, "cantos_c": 0, "cantos_f": 0}
FORTE, FRIO = dict(COMUM, chutes_c=5), dict(COMUM, chutes_c=1, chutes_f=0, gol_c=0, gol_f=0)


class Janela(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.msgs, self.novas, self.apostas, self.nec = [], True, [], None
        self.K = {"gols": {x + .5: {"Over": 2.2, "Under": 1.65} for x in range(4)}, "gols_1t": {x + .5: {"Over": 2.0, "Under": 1.75} for x in range(4)}}
        for m in (mock.patch.object(sem_preco, "ARQ", Path(t.name) / "sp.json"), mock.patch.object(bot, "enviar", lambda c, l, push=None: self.msgs.append((push, "\n".join(x for x, _ in l)))),
                  mock.patch.object(coletor, "_novas", lambda basquete=False: self.novas), mock.patch.object(bot, "ler_planilha", lambda: self.apostas), mock.patch.object(aovivo, "_ler", lambda a, p: p),
                  mock.patch.object(aovivo.contexto, "necessidade", lambda *a: self.nec), mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: self.K)):
            m.start()
            self.addCleanup(m.stop)

    def rodar(self, minuto=75, placar=(1, 1), mom=FORTE, liga="Premier League", av=None, odds=(2.4, 3.0), f=None, cfg=CFG, id_=7):
        ev = {"event": {"id": id_, "homeName": "Arsenal", "awayName": "Chelsea", "start": "2027-01-05T14:00:00Z"},
              "liveData": {"matchClock": {"minute": minuto, "periodId": "FIRST_HALF" if minuto <= 45 else "SECOND_HALF", "running": True}, "score": {"home": str(placar[0]), "away": str(placar[1])}}}
        fav = {"x": {"casa": "Arsenal", "fora": "Chelsea", "odd_casa": odds[0], "odd_fora": odds[1], "over25": .55}}
        with mock.patch.object(aovivo, "_liga_de", lambda e: liga), mock.patch.object(aovivo, "momento", lambda *a, **k: mom):
            return (f or aovivo._janela_limite)(cfg, {"events": [ev]}, fav, [] if av is None else av)

    def test_tabela_de_entrada(self):
        for p, o in ((aovivo.chance_1t(20, .55), 2.06), (aovivo.chance_mais(1, 75, .55), 2.32), (aovivo.favorito_atras_preco({}, aovivo.chance_mais(1, 70, .55), "casa", "casa", False), 1.89)):
            self.assertAlmostEqual(aovivo.odd_de_entrada(p), o, delta=.011)

    def test_aviso(self):
        self.assertEqual(self.rodar(), 1)
        push, m = self.msgs[0]
        self.assertEqual(push, 3)
        self.assertNotIn("janela", m.lower())
        for x in ("Over limite do 2º tempo", "Over 2.5 gols: entre só com odd 2.32 ou maior", "Aos 80', só com 2.82+", "Odd lida agora: 2.20", "0.5 un = R$ 50", "não é aposta recomendada"):
            self.assertIn(x, m)
        p = sem_preco.ler()[0]
        self.assertEqual((p["mercado"], p["selecao"], p["odd_minima"], p["resultado"]), ("totals", "Over 2.5", 2.32, "pendente"))
        self.assertFalse({"odd", "stake", "ev"} & set(p))
        self.assertEqual(self.rodar(minuto=20, placar=(0, 0)), 1)
        self.assertIn("SÓ NO 1º TEMPO", self.msgs[1][1])

    def test_so_o_alerta_de_verdade(self):
        """Over limite do 2º tempo, a entrada principal do usuário: nada antes da odd de valor; quando ela chega, um alerta só."""
        av = []
        alerta = lambda: self.rodar(av=av, cfg=REAL, f=lambda c, d, f, a: aovivo._sem_pinnacle(c, d, f, {}, a))
        with mock.patch.object(aovivo, "quase"):
            self.assertEqual((alerta(), self.rodar(av=av, cfg=REAL), self.rodar(minuto=20, placar=(0, 0), cfg=REAL)), ([], 0, 0))   # 2.20, abaixo da mínima
            self.K["gols"][2.5] = {"Over": 2.5, "Under": 1.55}
            (a, _), = alerta()
            self.assertEqual((a["selecao"], a["odd"]), ("Over 2.5", 2.5))
            self.assertEqual((alerta(), self.rodar(av=av, cfg=REAL), self.msgs), ([], 0, []))

    def test_over_limite_pelo_metodo(self):
        """2º tempo: um alerta só, sem exigir a odd justa, com a folga de 12% e os critérios de 28/12/2026."""
        def r(av=None, cfg=REAL, **k):
            s = []
            self.rodar(av=av, cfg=cfg, f=lambda c, d, f, a: aovivo._janela_limite(c, d, f, a, s), **k)
            return s
        av, plan = [], []
        with mock.patch.object(aovivo, "_ler", lambda a, p: plan):
            (x, m), = r(av)                                                                    # 2.20; a de valor seria 2.32
            t = "\n".join(a for a, _ in m)
            self.assertEqual((x["selecao"], x["odd"], x["stake"], x["limite_metodo"], x["mercado"], x["resultado"]), ("Over 2.5", 2.2, 50.0, True, "totals", "pendente"))
            for y in ("Over limite do 2º tempo", "Over 2.5 gols @ 2.20 · mín 2.0", "R$ 50"):
                self.assertIn(y, t)
            self.assertEqual((self.msgs, sem_preco.ler()), ([], []))                           # nenhum aviso junto
            self.K["gols"][2.5] = {"Over": 2.5, "Under": 1.55}
            self.assertEqual((r(av), self.rodar(av=av, cfg=REAL, f=lambda c, d, f, a: aovivo._sem_pinnacle(c, d, f, {}, a))), ([], []))   # a mesma aposta não repete
            self.K["gols"][2.5] = {"Over": 2.2, "Under": 1.65}
            self.assertEqual(len(r(mom=COMUM)), 1)
            self.K["gols"][1.5] = {"Over": 2.0, "Under": 1.75}                                 # mínima 2.22 com o favorito perdendo
            self.assertEqual(len(r(mom=FRIO, placar=(0, 1), odds=(1.5, 6.0))), 1)              # favorito perdendo
            for k in ({"minuto": 69}, {"minuto": 81}, {"minuto": 25}, {"placar": (3, 0)}, {"mom": None}, {"mom": FRIO}, {"mom": dict(FORTE, verm_c=1)}, {"cfg": dict(REAL, over_limite_metodo=False)}):
                self.assertEqual(r(**k), [], k)
            for o in (2.00, 2.75):                                                             # longe da faixa
                self.K["gols"][2.5]["Over"] = o
                self.assertEqual(r(), [], o)
            self.K["gols"][2.5] = {}
            self.assertEqual(r(), [])                                                          # sem odd da casa, nada
            self.K["gols"][2.5] = {"Over": 2.2, "Under": 1.65}
            plan[:] = [dict(x) for _ in range(REAL["janela_max_abertas"])]
            av = []
            with mock.patch.object(aovivo, "quase") as q:
                self.assertEqual((r(av), av, q.call_count), ([], [], 1))                       # no limite de abertos: não dispara, só anota
            plan.pop()
            self.assertEqual(len(r(av)), 1)                                                    # abriu vaga: sai

    def test_favorito_perdendo_minima_fixa(self):
        """02/01/2027: 1,70 fixa no over limite do 2º tempo com o favorito perdendo; nos outros jogos a mínima segue subindo."""
        def r(odd, **k):
            self.K["gols"][1.5], s = {"Over": odd, "Under": 2.1}, []
            self.rodar(cfg=REAL, f=lambda c, d, f, a: aovivo._janela_limite(c, d, f, a, s), **{"mom": FRIO, "placar": (0, 1), "odds": (1.5, 6.0), **k})
            return s
        for minuto in (70, 75, 80):
            self.assertEqual([len(r(o, minuto=minuto)) for o in (1.69, 1.70)], [0, 1], minuto)
        self.assertIn("mín 1.7", "\n".join(a for a, _ in r(1.75, minuto=78)[0][1]))
        self.assertEqual(r(1.70, mom=FORTE, placar=(1, 0), minuto=78), [])                     # favorito ganhando: a que sobe, com os gols da liga
        self.assertEqual(r(1.70, mom=FORTE, odds=(2.4, 3.0), minuto=78), [])                   # sem favorito: a que sobe

    def test_liverpool_e_arsenal(self):
        """Odds e minutos gravados em 02/01/2027: os dois tinham de alertar; o mesmo jogo sem favorito segue com a mínima de antes."""
        def r(linha, odd, under, o25, **k):
            self.K["gols"][linha], s = {"Over": odd, "Under": under}, []
            def f(c, d, fav, a):
                fav["x"]["over25"] = o25
                aovivo._janela_limite(c, d, fav, a, s)
            self.rodar(cfg=REAL, mom=FORTE, f=f, **k)
            return len(s)
        arsenal = dict(linha=1.5, odd=1.55, under=2.375, o25=.6636, minuto=70, placar=(1, 0))
        liverpool = dict(linha=2.5, odd=1.615, under=2.3, o25=.7343, minuto=78, placar=(1, 1))
        for j, fav in ((arsenal, (1.193, 12.3)), (liverpool, (1.26, 10.59))):
            self.assertEqual(r(**j, odds=fav), 1)
            self.assertEqual(r(**j, odds=(2.4, 3.0)), 0)
            self.assertEqual(r(**j, odds=fav, liga="Liga Saudita") if j is arsenal else 0, 0)   # liga sem ajuste: a de antes

    def test_o_metodo_vem_primeiro(self):
        """Usuário, 02/01/2027: "jamais esquecer o método". Times e campeonato só mudam a odd mínima: fora do método nada sai, nem com a odd boa."""
        def r(**k):
            self.K["gols"] = {x + .5: {"Over": 1.9, "Under": 1.95} for x in range(5)}
            s = []
            def f(c, d, fav, a):
                fav["x"]["over25"] = .7343
                aovivo._janela_limite(c, d, fav, a, s)
            self.rodar(cfg=REAL, f=f, **{"mom": FORTE, "minuto": 76, "odds": (1.26, 10.59), **k})
            return len(s)
        for placar in ((1, 1), (1, 0)):                                                        # favorito empatando e ganhando
            self.assertEqual(r(placar=placar), 1, placar)
            for k in ({"mom": FRIO}, {"mom": None}, {"mom": dict(FORTE, verm_c=1)}, {"mom": dict(FORTE, verm_f=1)}, {"minuto": 69}, {"minuto": 81}):
                self.assertEqual(r(placar=placar, **k), 0, (placar, k))
        self.assertEqual(r(placar=(3, 0)), 0)                                                  # 3 gols de diferença

    def test_um_por_tempo(self):
        av = []
        self.assertEqual([self.rodar(av=av), self.rodar(av=av), self.rodar(av=av, placar=(2, 1), minuto=78)], [1, 0, 0])

    def test_quando_avisa(self):
        self.assertEqual(self.rodar(mom=COMUM, liga="Bundesliga"), 1)
        self.assertIn("1º da lista", self.msgs[-1][1])
        sem_preco.ARQ.unlink()
        self.assertEqual(self.rodar(mom=FRIO, placar=(0, 1), odds=(1.5, 6.0)), 1)              # favorito perdendo não espera a pressão
        self.assertIn("era o favorito e está perdendo", self.msgs[-1][1])
        sem_preco.ARQ.unlink()
        self.nec = {"txt": "Chelsea: 18º", "precisa": True}
        self.assertEqual(self.rodar(mom=COMUM, placar=(1, 0)), 1)
        self.assertIn("precisa do resultado", self.msgs[-1][1])

    def test_filtro_pela_odd(self):
        av = []
        for odd, sai in ((1.7, 0), (2.00, 0), (2.7, 0), (2.10, 1)):                            # mínima 2.32 aos 75'; longe dela espera, e a vez não se perde
            self.K["gols"][2.5]["Over"] = odd
            self.assertEqual(self.rodar(av=av), sai, odd)
        self.K["gols"] = {}
        sem_preco.ARQ.unlink()
        av, antes = [], len(self.msgs)
        self.assertEqual([self.rodar(av=av), self.rodar(av=av, liga="Bundesliga"), self.rodar(av=av, placar=(0, 1), odds=(1.5, 6.0))], [0, 0, 0])   # sem odd da casa nada sai
        self.assertEqual((len(self.msgs), av), (antes, []))
        self.K["gols"] = {2.5: {"Over": 2.2, "Under": 1.65}}
        self.assertEqual(self.rodar(av=av, liga="Bundesliga"), 1)                              # a odd chegou: a vez não se perdeu
        self.assertIn("Odd lida agora: 2.20", self.msgs[-1][1])

    def test_limite_de_capital(self):
        for i in range(REAL["janela_max_abertas"] + 1):
            self.assertEqual(self.rodar(id_=100 + i), 1)                                       # o aviso segue saindo
        self.assertEqual(["só acompanhe" in m for _, m in self.msgs], [False] * REAL["janela_max_abertas"] + [True])
        self.assertEqual([p["capital_cheio"] for p in sem_preco.ler()], [False] * REAL["janela_max_abertas"] + [True])

    def test_quando_nao_avisa(self):
        for k in ({"minuto": 69}, {"minuto": 81}, {"minuto": 14}, {"minuto": 34}, {"placar": (3, 0)}, {"mom": None}, {"mom": dict(FORTE, verm_c=1)}, {"mom": FRIO, "liga": "Bundesliga"}, {"av": ["7|gols|Over|1-1"]}, {"cfg": dict(CFG, janela_limite=False)}):
            self.assertEqual(self.rodar(**k), 0, k)
        with mock.patch.object(bot, "contra_aberta", lambda a, b: {"selecao": "Under 2.5"}):
            self.assertEqual(self.rodar(), 0)
        self.novas = False
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(self.msgs, [])

    def test_qualidade_1t(self):
        K = {"gols": {}, "gols_1t": {x + .5: {"Over": 1.8, "Under": 1.9} for x in range(4)}}
        plan = []
        with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K), mock.patch.object(aovivo, "_ler", lambda a, p: plan), mock.patch.object(aovivo, "quase") as q:
            r = lambda **k: self.rodar(**{**dict(minuto=25, placar=(1, 0), f=aovivo._limite_1t), **k})
            av = []
            (x, m), = r(av=av)
            t = " ".join(a for a, _ in m)
            self.assertEqual((x["mercado"], x["selecao"], x["stake"], x["qualidade_1t"]), ("gols_1t", "Over 1.5", 25.0, True))
            self.assertIn("R$ 25", t)
            self.assertNotIn("qualidade", t.lower())                                           # sem nome próprio na mensagem (pedido do usuário)
            self.assertNotIn("EV", t)
            self.assertEqual(r(av=av), [])                                                     # um por jogo
            self.assertNotIn("7|gols_1t|Over|1-0", av)                                         # o over limite com valor segue livre
            self.assertEqual(self.rodar(minuto=25, placar=(1, 0), av=av), 0)                   # e a janela não repete o mesmo jogo
            for k in ({"mom": COMUM}, {"minuto": 34}, {"placar": (3, 0)}, {"mom": dict(FORTE, verm_f=1)}, {"cfg": dict(CFG, qualidade_1t=False)}):
                self.assertEqual(r(**k), [], k)
            for odd, under in ((1.45, 2.5), (1.6, 2.2), (2.25, 1.55)):                         # baixa, cara demais para a nossa conta, alta
                K["gols_1t"][1.5].update(Over=odd, Under=under)
                self.assertEqual(r(), [], odd)
            K["gols_1t"][1.5].update(Over=1.8, Under=1.9)
            q.reset_mock()
            self.assertEqual(r(liga="MLS"), [])                                                # liga não medida: só anota
            self.assertEqual(q.call_args[0][3], aovivo.FORA_QUALIDADE)
            import aviso_dono
            cartas = []
            with mock.patch.object(aviso_dono, "enviar", lambda t, x: cartas.append(x)):
                plan[:] = [{"qualidade_1t": True, "resultado": "ganhou" if i < 58 else "perdeu"} for i in range(99)]
                av = []
                r(av=av)
                self.assertEqual(cartas, [])                                                   # ainda não deu 100
                plan.append({"qualidade_1t": True, "resultado": "perdeu"})
                av = []
                self.assertEqual(len(r(av=av)), 1)                                             # 58%: avisa o dono e o alerta SEGUE saindo
                self.assertIn("58%", cartas[0])
                av.remove("7|qualidade_1t")
                self.assertEqual((len(r(av=av)), len(cartas)), (1, 1))                         # um e-mail só
                plan[99]["resultado"] = "ganhou"
                self.assertEqual((len(r()), len(cartas)), (1, 1))                              # 59%: nada a avisar
            self.assertEqual(r(cfg=dict(CFG, qualidade_1t_sombra=True)), [])                   # sombra só quando ele mandar
            self.assertEqual(q.call_args[0][3], aovivo.SOMBRA_QUALIDADE)
            K["gols_1t"][1.5].update(Over=2.45, Under=1.62)
            (x, _), = r()
            self.assertEqual((x.get("qualidade_1t"), x["ev"] >= .03), (None, True))            # com valor de verdade, sai o alerta normal
            self.novas = False
            K["gols_1t"][1.5].update(Over=1.8, Under=1.9)
            self.assertEqual(r(), [])
        self.assertLessEqual(aovivo.LIGAS_QUALIDADE, set(aovivo.SPORT.values()))

    def test_pressao_comum_no_1_tempo_so_no_modelo_novo(self):
        p = aovivo.chance_1t(25, .55)
        K = {"gols": {}, "gols_1t": {.5: {"Over": 2.45, "Under": 1.62}}}
        self.assertGreater(aovivo.odd_propria.mista(p, 2.45, 1.62) * 2.45, 1.03)
        with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K):
            r = lambda **k: self.rodar(minuto=25, placar=(0, 0), f=aovivo._limite_1t, **k)
            self.assertEqual([len(r(mom=COMUM)), len(r(mom=FRIO))], [1, 0])
            self.novas = False
            self.assertEqual(r(mom=COMUM), [])


if __name__ == "__main__":
    unittest.main()
