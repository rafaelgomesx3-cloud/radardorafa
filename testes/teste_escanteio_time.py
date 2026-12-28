"""Escanteios do time que perde e é o mais forte (26/12/2026); o total de escanteios ao vivo só anota."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from unittest import mock

import analista
import aovivo
import escanteio_time as et

REAL = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
CFG = dict(REAL, escanteio_time_odd_minima=1.57, escanteio_time_ev_minimo=0.05, escanteio_time_sombra=False, escanteio_time_so_a_mais=False)  # os exemplos abaixo são de antes da odd mínima de 1.80 e do valor de 8% (test_odd_minima_dos_cantos)
LIGA = next(n for n, k in aovivo.SPORT.items() if k == "soccer_epl")
MOM = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 3, "chutes_f": 2, "cantos_c": 1, "cantos_f": 0}  # ninguém ataca sozinho


class Escanteio(unittest.TestCase):
    def setUp(self):
        self.q, self.f = [], 1.0
        self.nec = {"txt": "Arsenal: 1º", "precisa": True, "sem_objetivo": False}
        self.fav = {"x": {"casa": "Arsenal", "fora": "Chelsea", "odd_casa": 1.6, "odd_fora": 5.5}}
        self.linhas = {6.5: {"Over": 2.0, "Under": 1.72}}
        self.st = {"cantos_c": 4, "cantos_f": 2, "verm_c": 0, "verm_f": 0}
        for a, n, v in ((aovivo, "HIST", {1: [(60, self.st)]}), (aovivo, "quase", lambda av, ch, l, m: self.q.append((l["selecao"], m))), (et, "forca", lambda *a: self.f),
                        (aovivo.contexto, "necessidade", lambda sk, t: self.nec),
                        (aovivo, "kambi_totais_ao_vivo", lambda i: {"escanteios_time": {"Arsenal": self.linhas}})):
            p = mock.patch.object(a, n, v)
            p.start()
            self.addCleanup(p.stop)

    def rodar(self, gc=0, gf=1, minuto=60, av=None):
        e = {"event": {"id": 1, "homeName": "Arsenal", "awayName": "Chelsea", "start": "2026-12-26T14:30:00Z"}}
        return aovivo._escanteio_time(CFG, e, LIGA, "Arsenal", "Chelsea", gc, gf, minuto, MOM, [] if av is None else av, self.fav)

    def test_chance(self):
        self.assertGreater(et.chance(3, 45, 1, True), et.chance(3, 60, 1, True))
        self.assertGreater(et.chance(3, 60, 1, True), et.chance(3, 60, -1, True))
        self.assertGreater(et.chance(2, 60, 0, False), et.chance(3, 60, 0, False))
        self.assertAlmostEqual(et.chance(1, 60, 0, False), 1 - (8 / (8 + 2.141)) ** 8, places=2)
        self.assertEqual(et.chance(0, 60, 0, False), 1.0)

    def test_alerta_uma_vez(self):
        self.linhas = {5.5: {"Over": 1.57, "Under": 2.36}}
        av = []
        a = self.rodar(av=av)
        self.assertEqual([(x[0]["mercado"], x[0]["selecao"], x[0]["tipo"]) for x in a], [("escanteios_time", "Arsenal Over 5.5", et.TIPO)])
        self.assertGreaterEqual(a[0][0]["ev"], CFG["escanteio_time_ev_minimo"])
        self.assertLessEqual(a[0][0]["stake_pct"], 0.01)
        self.assertEqual(self.rodar(av=av), [])

    def test_intervalo_vale_e_sem_stats_nao(self):
        self.linhas = {5.5: {"Over": 1.7, "Under": 2.1}}
        for minuto, linha, sai, motivo in ((39, 6.5, 1, None), (42, 6.5, 1, None), (45, 6.5, 1, None), (60, 5.5, 1, None)):
            self.q.clear()
            aovivo.HIST[1], self.linhas = [(minuto, self.st)], {linha: {"Over": 1.7, "Under": 2.1}}
            with mock.patch.dict(CFG, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9):
                self.assertEqual((len(self.rodar(minuto=minuto)), [m for _, m in self.q]), (sai, [f"escanteios do time: {motivo}"] if motivo else []), minuto)
        aovivo.HIST[1], self.linhas = [(60, self.st)], {5.5: {"Over": 1.7, "Under": 2.1}}
        self.q.clear()
        with mock.patch.dict(MOM, chutes_c=None), mock.patch.dict(CFG, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9):   # monitor recém-reiniciado
            self.assertEqual((self.rodar(), [m for _, m in self.q]), ([], ["escanteios do time: sem as stats dos últimos minutos"]))
        with mock.patch.dict(CFG, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9):
            self.st["chutes_c"] = 8
            muito = self.rodar()[0][0]
            self.st["chutes_c"] = 4                                        # menos de 1 a cada 10 min: 3 pontos a menos
            pouco = self.rodar()[0][0]
        self.assertAlmostEqual(1 / muito["odd_justa"] - 1 / pouco["odd_justa"], 0.03, delta=0.002)

    def test_azarao_nao_passa_por_igual(self):
        """Hull (5.10) x Liverpool (1.68): saldo de gols quase igual, mas a odd diz quem é o mais forte."""
        c = lambda odd: et.chance(3, 45, -0.05, True, odd=odd)
        self.assertGreater(c(None) - 0.05, 0.55)                           # como saiu o alerta
        self.assertLess(c(5.1) - 0.05, 0.45)
        self.assertGreater(c(1.6), c(3.0))
        self.assertEqual(et.chance(2, 60, 1, True, 0, False, True, 1.5), et.chance(2, 60, 1, True, 0, False, True))   # empate: conta de antes

    def test_faixas_de_favorito(self):
        lado = lambda c, f, gc, gf: aovivo.lado_favorito(CFG, {"odd_casa": c, "odd_fora": f}, gc, gf)[0]
        self.assertEqual([lado(1.95, 4, 0, 1), lado(1.95, 4, 0, 0), lado(1.75, 5, 0, 0), lado(2.05, 3.8, 0, 1), lado(5.1, 1.68, 0, 1)], ["casa", None, "casa", None, "fora"])

    def test_intervalo_nao_chama_de_favorito_quem_nao_e(self):
        st = {"chutes_c": 9, "chutes_f": 3, "gol_c": 4, "gol_f": 1, "cantos_c": 5, "cantos_f": 1, "posse_c": 60, "posse_f": 40}
        bo = {"criterion": {"label": "Full Time"}, "outcomes": [{"type": t, "odds": o} for t, o in (("OT_ONE", 3300), ("OT_CROSS", 3300), ("OT_TWO", 2300))]}
        e = {"event": {"id": 1, "homeName": "Arsenal", "awayName": "Chelsea", "start": "2026-12-26T14:30:00Z"}, "betOffers": [bo]}
        P = {"gols": {}, "h2h": {"home": 2.95, "draw": 3.4, "away": 2.5}}
        with mock.patch.object(aovivo, "HIST", {1: [(45, st)]}), mock.patch.object(aovivo, "perfil_times", lambda *a: None), \
                mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: {"gols": {}, "escanteios": {}}):
            for eq, tem, nao in ((True, "perde um jogo equilibrado", "favorito"), (False, "era o favorito", "equilibrado")):
                a = aovivo._intervalo(CFG, e, LIGA, "Arsenal", "Chelsea", 0, 1, P, {"casa": False, "fora": False}, True, "casa", None, None, [], "", None, eq)
                txt = " ".join(t for t, _ in a[0][1])
                self.assertIn(tem, txt)
                self.assertNotIn(nao, txt)

    def test_modo_sombra(self):
        self.assertTrue(REAL["escanteio_time_sombra"])
        self.linhas, av = {5.5: {"Over": 1.57, "Under": 2.36}}, []
        with mock.patch.dict(CFG, escanteio_time_sombra=True):
            self.assertEqual([self.rodar(av=av), self.rodar(av=av)], [[], []])
        self.assertEqual(self.q, [("Arsenal Over 5.5", et.FILTRO_SOMBRA)])     # anota uma vez e não alerta

    def test_sombra_encerrada_nem_anota_nem_consulta(self):
        self.assertTrue(REAL["escanteio_time_so_a_mais"])                      # pedido do usuário, 28/12/2026
        self.linhas, lidas = {5.5: {"Over": 1.57, "Under": 2.36}}, []
        with mock.patch.dict(CFG, escanteio_time_so_a_mais=True), mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: lidas.append(i) or {}):
            self.assertEqual((self.rodar(), self.rodar(0, 0), self.q, lidas), ([], [], [], []))

    def test_quem_ganha_propoe_o_jogo(self):
        self.assertEqual([et.ataque(*x) for x in ((3, 1), (1, 3), (3, 2), (0, 0), (None, 3))], [1, -1, 0, 0, 0])
        self.assertLess(et.chance(3, 60, 1, True, -1), et.chance(3, 60, 1, True))          # só o outro ataca: cai
        self.assertGreater(et.chance(3, 60, 0, True, 1, True), et.chance(3, 60, 0, True, 0, True))
        lin = {l: {"Over": 1.9, "Under": 1.85} for l in (3.5, 4.5)}
        with mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: {"escanteios_time": {"Arsenal": lin}}), mock.patch.dict(CFG, escanteio_time_quem_ganha=True, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9), mock.patch.dict(MOM, chutes_f=1):
            self.st["cantos_c"] = 3
            ganha = self.rodar(1, 0)                                       # Arsenal ganha e ataca sozinho (3 a 1)
            self.assertEqual([(x[0]["selecao"].split(" Over")[0], x[0]["time_ganha"]) for x in ganha], [("Arsenal", True)])
            with mock.patch.dict(MOM, chutes_f=2):
                self.assertEqual(self.rodar(1, 0), [])                     # o outro também ataca: fora
        so_casa = dict(MOM, chutes_f=1)
        self.assertTrue(aovivo.ganha_ataca(so_casa, "fora"))
        self.assertFalse(aovivo.ganha_ataca(so_casa, "casa"))              # quem ataca é quem perde
        self.assertFalse(aovivo.ganha_ataca(dict(so_casa, verm_f=1), "fora"))
        self.assertFalse(aovivo.ganha_ataca(MOM, "fora"))

    def test_odd_boa_alerta(self):
        import odd_alta
        self.linhas = {7.5: {"Over": 2.6, "Under": 1.45}}
        with mock.patch.object(et, "avaliar", lambda *a: (7.5, 2.6, 0.12, 0.43, None)):
            a = self.rodar()
        sai, fora = odd_alta.separar(CFG, a)          # 2.30 ou mais não barra canto que bateu os critérios (pedido do usuário, 26/12/2026)
        self.assertEqual((len(sai), fora), (1, []))

    def test_odd_minima_dos_cantos(self):
        self.assertEqual((REAL["escanteio_time_odd_minima"], REAL["cantos_odd_minima"]), (1.8, 1.57))   # a do canto limite não mudou
        av = lambda odd: et.avaliar(dict(REAL, escanteio_time_ev_minimo=-1, escanteio_time_divergencia_max=1), {6.5: {"Over": odd, "Under": 2.1}}, 4, 60, 1, True)
        p = et.chance(2, 60, 1, True) - 0.05                               # valor mínimo de 8% (pedido do usuário, 26/12/2026)
        valor = lambda ev: et.avaliar(dict(REAL, escanteio_time_odd_minima=1.01, escanteio_time_divergencia_max=1), {5.5: {"Over": (1 + ev) / p, "Under": 2.1}}, 4, 60, 1, True)
        self.assertEqual((valor(0.079), valor(0.081)[4]), (None, None))
        self.assertIsNone(av(1.79))
        self.assertEqual(av(1.80)[1], 1.80)

    def test_chance_minima(self):
        livre = dict(CFG, escanteio_time_ev_minimo=-1, escanteio_time_divergencia_max=1, desajuste_ev_maximo=9)
        av = lambda falta, ganha=False, f=1.0: et.avaliar(livre, {3.5 + falta: {"Over": 1.9, "Under": 1.9}}, 4, 60, f, True, 0, ganha)
        self.assertAlmostEqual(av(2)[3], et.chance(2, 60, 1.0, True) - 0.05)             # quem perde: 5 pontos a menos
        self.assertAlmostEqual(av(2, True)[3], et.chance(2, 60, 1.0, True, 0, True))      # quem ganha: a conta como é
        self.assertEqual([av(2)[4], av(3, f=0.3)[4]], [None, "chance abaixo do mínimo"])         # 55% ou mais alerta; menos, sem 10% de valor, só anota
        self.f, self.linhas = 0.3, {6.5: {"Over": round(1.07 / (et.chance(3, 60, 0.3, True, 0, False, False, 1.6) - 0.05), 2), "Under": 1.55}}   # valor de 7%
        self.assertEqual(self.rodar(), [])
        self.assertEqual([m for _, m in self.q], ["escanteios do time: chance abaixo do mínimo"])

    def test_exigencia_acompanha_a_odd(self):
        """Quem perde: 35% ou mais com valor de 10% ou mais (pedido do usuário, 27/12/2026). Favorito empatando segue nos 55%."""
        ok = lambda p, ev, perde=True: et.chance_ok(REAL, p, ev, perde)
        self.assertEqual([ok(.37, .11), ok(.37, .09), ok(.34, .20), ok(.55, .08), ok(.37, .11, False), ok(.55, .08, False)], [True, False, False, True, False, True])
        livre = dict(REAL, escanteio_time_divergencia_max=1)
        p = lambda falta: et.chance(falta, 60, 0.5, True) - 0.05
        odd = lambda falta, ev: (1 + ev) / p(falta)
        baixa = {6.5: {"Over": odd(3, .15), "Under": 1.5}}
        self.assertLess(p(3), 0.55)
        self.assertIsNone(et.avaliar(livre, baixa, 4, 60, 0.5, True)[4])
        pe = et.chance(3, 60, 0.5, True, 0, False, True)                   # empatando: a mesma chance baixa só anota
        self.assertEqual(et.avaliar(livre, {6.5: {"Over": 1.15 / pe, "Under": 1.5}}, 4, 60, 0.5, True, 0, False, True)[4], "chance abaixo do mínimo")
        duas = {**baixa, 5.5: {"Over": max(1.8, odd(2, .09)), "Under": 1.9}}
        self.assertEqual(et.avaliar(dict(livre, desajuste_ev_maximo=9), duas, 4, 60, 0.5, True)[0], 5.5)   # a de 55% ou mais tem preferência

    def test_chance_baixa_aposta_metade(self):
        self.linhas = {7.5: {"Over": 2.8, "Under": 1.4}}
        for chance, teto in ((0.43, 0.005), (0.60, 0.01)):
            with mock.patch.object(et, "avaliar", lambda *a: (7.5, 2.8, 0.2, chance, None)):
                self.assertLessEqual(self.rodar()[0][0]["stake_pct"], teto)
                self.assertEqual(self.rodar()[0][0]["stake_pct"] > 0.005, chance >= 0.55)

    def test_favorito_sem_vencer(self):
        self.linhas = {5.5: {"Over": 1.57, "Under": 2.36}}
        reg, msg = self.rodar()[0]
        self.assertEqual((reg["favorito"], reg["odd_pre"]), (True, 1.6))
        self.assertTrue(any("é o favorito (odd 1.60 antes do jogo) e está perdendo" in t for t, _ in msg))
        with mock.patch.dict(self.fav["x"], odd_casa=1.35):
            self.assertTrue(any("super favorito" in t for t, _ in self.rodar()[0][1]))
        self.assertEqual(self.rodar(1, 0), [])                            # favorito ganhando: fora
        self.assertEqual(self.q, [])
        p = et.chance(2, 60, 1.0, True, 0, False, True)
        self.linhas = {5.5: {"Over": max(1.57, round(1.09 / p, 2)), "Under": 2.3}}
        linha, msg = self.rodar(1, 1)[0]                                  # empatando: sai, com metade da aposta
        self.assertTrue(any("está empatando" in t for t, _ in msg))
        self.assertEqual(linha["stake"], 50)
        with mock.patch.dict(CFG, escanteio_time_empate=False):
            self.assertEqual(self.rodar(1, 1), [])
        self.assertEqual([m for _, m in self.q], ["escanteios do time: favorito empatando"])
        self.fav = {}
        self.assertEqual(self.rodar(1, 1), [])                            # sem a odd de antes não dá para saber quem é o favorito

    def test_vale_para_todos_e_contexto_pesa_mais(self):
        self.linhas = {5.5: {"Over": 1.57, "Under": 2.36}}
        sem, com = dict(self.nec, precisa=False), self.nec
        for odd, nec, reais in ((1.6, com, 100), (1.6, sem, 100), (3.0, com, 100), (3.0, sem, 50)):
            self.nec = nec
            self.linhas = {5.5: {"Over": 1.57, "Under": 2.36} if odd < 2 else {"Over": 1.75, "Under": 2.05}}   # o menos favorito precisa de odd maior
            with mock.patch.dict(self.fav["x"], odd_casa=odd):
                linha, _ = self.rodar()[0]
            self.assertEqual((linha["stake"], linha["favorito"], linha["disputa"]), (reais, odd == 1.6, nec is com), (odd, nec))
        self.nec, self.fav, self.linhas = None, {}, {5.5: {"Over": 1.57, "Under": 2.36}}
        self.assertEqual(self.rodar()[0][0]["stake"], 50)                 # sem odd e sem tabela: vale, com metade
        self.f, self.linhas = -0.2, {5.5: {"Over": 1.78, "Under": 2.01}}
        self.assertEqual(len(self.rodar()), 1)                            # o mais fraco perdendo também entra

    def test_disputa(self):
        nec = lambda p, s: {"txt": "", "precisa": p, "sem_objetivo": s}
        self.assertEqual([et.disputa(*x) for x in (("soccer_epl", nec(True, False)), ("soccer_epl", nec(False, False)), ("soccer_epl", None), ("soccer_fa_cup", None),
                                                   ("soccer_uefa_champs_league", nec(False, False)), ("soccer_uefa_champs_league", nec(False, True)))], [True, False, False, True, True, False])

    def test_valor_baixo_meia_aposta(self):
        for ev, reais in ((0.05, 50), (0.079, 50), (0.08, 100), (0.12, 100)):
            with mock.patch.object(et, "avaliar", lambda *a, ev=ev: (6.5, 1.9, ev, (1 + ev) / 1.9, None)):
                linha, msg = self.rodar()[0]
            self.assertEqual(linha["stake"], reais)
            self.assertTrue(any(f"R$ {reais}" in t for t, _ in msg))

    def test_um_em_cada_tempo(self):
        self.linhas, av = {6.5: {"Over": 1.83, "Under": 1.91}}, []
        with mock.patch.object(aovivo, "HIST", {1: [(38, self.st)]}), mock.patch.object(et, "avaliar", lambda *a: (6.5, 1.83, 0.1, 0.6, None)):
            self.assertEqual(len(self.rodar(minuto=38, av=av)), 1)
            self.assertEqual(self.rodar(minuto=39, av=av), [])
        with mock.patch.object(et, "avaliar", lambda *a: (6.5, 1.83, 0.1, 0.6, None)):
            self.assertEqual(self.rodar(av=av), [])          # 2º tempo, a mesma linha: não repete
        with mock.patch.object(et, "avaliar", lambda *a: (7.5, 1.83, 0.1, 0.6, None)):
            self.assertEqual(len(self.rodar(av=av)), 1)      # 2º tempo, outra linha: sai
            self.assertEqual(self.rodar(av=av), [])

    def test_quando_nao(self):
        self.linhas = {5.5: {"Over": 1.57, "Under": 2.36}}
        self.assertEqual([self.rodar(*x) for x in ((1, 0), (0, 3), (0, 1, 85), (0, 1, 15), (0, 1, 70))], [[]] * 5)   # 70': foto velha
        self.st["verm_c"] = 1  # o favorito com um a menos; o adversário desfalcado só anota (teste_so_no_metodo.py)
        self.assertEqual(self.rodar(), [])
        self.st["verm_c"] = 0
        self.f = None                                  # sem dados da temporada
        self.assertEqual(self.rodar(), [])
        self.assertEqual(self.q, [])

    def test_so_anota(self):
        self.f, self.linhas = 1.0, {5.5: {"Over": 3.2, "Under": 1.3}}
        self.assertEqual(self.rodar(), [])
        self.assertEqual([m.split(": ")[1] for _, m in self.q], ["chance muito longe da casa"])

    def test_le_a_unibet(self):
        of = lambda rot, l, a, b, s=False: {"criterion": {"label": rot}, "suspended": s, "outcomes": [{"type": t, "line": l, "odds": o, "status": "OPEN"} for t, o in (("OT_OVER", a), ("OT_UNDER", b))]}
        with mock.patch.object(aovivo.coletor, "_json", lambda u: {"betOffers": [of("Total Corners by Burnley", 3500, 1980, 1710), of("Total Corners by Bolton", 6500, 1220, 3700, True),
                                                                                   of("Total Corners", 10500, 1400, 2650), of("Corners 3-Way Handicap", 1000, 2000, 2000)]}):
            k = aovivo._kambi_totais_ao_vivo(9)
        self.assertEqual(k["escanteios_time"], {"Burnley": {3.5: {"Over": 1.98, "Under": 1.71}}, "Bolton": {}})
        self.assertEqual(k["escanteios"], {10.5: {"Over": 1.4, "Under": 2.65}})

    def test_forca(self):
        jogos = [["d", "Arsenal", "X", 2, 0], ["d", "Y", "Arsenal", 0, 2]] * 5 + [["d", "Chelsea", "Z", 0, 1]] * 5
        with mock.patch.object(aovivo.futebol_perfil, "_jogos", lambda lg: jogos), mock.patch.object(et, "forca", FORCA):
            self.assertAlmostEqual(et.forca("x", "Arsenal", "Chelsea", "casa"), 20 / 15 + 5 / 10)
            self.assertAlmostEqual(et.forca("x", "Arsenal", "Chelsea", "fora"), -20 / 15 - 5 / 10)
            self.assertIsNone(et.forca("x", "Arsenal", "Fulham", "casa"))

    def test_regra_antiga_sai_da_planilha(self):
        import tempfile
        from pathlib import Path
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d = Path(t.name)
        ap = lambda i, just, tipo=et.TIPO, det="2026-12-26T15:30:00+00:00": {"detectada": det, "inicio": "2026-12-26T15:00:00Z", "esporte": "Futebol", "liga": LIGA, "sport_key": "soccer_epl", "evento_id": f"k{i}",
            "jogo": f"A{i} x B{i}", "casa_time": f"A{i}", "fora_time": f"B{i}", "tipo": tipo, "mercado": "escanteios_time", "selecao": "A Over 5.5", "casa": "Unibet (Kambi)", "odd": 2.2, "odd_justa": just,
            "ev": 0.06, "stake": 50, "stake_pct": 0.005, "minuto": 33, "placar_alerta": "0 x 1", "momento": "", "placar": "", "resultado": "perdeu", "lucro": -50, "lucro_unidade": -1}
        plan = [ap(1, 2.1), ap(2, 1.7), ap(3, 2.1, "Gols"), ap(4, 2.1, det="2026-12-27T15:30:00+00:00")]
        with mock.patch.multiple(aovivo, PLAN_AV=d / "a.json", PLAN_AV_CSV=d / "a.csv", PLAN_QUASE=d / "q.json"), mock.patch.object(aovivo.bot, "ler_planilha", lambda: []):
            aovivo.PLAN_AV.write_text(json.dumps(plan), encoding="utf-8")
            self.assertEqual([aovivo.tirar_cantos_regra_antiga(), aovivo.tirar_cantos_regra_antiga()], [1, 0])
            le = lambda f: [p["evento_id"] for p in json.loads(f.read_text(encoding="utf-8"))]
            self.assertEqual((le(aovivo.PLAN_AV), le(aovivo.PLAN_QUASE)), (["k2", "k3", "k4"], ["k1"]))
            hull = dict(ap(5, 1.725, det="2026-12-26T18:21:21+00:00"), evento_id="k1028072757", selecao="Hull City Over 3.5")
            aovivo.PLAN_AV.write_text(json.dumps([*plan[1:], hull]), encoding="utf-8")
            self.assertEqual([aovivo.tirar_cantos_regra_antiga(), aovivo.tirar_cantos_regra_antiga()], [1, 0])
            self.assertEqual((le(aovivo.PLAN_AV), le(aovivo.PLAN_QUASE)), (["k2", "k3", "k4"], ["k1", "k1028072757"]))

    def test_resultado(self):
        self.assertIn("escanteios", analista.ESTAT)
        self.assertTrue(CFG["escanteios_total_sombra"])


FORCA = et.forca
if __name__ == "__main__":
    unittest.main()
