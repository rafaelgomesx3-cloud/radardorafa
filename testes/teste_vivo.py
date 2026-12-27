"""Cantos e placa no repositório privado: trazer no começo do turno, juntar no fim, sem perder nada de nenhum lado."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import vivo
from teste_guardar import BASH, GIT, RAIZ

J = lambda d: json.dumps(d, ensure_ascii=False)
AGORA = datetime.now(timezone.utc)
JOGO = lambda n, dias=0: {"jogo": n, "inicio": f"{datetime.fromtimestamp(AGORA.timestamp() - dias * 86400, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"}


def grava(p, t):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(t, encoding="utf-8", newline="\n")


class Vivo(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def test_juntar(self):
        o, d = self.d / "o", self.d / "d"
        grava(d / "cantos/2027-01-05/13.jsonl", '{"a":1}\n{"a":2}\n')
        grava(o / "cantos/2027-01-05/13.jsonl", '{"a":2}\n{"a":3}\n')
        grava(o / "cantos/2027-01-05/14.jsonl", '{"b":1}\n')
        grava(d / "cantos/placares.json", J({"1": JOGO("velho", 5), "2": JOGO("privado"), "3": JOGO("antes")}))
        grava(o / "cantos/placares.json", J({"3": JOGO("depois"), "4": JOGO("turno")}))
        grava(d / "placa.json", J([{"evento_id": "k1", "tempo": "1T", "resultado": "pendente"}, {"evento_id": "k1", "tempo": "FT"}]))
        grava(o / "placa.json", J([{"evento_id": "k1", "tempo": "1T", "resultado": "conferido"}, {"evento_id": "k2", "tempo": "FT"}]))
        self.assertEqual(vivo.juntar(o, d), 2)
        self.assertEqual((d / "cantos/2027-01-05/13.jsonl").read_text(), '{"a":1}\n{"a":2}\n{"a":3}\n')
        p = json.loads((d / "cantos/placares.json").read_text(encoding="utf-8"))
        self.assertEqual({k: x["jogo"] for k, x in p.items()}, {"2": "privado", "3": "depois", "4": "turno"})
        x = json.loads((d / "placa.json").read_text(encoding="utf-8"))
        self.assertEqual([(i["evento_id"], i["tempo"], i.get("resultado")) for i in x], [("k1", "1T", "conferido"), ("k1", "FT", None), ("k2", "FT", None)])
        self.assertEqual(vivo.juntar(o, d), 0)  # repetir não duplica

    def test_destino_estragado_nao_e_apagado(self):
        grava(self.d / "o/placa.json", "[]")
        grava(self.d / "d/placa.json", "<<<<")
        with self.assertRaises(ValueError):
            vivo.juntar(self.d / "o", self.d / "d")
        self.assertEqual((self.d / "d/placa.json").read_text(), "<<<<")

    @unittest.skipUnless(GIT and BASH, "sem git ou bash")
    def test_turno_inteiro(self):
        amb = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "VIVO_PASTA"}
        amb["GITHUB_RUN_ID"] = "99"

        def sh(pasta, *a):
            r = subprocess.run(a, cwd=self.d / pasta, env=amb, capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout
        ops = ("-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t")
        sh(".", GIT, "init", "-q", "--bare", "-b", "main", "o.git")
        sh(".", GIT, "clone", "-q", *ops, "o.git", "semente")
        grava(self.d / "semente/README.md", "x")
        for a in (("checkout", "-q", "-B", "main"), ("add", "-A"), ("commit", "-qm", "0"), ("push", "-qu", "origin", "main")):
            sh("semente", GIT, *a)
        proj = self.d / "proj"
        for f in ("guardar_linhas.sh", "trazer_vivo.sh", "vivo.py"):
            grava(proj / f, (RAIZ / f).read_text(encoding="utf-8"))
        grava(proj / "dados/cantos/placares.json", J({"1": JOGO("público")}))
        grava(proj / "dados/cantos/2027-01-05/10.jsonl", '{"a":1}\n')
        grava(proj / "dados/placa.json", J([{"evento_id": "k1", "tempo": "1T"}]))
        for turno, linhas in ((1, False), (2, True)):
            shutil.rmtree(self.d / "vivo", ignore_errors=True)
            stats = f".stats{turno}"  # pasta nova: no Windows o rmtree não apaga os arquivos do git
            sh("proj", GIT, "clone", "-q", *ops, "../o.git", stats)
            out = sh("proj", BASH, "trazer_vivo.sh", stats, "../vivo")
            self.assertIn("placa.json: veio de " + ("público" if turno == 1 else "privado"), out)
            pl = json.loads((self.d / "vivo/cantos/placares.json").read_text(encoding="utf-8"))
            self.assertEqual(sorted(pl), ["1"] if turno == 1 else ["1", "t1"])
            grava(self.d / "vivo/cantos/placares.json", J({**pl, f"t{turno}": JOGO("x")}))
            grava(self.d / f"vivo/cantos/2027-01-05/1{turno}.jsonl", f'{{"t":{turno}}}\n')
            if linhas:
                grava(self.d / "linhas/2027-01-05/99.jsonl", '{"l":1}\n')
            self.assertIn(f"linhas do basquete: {int(linhas)}", sh("proj", BASH, "guardar_linhas.sh", "../linhas", stats, "../vivo"))
        arqs = sh("o.git", GIT, "ls-tree", "-r", "--name-only", "main").split()
        self.assertEqual(arqs, ["README.md", "ao_vivo/cantos/2027-01-05/10.jsonl", "ao_vivo/cantos/2027-01-05/11.jsonl", "ao_vivo/cantos/2027-01-05/12.jsonl",
                                "ao_vivo/cantos/placares.json", "ao_vivo/placa.json", "odds/basquete/2027-01-05/99.jsonl"])
        self.assertEqual(sorted(json.loads(sh("o.git", GIT, "show", "main:ao_vivo/cantos/placares.json"))), ["1", "t1", "t2"])


if __name__ == "__main__":
    unittest.main()
