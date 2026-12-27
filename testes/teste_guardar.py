"""guardar.sh: um arquivo alterado e fora do "git add" não pode travar a gravação (aconteceu em 26/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
GIT = shutil.which("git")
BASH = next((str(p / "bin/bash.exe") for p in Path(GIT or "x").resolve().parents if (p / "bin/bash.exe").exists()), None) if os.name == "nt" else shutil.which("bash")


@unittest.skipUnless(GIT and BASH, "sem git ou bash")
class Guardar(unittest.TestCase):
    def test_arquivo_solto_nao_trava(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            amb = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            sh = lambda pasta, *a: subprocess.run(a, cwd=Path(d) / pasta, env=amb, capture_output=True, text=True, encoding="utf-8", timeout=60)
            sh(".", GIT, "init", "-q", "--bare", "-b", "main", "o.git")
            ops = ("-c", "core.autocrlf=false", "-c", "user.name=t", "-c", "user.email=t@t")
            sh(".", GIT, "clone", "-q", *ops, "o.git", "robo")
            robo = Path(d) / "robo"
            (robo / "dados").mkdir()
            for n in ("a", "b", "c"):
                (robo / "dados" / f"{n}.json").write_text("{}", encoding="utf-8")
            (robo / "guardar.sh").write_bytes((RAIZ / "guardar.sh").read_bytes().replace(b"\r\n", b"\n").replace(b"sleep $((i * 2))", b":"))
            for a in (("checkout", "-q", "-B", "main"), ("add", "-A"), ("commit", "-qm", "0"), ("push", "-qu", "origin", "main")):
                sh("robo", GIT, *a)
            sh(".", GIT, "clone", "-q", *ops, "o.git", "outro")
            (Path(d) / "outro/dados/a.json").write_text('{"outro": 1}', encoding="utf-8")
            sh("outro", GIT, "commit", "-qam", "outro")
            sh("outro", GIT, "push", "-q")
            (robo / "dados/b.json").write_text('{"monitor": 1}', encoding="utf-8")
            (robo / "dados/c.json").write_text('{"solto": 1}', encoding="utf-8")
            sh("robo", GIT, "add", "dados/b.json")
            r = sh("robo", BASH, "guardar.sh", "monitor")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            ver = lambda f: sh("o.git", GIT, "show", f"main:dados/{f}.json").stdout
            self.assertEqual((ver("a"), ver("b"), ver("c")), ('{"outro": 1}', '{"monitor": 1}', "{}"))
            self.assertIn("solto", (robo / "dados/c.json").read_text(encoding="utf-8"))  # a alteração solta continua lá


if __name__ == "__main__":
    unittest.main()
