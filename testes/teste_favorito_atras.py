"""Over de gols com o favorito perdendo por 1 ou 2: não espera a pressão; nos outros jogos ela continua obrigatória."""
import json
import unittest
from unittest import mock

import apoio
import aovivo
import coletor

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
CASA, FORA, ST = "Arsenal", "Chelsea", "2027-01-05T14:00:00Z"
S = lambda c, f, verm=0: {"chutes_c": c, "chutes_f": f, "gol_c": 0, "gol_f": 0, "cantos_c": 1, "cantos_f": 1, "verm_c": verm, "verm_f": 0}
MORNO = {"minutos": 10, "verm_c": 0, "verm_f": 0, "chutes_c": 1, "chutes_f": 0, "gol_c": 0, "gol_f": 0, "cantos_c": 0, "cantos_f": 0}


class FavoritoAtras(unittest.TestCase):
    def rodar(self, odd=1.6, placar=(0, 1), mom=MORNO, cfg=CFG, pin=(1.75, 2.12), kambi=1.92, minuto=58, idade=10, mais={}, av=None, cantos=None):
        gc, gf = placar
        l = gc + gf + 0.5
        fav = {"x": {"casa": CASA, "fora": FORA, "odd_casa": odd, "odd_fora": 6.0, "over25": 0.55}}
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": ST}, "liveData": {"matchClock": {"minute": minuto, "periodId": "SECOND_HALF", "running": True}, "score": {"home": str(gc), "away": str(gf)}}}
        P = {"placar": placar, "idade": idade, "gols": {l: {"over": pin[0], "under": pin[1]}} if pin else {}, "escanteios": {}, "gols_1t": {}, "h2h": {}, "cantos": (3, 0)}
        K = {"gols": {l: {"Over": kambi, "Under": 1.88}, **mais}, "escanteios": {}, "gols_1t": {}, "escanteios_1t": {}}
        if cantos:  # linha -> (Over e Under da Pinnacle, Over e Under da Unibet)
            P["escanteios"] = {x: {"over": v[0], "under": v[1]} for x, v in cantos.items()}
            K["escanteios"] = {x: {"Over": v[2], "Under": v[3]} for x, v in cantos.items()}
        self.q, nada = [], lambda *a, **k: None
        if len(aovivo._GOLS_VISTOS.get(7, [])) != 2:
            aovivo._GOLS_VISTOS.clear()
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(aovivo, "_liga_de", lambda e: "Premier League"), mock.patch.dict(aovivo.HIST, {7: [(48, S(3, 3)), (58, S(4, 3))]}, clear=True), \
                mock.patch.object(aovivo.agenda, "pular_futebol", lambda c: False), mock.patch.object(aovivo.agenda, "anotar", nada), mock.patch.object(aovivo, "economia"), mock.patch.object(aovivo, "fotos_cantos"), \
                mock.patch.object(aovivo, "registrar_momento", nada), mock.patch.object(aovivo, "momento", lambda *a, **k: mom), mock.patch.object(aovivo, "pinnacle_ao_vivo", lambda: {(CASA, FORA): P} if idade is not None else {}), mock.patch.object(aovivo, "kambi_totais_ao_vivo", lambda i: K), \
                mock.patch.object(aovivo.acompanhar, "futebol", nada), mock.patch.object(aovivo.sincronia, "recente", lambda *a: False), mock.patch.object(aovivo.sincronia, "diferenca", lambda *a: idade), \
                mock.patch.object(aovivo.contexto, "necessidade", nada), mock.patch.object(aovivo, "perfil_times", nada), mock.patch.object(aovivo.futebol_perfil, "reacao", lambda *a: (False, "")), mock.patch.object(aovivo, "_escanteio_time", lambda *a: []), mock.patch.object(aovivo.futebol_perfil, "mando", nada), mock.patch.object(aovivo.futebol_perfil, "media_liga", nada), \
                mock.patch.object(aovivo, "quase", lambda av, ch, x, f: self.q.append((x["selecao"], f))):
            return [(x, m) for x, m in aovivo.checar(cfg, fav, [] if av is None else av) if x["mercado"] == "totals"]

    def test_favorito_perdendo_nao_espera(self):
        for odd in (1.45, 1.95):
            for placar, sel in (((0, 1), "Over 1.5"), ((0, 2), "Over 2.5")):
                a = self.rodar(odd, placar)
                self.assertEqual([(x["selecao"], x.get("favorito_sem_pressao"), x.get("criterio")) for x, _ in a], [(sel, True, 2)])
        texto = " ".join(t for t, _ in a[0][1])
        self.assertIn("Arsenal era o favorito e está perdendo", texto)
        self.assertIn("stats nos últimos 10 min", texto)

    def test_total_de_escanteios_encerrado(self):
        """Pedido do usuário, 28/12/2026: nem alerta nem anota; os gols não mudam."""
        c = {5.5: (1.75, 2.12, 1.98, 1.8)}
        gols = self.rodar(cantos=c, cfg=dict(CFG, escanteios_total_ao_vivo=True))
        self.assertIn("Over 5.5", [s for s, _ in self.q])
        self.assertEqual([x["selecao"] for x, _ in self.rodar(cantos=c)], [x["selecao"] for x, _ in gols])
        self.assertTrue(gols)
        self.assertNotIn("Over 5.5", [s for s, _ in self.q])

    def test_os_outros_seguem_com_pressao(self):
        sem = dict(CFG, sem_pinnacle=False)
        for k in ({"odd": 2.4}, {"placar": (1, 0)}, {"mom": dict(MORNO, verm_c=1)}, {"mom": None}, {"cfg": dict(sem, favorito_atras_sem_pressao=False)}):
            self.assertEqual(self.rodar(**k), [], k)
        self.rodar(odd=2.4)
        self.assertEqual(self.q, [("Over 1.5", "momento do jogo")])

    def test_sem_a_pinnacle(self):
        ver = lambda **k: [(x["selecao"], x["sem_pinnacle"], x["stake"], x["idade_justa"]) for x, _ in self.rodar(kambi=1.62, **k)]
        certo = [("Over 1.5", True, 50.0, None)]
        for k in ({"pin": (1.75, 2.12)}, {"pin": None}, {"idade": None}, {"idade": 600}):   # não bate, sem a linha, sem o jogo, preço velho
            self.assertEqual(ver(**k), certo, k)
        x, m = self.rodar(kambi=1.62)[0]
        self.assertAlmostEqual(x["ev_pinnacle"], 0.546 * 1.62 - 1, delta=0.02)
        self.assertIn("ela não confirmou o valor", " ".join(t for t, _ in m))
        self.assertIsNone(self.rodar()[0][0].get("sem_pinnacle"))                          # a Pinnacle confirma: sai o de sempre, um só
        self.assertEqual(len(self.rodar()), 1)
        for k in ({"cfg": dict(CFG, sem_pinnacle=False)}, {"minuto": 43}, {"odd": 2.4}, {"placar": (1, 0)}, {"mom": None}):
            self.assertEqual(ver(**k), [], k)
        self.assertEqual(self.rodar(kambi=1.50, minuto=60), [])                                         # a odd não paga a nossa conta

    def test_trocacao_sem_a_pinnacle(self):
        a = self.rodar(1.6, (0, 0), dict(MORNO, chutes_c=2, chutes_f=1), pin=None, kambi=1.95, minuto=70)
        self.assertEqual([(x["selecao"], x["tipo"], x["criterio"], x["sem_pinnacle"]) for x, _ in a], [("Over 0.5", "Trocação", 1, True)])

    def test_over_a_frente_so_em_jogo_louco(self):
        forte, duas = dict(MORNO, chutes_c=4, chutes_f=2), lambda g: {g + 1.5: {"Over": round(1.10 / aovivo.chance_mais(2, 58, 0.55), 2), "Under": 1.4}}
        ver = lambda placar, mom=forte, **k: [(x["selecao"], x["tipo"], x["sem_pinnacle"]) for x, _ in self.rodar(**{"odd": 2.4, "pin": None, "mom": mom, "placar": placar, "kambi": 1.62, **k})]
        frente = lambda s: [(s, "Over à frente", True)]
        self.assertEqual(ver((2, 1)), frente("Over 3.5"))
        self.assertEqual(ver((2, 1), mais=duas(3)), frente("Over 4.5"))                          # 3+ gols: mais dois primeiro
        for p in ((1, 0), (1, 1)):
            self.assertEqual(ver(p), [], p)                                                      # intensidade com 1 ou 2 gols não separa: guarda a vez
        for k in ({"mom": MORNO}, {"mom": dict(forte, chutes_c=3)}, {"mom": dict(forte, verm_f=1)}, {"minuto": 45}, {"minuto": 66}, {"kambi": 1.50, "minuto": 60}):
            self.assertEqual(ver((2, 1), **k), [], k)
        self.assertEqual(ver((4, 1)), [])                                                        # 3 de diferença: decidido
        with mock.patch.dict(aovivo._GOLS_VISTOS, {7: [(20, 0), (50, 1)]}, clear=True):
            self.assertEqual(ver((1, 1), MORNO), frente("Over 2.5"))                             # 2 gols em 15 min
        with mock.patch.dict(aovivo._GOLS_VISTOS, {7: [(20, 0), (50, 1)]}, clear=True):
            self.assertEqual(ver((1, 1), MORNO, kambi=1.2, mais=duas(2)), frente("Over 3.5"))    # mais um não paga: mais dois

    def test_nao_tira_a_vez_do_over_limite(self):
        forte, av = dict(MORNO, chutes_c=4, chutes_f=2), []
        ver = lambda m, k, **x: [(a["selecao"], a["minuto"]) for a, _ in self.rodar(odd=2.4, pin=None, mom=forte, placar=(2, 1), minuto=m, kambi=k, av=av, **x)]
        self.assertEqual([ver(58, 1.62), ver(60, 1.68), ver(72, 2.08), ver(72, 2.08), ver(73, 2.10)], [[("Over 3.5", 58)], [], [], [("Over 3.5", 72)], []])

    def test_zero_a_zero_guarda_a_vez(self):
        forte = dict(MORNO, chutes_c=4, chutes_f=2, gol_c=3)
        sair = lambda **k: [x["selecao"] for x, _ in self.rodar(odd=2.4, pin=None, mom=forte, placar=(0, 0), **k)]
        odd = round(1.10 / aovivo.chance_over15(58, 0, 0.55, None), 2)                             # a odd paga a nossa conta: só o 0 x 0 segura
        with mock.patch.dict(CFG, aovivo_trocacao=False):
            self.assertEqual(sair(minuto=58, mais={1.5: {"Over": odd, "Under": 1.35}}), [])
        self.assertEqual(sair(minuto=75, kambi=2.25), ["Over 0.5"])

    def test_over_limite_sem_a_pinnacle(self):
        forte = dict(MORNO, chutes_c=4, chutes_f=2)
        ver = lambda **k: [(x["selecao"], x["tipo"], x["sem_pinnacle"], x["stake"]) for x, _ in self.rodar(**{"odd": 2.4, "pin": None, "mom": forte, "minuto": 75, "kambi": 2.25, "placar": (1, 1), **k})]
        self.assertEqual(ver(), [("Over 2.5", "Gols", True, 50.0)])
        self.assertEqual([x[0] for p in ((1, 0), (2, 0), (0, 0)) for x in ver(placar=p)], ["Over 1.5", "Over 2.5", "Over 0.5"])
        for k in ({"mom": dict(forte, chutes_c=3)}, {"mom": dict(forte, verm_c=1)}, {"minuto": 69}, {"minuto": 81}, {"kambi": 2.1}, {"placar": (3, 0)}, {"cfg": dict(CFG, sem_pinnacle=False)}):
            self.assertEqual(ver(**k), [], k)                                                    # pouca intensidade, expulsão, fora da janela, odd que não paga, decidido

    def test_com_pressao_fica_como_antes(self):
        a = self.rodar(mom=dict(MORNO, chutes_c=4, gol_c=2))
        self.assertEqual([(x["selecao"], x.get("favorito_sem_pressao")) for x, _ in a], [("Over 1.5", None)])


if __name__ == "__main__":
    unittest.main()
