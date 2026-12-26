"""Relógio do monitor: cada vez é pedida uma só vez, na hora; o cron atrasado não repete, e cobre quando o relógio falha."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import io
import json
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import relogio

T = lambda h, m=0, d=26: datetime(2026, 12, d, h, m, tzinfo=timezone.utc)
z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")


class GitHub:
    """GitHub de mentira: guarda as rodadas e responde ao gh."""
    def __init__(self):
        self.r, self.agora, self.listas, self.fora = [], None, 0, False

    def add(self, wf, titulo, event="workflow_dispatch", status="completed", conclusion="success", t=None):
        self.r.insert(0, dict(wf=wf, displayTitle=titulo, event=event, status=status, conclusion=conclusion, createdAt=z(t or self.agora)))

    def __call__(self, *a):
        if self.fora:
            return SimpleNamespace(returncode=1, stdout="", stderr="fora do ar")
        if a[:3] == ("gh", "run", "list"):
            self.listas += 1
            return SimpleNamespace(returncode=0, stdout=json.dumps([x for x in self.r if x["wf"] == a[4]]), stderr="")
        campos = dict(x.split("=", 1) for x in a[4:] if "=" in x)
        self.add(a[3], f"Relógio [{campos['horario']}] {campos['vez']}")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class Relogio(unittest.TestCase):
    def setUp(self):
        relogio._RESOLVIDAS.clear()
        self.g = GitHub()

    def bater(self, t, cfg=None):
        self.g.agora = t
        with redirect_stdout(io.StringIO()):
            return relogio.bater(cfg or {}, t, self.g)

    def cron(self, wf, cron, t):
        """O que a rodada do cron decide ao chegar em t."""
        out = io.StringIO()
        with mock.patch.object(relogio, "rodadas", lambda w: relogio_rodadas(w, self.g)), mock.patch.object(relogio, "datetime", wraps=datetime) as d, \
                mock.patch("sys.argv", ["relogio.py", wf, cron]), redirect_stdout(out), redirect_stderr(io.StringIO()):
            d.now.return_value = t
            relogio.main()
        return out.getvalue().strip()

    def test_dia_inteiro_uma_vez_cada_e_na_hora(self):
        t, ped = T(0), []
        while t < T(0, d=27):
            ped += [(w, c, v, t) for w, c, v in self.bater(t)]
            t += timedelta(seconds=60)
        ped = [p for p in ped if p[2] >= T(0)]
        self.assertEqual(sum(p[0] == "bot.yml" for p in ped), 14)
        self.assertEqual(sum(p[0] == "varredura.yml" for p in ped), 26)
        self.assertEqual(len({p[:3] for p in ped}), 40)
        self.assertLessEqual(max(p[3] - p[2] for p in ped), timedelta(minutes=2))
        self.assertLess(self.g.listas, 60)  # só pergunta ao GitHub quando há vez em aberto

    def test_troca_de_turno_nao_repete(self):
        self.assertEqual(len(self.bater(T(9, 1))), 1)
        relogio._RESOLVIDAS.clear()  # turno novo
        self.assertEqual(self.bater(T(9, 5)), [])

    def test_cron_atrasado_nao_repete(self):
        self.bater(T(9, 1))
        self.assertEqual(self.cron("bot.yml", "0 9 * * *", T(9, 43)), "ligado=false")
        self.assertEqual(self.cron("bot.yml", "0 15 * * *", T(15, 40)), "ligado=true")

    def test_cron_cobre_relogio_que_nao_pediu_falhou_ou_foi_cancelado(self):
        self.assertEqual(self.cron("bot.yml", "0 9 * * *", T(9, 43)), "ligado=true")
        for c in ("failure", "cancelled"):
            self.g.r.clear()
            self.g.add("bot.yml", "Relógio [0 9 * * *] 2026-12-26T09:00Z", conclusion=c, t=T(9))
            self.assertEqual(self.cron("bot.yml", "0 9 * * *", T(9, 43)), "ligado=true")

    def test_cron_nao_se_ve_na_lista(self):
        self.g.add("bot.yml", "Agendada [0 9 * * *]", event="schedule", status="in_progress", conclusion="", t=T(9, 43))
        self.assertEqual(self.cron("bot.yml", "0 9 * * *", T(9, 44)), "ligado=true")

    def test_cron_que_chegou_antes_vale(self):
        self.g.add("bot.yml", "Agendada [0 9 * * *]", event="schedule", status="in_progress", conclusion="", t=T(9, 0))
        self.assertEqual(self.bater(T(9, 1)), [])

    def test_fila_ocupada_espera(self):
        self.g.add("bot.yml", "Bot de value bets", status="pending", conclusion="", t=T(9))
        self.assertEqual(self.bater(T(9, 1)), [])
        self.g.r[0].update(status="completed", conclusion="success")
        self.assertEqual(len(self.bater(T(9, 3))), 1)

    def test_vez_velha_nao_e_pedida(self):
        self.assertEqual(self.bater(T(13, 30)), [])  # revisão das 12:15 e varredura das 13:07 já passaram da validade

    def test_mais_recente_dispensa_a_anterior(self):
        self.assertEqual(self.bater(T(9, 1)), [("bot.yml", "0 9 * * *", T(9))])  # e não a revisão das 8:15
        self.assertEqual(self.bater(T(9, 2)), [])

    def test_github_fora_tenta_de_novo(self):
        self.g.fora = True
        self.assertEqual(self.bater(T(9, 1)), [])
        self.g.fora = False
        self.assertEqual(len(self.bater(T(9, 2))), 1)

    def test_desligado(self):
        self.assertEqual(self.bater(T(9, 1), {"relogio": False}), [])

    def test_crons_iguais_aos_dos_arquivos(self):
        for wf, (_, crons) in relogio.AGENDA.items():
            t = (Path(".github/workflows") / wf).read_text(encoding="utf-8")
            self.assertEqual(set(re.findall(r'- cron: "([^"]+)"', t)), set(crons))
            self.assertIn("inputs.vez", t)


def relogio_rodadas(w, g):
    return [x for x in g.r if x["wf"] == w]


if __name__ == "__main__":
    unittest.main()
