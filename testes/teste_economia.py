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
        for d in (economia._VISTO, economia._VOLTA, economia._DIAS, sincronia._PIN, coletor.CHEIOS):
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
        d = next(iter(json.loads(economia.ARQ.read_text(encoding="utf-8")).values()))
        self.assertEqual((d["lidas"], len(d["perdidos"]), sum(d["segura"].values())), (2, 2, 1))
        self.assertIn("RISCO", economia.resumo())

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
