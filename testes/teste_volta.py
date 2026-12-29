"""Volta da pausa no modelo de 30/12: só com a conferência aprovada; o que passou não se repete; o dono é avisado."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import aviso_dono
import bot
import pausa
import volta

BR = timezone(timedelta(hours=-3))
INI, FIM = datetime(2026, 12, 29, 4, 15, tzinfo=BR), datetime(2026, 12, 30, 9, tzinfo=BR)


class Volta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.arq = Path(t.name) / "volta.json"
        self.cfg = {"fontes_diretas": False, "pausa": {"inicio": INI.isoformat(), "fim": FIM.isoformat(), "conferir": True}}
        self.cartas, self.chamadas, self.falha = [], [], set()

        def item(nome):
            def f():
                self.chamadas.append(nome)
                volta.exigir(nome not in self.falha, f"{nome} fora")
                return "respondeu"
            return f
        itens = [(n, item(n), n in "AB") for n in "ABC"]
        for m in (mock.patch.object(pausa, "VOLTA", self.arq), mock.patch.object(pausa, "_config", lambda: self.cfg), mock.patch.object(pausa, "periodo", lambda: (INI, FIM)), mock.patch.object(volta, "ITENS", itens),
                  mock.patch.object(bot, "carregar_config", lambda: None), mock.patch.object(aviso_dono, "enviar", lambda t, x: self.cartas.append((t, x))), mock.patch.object(sys, "argv", ["volta.py"])):
            m.start()
            self.addCleanup(m.stop)

    def test_so_volta_com_a_conferencia(self):
        depois = FIM + timedelta(minutes=1)
        self.assertEqual(pausa.resta(agora=FIM - timedelta(minutes=10)), 600)
        self.assertEqual(pausa.resta(agora=depois), 300)
        self.falha = {"B"}
        volta.main(FIM - timedelta(minutes=50))
        self.assertGreater(pausa.resta(agora=depois), 0)
        self.falha = set()
        volta.main(FIM - timedelta(minutes=30))
        self.assertEqual(pausa.resta(agora=depois), 0)
        self.assertGreater(pausa.resta(agora=FIM - timedelta(minutes=10)), 0)      # aprovada, mas ainda não deu 9h
        self.assertEqual(self.chamadas, ["A", "B", "C", "B"])                      # só o que falhou é repetido
        volta.main(depois)
        self.assertEqual(len(self.chamadas), 4)

    def test_fonte_secundaria_nao_segura(self):
        self.falha = {"C"}
        volta.main(FIM - timedelta(minutes=50))
        self.assertEqual(pausa.resta(agora=FIM), 0)
        self.assertIn("FALHOU - C", self.cartas[0][1])
        self.assertIn("aprovada", self.cartas[0][0])

    def test_um_email_por_motivo(self):
        self.falha = {"A", "B"}
        for m in (50, 30, 10):
            volta.main(FIM - timedelta(minutes=m))
        self.assertEqual(len(self.cartas), 1)
        self.falha = {"B"}
        volta.main(FIM)
        self.falha = set()
        volta.main(FIM)
        self.assertEqual(["segue em pausa" in t for t, _ in self.cartas], [True, True, False])

    def test_sem_hora_marcada_espera_a_ordem(self):
        fim, saida = datetime(2027, 12, 31, 11, tzinfo=BR), self.arq.with_name("saida")
        with mock.patch.object(pausa, "periodo", lambda: (INI, fim)), mock.patch.dict("os.environ", {"GITHUB_OUTPUT": str(saida)}):
            volta.main(FIM)
            self.assertGreater(pausa.resta(agora=FIM + timedelta(hours=5)), 0)     # aprovada, e mesmo assim em pausa
        self.assertIn("espera a sua ordem", self.cartas[0][0])
        self.assertEqual(saida.read_text(encoding="utf-8"), "passou=false\n")       # não pede monitor
        self.assertEqual(pausa.resta(agora=FIM), 0)                                # o dono marcou a hora: a aprovação vale

    def test_dono_pode_liberar(self):
        self.falha = {"A"}
        with mock.patch.object(sys, "argv", ["volta.py", "--liberar"]):
            volta.main(FIM)
        self.assertEqual(pausa.resta(agora=FIM), 0)

    def test_aprovacao_de_outra_pausa_nao_vale(self):
        self.arq.write_text(json.dumps({"ok": True, "em": (INI - timedelta(days=3)).isoformat()}), encoding="utf-8")
        self.assertGreater(pausa.resta(agora=FIM), 0)

    def test_radar_de_hoje_volta_como_antes(self):
        for muda in ({"fontes_diretas": True}, {"pausa": {"inicio": INI.isoformat(), "fim": FIM.isoformat()}}):
            with mock.patch.dict(self.cfg, muda):
                self.assertEqual(pausa.resta(agora=FIM), 0)
        self.assertEqual(pausa.resta(agora=INI - timedelta(hours=1)), 0)

    def test_religar_nao_pede_dois_monitores(self):
        for estados, pediu in (("completed\nin_progress", False), ("completed", True)):
            feitos = []
            sh = lambda *a: feitos.append(a) or mock.Mock(returncode=0, stdout=estados)
            self.assertEqual(volta.religar(sh), pediu)
            self.assertEqual(sum("aovivo.yml" in a and "run" == a[2] for a in feitos), int(pediu))

    def test_erro_nao_mostra_endereco(self):
        def ruim():
            raise RuntimeError("https://x?apiKey=SEGREDO")
        r = volta.conferir({}, [("X", ruim, True)])
        self.assertNotIn("SEGREDO", json.dumps(r))


if __name__ == "__main__":
    unittest.main()
