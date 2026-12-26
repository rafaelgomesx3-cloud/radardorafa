"""Economia de consultas em modo sombra: a regra segura nunca dispensa leitura que poderia virar alerta, e a sombra nunca atrapalha o monitor."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import aovivo
import canto_limite
import coletor
import confirmar
import economia
import sincronia

CFG = {"aovivo_confirma_dia": 7, "aovivo_confirma_jogo": 4}
URL = sincronia.VIVO["Basquete"]
REL = [0.0]


def evento(i, dec):
    return {"event": {"id": i}, "liveData": {"matchClock": {"minute": int(dec), "second": dec % 1 * 60}}}


class Economia(unittest.TestCase):
    def setUp(self):
        for d in (economia._VISTO, economia._VOLTA, economia._DIAS, economia._ODDS, economia._JOGOS_FUT, sincronia._PIN, coletor.CHEIOS):
            d.clear()
        REL[0] = 0.0
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        tempo = SimpleNamespace(monotonic=lambda: 1e6 + REL[0])
        self.uso = Path(self.pasta.name) / "uso.json"
        for alvo, nome, v in ((economia, "time", tempo), (economia, "ARQ", Path(self.pasta.name) / "e.json"), (confirmar, "ARQ", self.uso),
                              (confirmar, "_PAUSA", {"ate": 0.0}), (confirmar, "_COTA", {"ate": 0, "pago": None, "gratis": 20})):
            m = mock.patch.object(alvo, nome, v)
            m.start()
            self.addCleanup(m.stop)

    def pin(self, idade):
        sincronia._PIN[URL] = {"d": [], "gerado": 1e6 + REL[0] - idade, "vence": 1e6 + REL[0] - idade + 907}

    def gasto(self, usadas, jogos=None):
        dia = (economia.datetime.now(economia.timezone.utc) - economia.timedelta(hours=9)).date().isoformat()
        self.uso.write_text(json.dumps({"dia": dia, "usadas": usadas, "jogos": jogos or {}}), encoding="utf-8")

    def ler(self, *jogos, seg=0):
        REL[0] += seg
        economia.antes(CFG, "nba")
        v = dict(economia._VOLTA["nba"])
        economia.depois("nba", [evento(i, d) for i, d in jogos])
        return v["segura"], v["minuto"]

    def test_preco_novo_e_renovacao_sempre_leem(self):
        self.gasto(20)
        self.pin(5)
        self.ler((1, 20))
        self.assertEqual(self.ler((1, 20), seg=15), (None, None))
        self.assertIsNotNone(self.ler((1, 21), seg=60)[0])
        REL[0] += 830
        self.assertEqual(self.ler((1, 30)), (None, None))  # a cópia venceu

    def test_preco_velho_com_confirmacao_possivel(self):
        self.gasto(3)
        self.pin(300)
        self.ler((1, 20))
        segura, minuto = self.ler((1, 20), seg=30)
        self.assertIsNone(segura)  # a regra segura não arrisca a confirmação
        self.assertIsNotNone(minuto)
        self.assertEqual(self.ler((1, 21), seg=30), (None, None))

    def test_confirmacao_esgotada_no_dia_ou_no_jogo(self):
        for g in ((20, {}), (5, {"k1": 4})):
            economia._VISTO.clear()
            self.gasto(*g)
            self.pin(200)
            self.ler((1, 20))
            self.assertEqual(self.ler((1, 20), seg=30)[0], "preço velho, sem confirmação possível")
        self.gasto(5, {"k1": 4})  # o outro jogo ainda pode
        economia._VISTO.clear()
        self.ler((1, 20), (2, 20))
        self.assertIsNone(self.ler((1, 20), (2, 20), seg=30)[0])

    def test_vagas_cheias_e_comeco_do_jogo(self):
        self.gasto(0)
        self.pin(5)
        coletor.CHEIOS.add("1")
        self.ler((1, 20))
        self.assertEqual(self.ler((1, 20), seg=15)[0], "vagas cheias")
        self.assertIsNone(self.ler((1, 24), seg=290)[0])  # nunca passa de 5 min
        economia._VISTO.clear()
        self.ler((2, 1))
        self.assertEqual(self.ler((2, 1.5), seg=30)[0], "antes dos 6 min")
        economia._VISTO.clear()
        self.ler((2, 4))
        self.assertIsNone(self.ler((2, 5.7), seg=101)[0])  # poderia já estar nos 6 min

    def test_na_duvida_le(self):
        self.pin(300)
        self.assertEqual(self.ler((1, 20)), (None, None))  # primeira leitura
        self.assertIsNone(self.ler((1, 20), seg=60)[0])  # arquivo de uso ausente
        sincronia._PIN.clear()
        self.assertEqual(self.ler((1, 20), seg=5), (None, None))  # idade desconhecida
        self.pin(300)
        confirmar._COTA["pago"] = {"vivo": 600}
        self.assertEqual(self.ler((1, 20), seg=5), (None, None))  # chave paga

    def test_alerta_em_volta_dispensada_conta_contra(self):
        self.gasto(20)
        self.pin(300)
        self.ler((1, 20))
        self.ler((1, 20), seg=30)
        economia.conferir([{"esporte": "Basquete", "sport_key": "basketball_nba", "selecao": "X"}, {"esporte": "Futebol", "sport_key": "soccer"}])
        economia.gravar()
        economia.gravar()  # sem nada novo: não soma de novo
        d = next(iter(json.loads(economia.ARQ.read_text(encoding="utf-8")).values()))["basquete: lista ao vivo"]
        self.assertEqual((d["lidas"], len(d["perdidos"]), sum(d["segura"].values())), (2, 2, 1))
        self.assertIn("RISCO", economia.resumo())

    # ---- futebol
    def pin_fut(self, idade):
        sincronia._PIN[sincronia.VIVO["Futebol"]] = {"d": [], "gerado": 1e6 + REL[0] - idade, "vence": 1e6 + REL[0] - idade + 907}

    def fut(self, jogos, seg=0, odds=(), fotos=()):
        REL[0] += seg
        economia.antes_fut(CFG)
        economia.depois_fut(jogos)
        for i in odds:
            economia.odds_fut(CFG, i)
        for i in fotos:
            economia.odds_fut(CFG, i, True)
        return dict(economia._VOLTA["futebol"]), {k: dict(v) for k, v in economia._ODDS.items()}

    def test_futebol_preco_novo_e_canto_limite_sempre_leem(self):
        nada = ({"segura": None, "minuto": None}, {"1": {"segura": None, "minuto": None}})
        self.gasto(20)
        self.pin_fut(10)
        self.fut({1: None}, odds=[1])
        self.assertEqual(self.fut({1: None}, 15, [1]), nada)
        self.pin_fut(400)
        self.fut({1: "FT"}, 60, [1], [1])
        self.assertEqual(self.fut({1: "FT"}, 15, [1], [1]), nada)
        g = economia._DIAS[economia._dia()]["futebol: foto dos cantos"]
        self.assertEqual((g["lidas"], g["segura"]), (2, {}))

    def test_futebol_preco_velho(self):
        self.gasto(20)  # confirmação do dia acabou
        self.pin_fut(400)
        self.fut({1: None}, odds=[1])
        lista, odds = self.fut({1: None}, 30, [1])
        self.assertTrue(lista["segura"] and lista["minuto"] and odds["1"]["segura"])
        lista, odds = self.fut({1: None}, 30, [1])
        self.assertIsNone(lista["segura"])  # a lista é lida ao menos 1 vez por minuto (momento do jogo)
        self.assertTrue(odds["1"]["segura"])  # as odds continuam sem utilidade
        self.gasto(2)  # confirmação possível: a segura lê tudo
        lista, odds = self.fut({1: None}, 30, [1])
        self.assertEqual((lista["segura"], odds["1"]["segura"]), (None, None))
        self.assertTrue(lista["minuto"])

    def test_futebol_parte_da_cota(self):
        dia = (economia.datetime.now(economia.timezone.utc) - economia.timedelta(hours=9)).date().isoformat()
        self.uso.write_text(json.dumps({"dia": dia, "usadas": 12, "futebol": 12, "jogos": {}}), encoding="utf-8")
        self.assertFalse(economia.pode_confirmar(CFG, ["1"], True))  # 60% de 20
        self.assertTrue(economia.pode_confirmar(CFG, ["1"]))

    def test_futebol_foto_e_alerta_em_risco(self):
        self.gasto(20)
        self.pin_fut(200)
        for _ in range(6):
            self.fut({1: None}, 60, [1], [1])
        g = economia._DIAS[economia._dia()]["futebol: foto dos cantos"]
        self.assertEqual((g["lidas"], sum(g["segura"].values())), (6, 4))
        economia.conferir([{"esporte": "Futebol", "evento_id": "k1", "jogo": "A x B", "selecao": "Over 2.5"}])
        self.assertEqual(len(economia._DIAS[economia._dia()]["futebol: lista ao vivo"]["perdidos"]), 2)

    def test_ligado_no_monitor(self):
        caminho = next(iter(aovivo.CAMINHOS)).split("/")
        ev = lambda i, m, per: {"event": {"id": i, "path": [{"termKey": x} for x in caminho]}, "liveData": {"matchClock": {"minute": m, "periodId": per, "running": True}}}
        per = next(k for k, v in canto_limite.PERIODO.items() if v == "FT")
        j = aovivo.jogos_da_lista({"events": [ev(1, 60, per), ev(2, max(canto_limite.BASE["FT"]) - 1, per), {"event": {"id": 3, "path": []}}]})
        self.assertEqual((set(j), bool(j[1]), bool(j[2])), ({1, 2}, False, True))
        self.pin_fut(400)
        self.gasto(20)
        with mock.patch.object(aovivo, "_kambi_totais_ao_vivo", lambda i: {"gols": {}}), mock.patch.dict(aovivo._K_VOLTA, clear=True), mock.patch.dict(aovivo.CFG_SOMBRA, CFG):
            economia.antes_fut(CFG)
            economia.depois_fut(j)
            self.assertEqual(aovivo.kambi_totais_ao_vivo(1), {"gols": {}})  # a leitura real acontece igual
            aovivo.kambi_totais_ao_vivo(1)
            aovivo.kambi_totais_ao_vivo(2, foto=True)
        g = economia._DIAS[economia._dia()]
        self.assertEqual((g["futebol: odds dos jogos"]["lidas"], g["futebol: foto dos cantos"]["lidas"]), (1, 1))

    def test_erro_na_sombra_nao_sobe(self):
        with redirect_stdout(io.StringIO()) as s, mock.patch.object(economia, "motivo", side_effect=ValueError("x")):
            economia.antes(CFG, "nba")
            economia.depois("nba", [{"sem": "evento"}])
            economia.conferir([None])
        self.assertIn("economia (sombra)", s.getvalue())


def noite(gasta):
    """Uma noite de 3 jogos no ritmo do monitor (30 s; 15 s no minuto do preço novo). Devolve o resumo da economia."""
    t = Economia()
    t.setUp()
    t.gasto(20 if gasta == "esgotada" else 5)
    ini, fim = (0, 1800, 9000), 9000 + 8400
    while REL[0] < fim:
        idade = REL[0] % 907
        t.pin(idade)
        for i, a in enumerate(ini):  # vagas enchem no meio do 3º quarto
            if REL[0] > a + 5400:
                coletor.CHEIOS.add(str(i))
        t.ler(*[(i, min(48, (REL[0] - a) / 175)) for i, a in enumerate(ini) if a <= REL[0] < a + 8400])
        REL[0] += 15 if idade < 45 else 30
    economia.gravar()
    r = economia.resumo()
    t.doCleanups()
    return r


if __name__ == "__main__":
    if "--noite" in sys.argv:
        for g in ("disponível", "esgotada"):
            print(f"confirmação {g}:\n{noite(g)}")
    else:
        unittest.main()
