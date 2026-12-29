"""Checagem de qualidade do projeto: rodar antes de publicar. Uso: python checar.py

Confere o código, os dados, as rotinas do GitHub e se há chave exposta, e roda todos os testes de testes/ ao mesmo tempo.
Não usa internet, não gasta cota e não grava em dados/. Sai com 1 se algo falhar (o GitHub e o .githooks/pre-push usam isso)."""
import builtins
import json
import os
import re
import shutil
import subprocess
import symtable
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
LIMITE_SEG = 120  # por teste
CHAVES = {"Telegram": r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b", "GitHub": r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_\w{50,})", "Google": r"\bAIza[\w-]{35}\b",
          "Groq": r"\bgsk_[A-Za-z0-9]{40,}", "Resend": r"\bre_[A-Za-z0-9]{8,}_[A-Za-z0-9]{16,}", "chave privada": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
          "The Odds API": r"(?i)api_?key[\"']?\s*[=:]\s*[\"']?[0-9a-f]{32}\b"}


def arquivos():
    r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", check=True)
    return [RAIZ / f for f in r.stdout.splitlines() if (RAIZ / f).is_file()]


def soltos(texto, nome):
    """Nomes usados que ninguém define no arquivo (o erro só apareceria com o robô rodando). Não precisa do ruff, que não existe no PC."""
    if "import *" in texto:
        return []
    topo, usados = symtable.symtable(texto, nome, "exec"), set()
    conhece = {s.get_name() for s in topo.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()} | set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__annotations__", "__conditional_annotations__"}

    def ver(t):
        for s in t.get_symbols():
            if s.is_global() and s.is_assigned() or t is not topo and s.is_declared_global() and (s.is_assigned() or s.is_imported()):
                conhece.add(s.get_name())
            if s.is_referenced() and (t is topo or s.is_global()):
                usados.add(s.get_name())
        for f in t.get_children():
            ver(f)
    ver(topo)
    return sorted(usados - conhece)


def codigo(arqs):
    """Todo arquivo Python compila; com o ruff instalado, também nomes que não existem e outros erros (regras em ruff.toml)."""
    erros = []
    for f in (a for a in arqs if a.suffix == ".py"):
        try:
            compile(f.read_text(encoding="utf-8"), str(f), "exec")
            erros += [f"{f.relative_to(RAIZ)}: usa {n} sem importar nem definir" for n in soltos(f.read_text(encoding="utf-8"), str(f))]
        except SyntaxError as e:
            erros.append(f"{f.relative_to(RAIZ)}:{e.lineno} {e.msg}")
    if shutil.which("ruff"):
        r = subprocess.run(["ruff", "check", "--no-cache", "--output-format", "concise", "."], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8")
        erros += r.stdout.splitlines() if r.returncode else []
    elif os.environ.get("CI"):
        erros.append("ruff não instalado")
    return erros


def dados(arqs):
    """Os JSON abrem, e os critérios de aposta estão em faixas que fazem sentido."""
    erros = []
    for f in (a for a in arqs if a.suffix == ".json"):
        try:
            json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            erros.append(f"{f.relative_to(RAIZ)}: {e}")
    if erros:
        return erros
    c = json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
    regras = {"EV mínimo e máximo": 0 < c["ev_minimo"] < c["ev_maximo"] <= 0.5, "faixa de odds": 1 < c["odd_minima"] < c["odd_teto"] <= c["odd_maxima"],
              "banca e unidade": 0 < c["unidade"] <= c["banca"], "fração de Kelly": 0 < c["fracao_kelly"] <= 1, "aposta máxima": 0 < c["aposta_maxima_pct"] <= 0.1,
              "limites de exposição": 0 < c["exposicao_max_jogo"] <= c["exposicao_max_dia"] <= 1 and 0 <= c["exposicao_aovivo_dia"] <= c["exposicao_max_dia"],
              "chaves vazias (ficam nos segredos do GitHub)": not any(c.get(k) for k in ("api_key", "telegram_token", "telegram_chat_id", "whatsapp_apikey"))}
    return [f"config.json: {n}" for n, ok in regras.items() if not ok]


def rotinas(arqs):
    """Os arquivos que as rotinas do GitHub chamam existem."""
    nomes, erros = {str(a.relative_to(RAIZ)).replace("\\", "/") for a in arqs}, []
    for f in (a for a in arqs if a.parent.name == "workflows"):
        t = f.read_text(encoding="utf-8")
        usa = set(re.findall(r"\b(?:python3?|bash|node) ([\w/.-]+\.(?:py|sh|mjs))\b", t)) | set(re.findall(r'"([\w/.-]+\.(?:py|json))"', next(iter(re.findall(r"^    paths: \[.*\]", t, re.M)), "")))
        erros += [f"{f.name}: {u} não existe" for u in sorted(usa - nomes)]
    return erros


def segredos(arqs):
    """Nenhuma chave em arquivo do repositório, que é público. Mostra só o lugar, nunca a chave."""
    erros = []
    for f in arqs:
        try:
            t = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        erros += [f"{f.relative_to(RAIZ)}:{t.count(chr(10), 0, m.start()) + 1} parece chave ({n})" for n, r in CHAVES.items() for m in re.finditer(r, t)]
    return erros


def teste(f):
    node = f.suffix == ".mjs"
    if node and not shutil.which("node"):
        return f, "falhou" if os.environ.get("CI") else "pulado", 0, "sem o Node neste computador; o GitHub roda"
    t = time.monotonic()
    try:
        r = subprocess.run(["node", str(f)] if node else [sys.executable, "-X", "utf8", str(f)], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LIMITE_SEG)
        ok, saida = r.returncode == 0, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        ok, saida = False, f"passou de {LIMITE_SEG} s"
    return f, "ok" if ok else "falhou", time.monotonic() - t, saida


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    arqs, ruim = arquivos(), False
    for nome, f in (("código", codigo), ("dados e critérios", dados), ("rotinas do GitHub", rotinas), ("chaves expostas", segredos)):
        erros = f(arqs)
        ruim |= bool(erros)
        print(f"{'FALHOU' if erros else 'ok    '} {nome}", *erros, sep="\n         ", flush=True)
    suites = sorted([*(RAIZ / "testes").glob("teste_*.py"), *(RAIZ / "testes").glob("teste_*.mjs")])
    with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as ex:
        for f, como, seg, saida in ex.map(teste, suites):
            ruim |= como == "falhou"
            print(f"{ {'ok': 'ok    ', 'falhou': 'FALHOU', 'pulado': 'pulado'}[como]} {f.name} ({seg:.0f} s)", flush=True)
            if como != "ok":
                print("         " + "\n         ".join(saida.splitlines()[-25:]), flush=True)
    print("\nNÃO PUBLICAR: há falha acima" if ruim else "\nTUDO OK")
    return int(ruim)


if __name__ == "__main__":
    sys.exit(main())
