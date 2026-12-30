"""Usuários do site (login). Só quem tem este computador cadastra: o arquivo fica FORA do repositório, que é público, e
só guarda códigos (nunca a senha). O site recebe a lista pelo segredo USUARIOS_SITE do GitHub.

  python usuarios_site.py --novo fulano@email.com --nome Fulano   cria com senha sorteada (30 dias; --dias N; --sem-validade)
  python usuarios_site.py --senha dono                            sorteia outra senha (derruba as sessões abertas)
  python usuarios_site.py --escolher dono                         você digita a senha
  python usuarios_site.py --renovar LOGIN | --remover LOGIN | --listar | --publicar
A senha sorteada vai para a área de transferência, não aparece na tela. Nada muda no site até o --publicar."""
import argparse
import getpass
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ARQ = Path(os.environ.get("RADAR_USUARIOS") or Path(__file__).resolve().parent.parent / "radar-usuarios" / "usuarios.json")
MODULO = Path(__file__).resolve().parent / "site_usuarios.js"
REPO, CONTA, CONTA_PADRAO = "rafaelgomesx3-cloud/radardorafa", "rafaelgomesx3-cloud", "CENTRALDEESTUDOSAP"
DIA = 24 * 3600 * 1000


def ler():
    return json.loads(ARQ.read_text(encoding="utf-8")) if ARQ.exists() else {"segredo": secrets.token_hex(32), "usuarios": {}}


def salvar(d):
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def codigo(login, senha):
    """O mesmo cálculo da tela de login; o site guarda só o SHA-256 da chave."""
    k = hashlib.pbkdf2_hmac("sha256", senha.strip().encode("utf-8"), f"radardorafa:{login}".encode("utf-8"), 210000).hex()
    return hashlib.sha256(k.encode()).hexdigest()


def sortear():
    letras = "abcdefghjkmnpqrstuvwxyz23456789"  # sem 0/o, 1/l/i
    return "-".join("".join(secrets.choice(letras) for _ in range(4)) for _ in range(4))


def por_senha(d, login, senha):
    d["usuarios"][login].update(h=codigo(login, senha), v=secrets.token_hex(4))


def cabecalho_robo(segredo):
    return hmac.new(segredo.encode(), b"robo", hashlib.sha256).hexdigest()


def gerar_modulo():
    """No GitHub Actions: segredo -> módulo lido pela Cloudflare. Sem o segredo, o site fica fechado."""
    try:
        d = json.loads(os.environ.get("USUARIOS_SITE") or "{}")
    except ValueError:
        d = {}
    limpo = {"segredo": d.get("segredo", ""), "usuarios": d.get("usuarios", {}),
             "aviso": {"chave": os.environ.get("RESEND_KEY", "").strip(), "email": os.environ.get("AVISO_EMAIL", "").strip()},
             "nba": os.environ.get("BALLDONTLIE_KEY", "").strip()}     # aba Placares: a chave fica só no servidor (functions/_middleware.js)
    MODULO.write_text("export default " + json.dumps(limpo) + ";\n", encoding="utf-8")
    print(f"login do site: {len(limpo['usuarios'])} usuário(s)" if limpo["segredo"] else "login do site: SEM CADASTRO, site fechado")
    print("aviso de primeiro acesso: " + ("ligado" if all(limpo["aviso"].values()) else "desligado (faltam RESEND_KEY e AVISO_EMAIL)"))


def publicar(d):
    gh = lambda *a, **k: subprocess.run(["gh", *a], capture_output=True, text=True, **k)
    try:
        gh("auth", "switch", "-u", CONTA)
        r = gh("secret", "set", "USUARIOS_SITE", "-R", REPO, input=json.dumps(d))
        if r.returncode == 0:
            r = gh("workflow", "run", "bot.yml", "-R", REPO, "-f", "so_publicar=true")
    finally:
        gh("auth", "switch", "-u", CONTA_PADRAO)
    print("enviado; vale no site em uns 3 minutos" if r.returncode == 0 else "falhou: " + r.stderr[:200])
    return r.returncode


def main():
    a = argparse.ArgumentParser()
    for n in ("novo", "senha", "escolher", "renovar", "remover"):
        a.add_argument("--" + n, metavar="LOGIN")
    a.add_argument("--nome", default="")
    a.add_argument("--dias", type=int, default=30)
    for n in ("sem-validade", "listar", "publicar", "gerar-modulo"):
        a.add_argument("--" + n, action="store_true")
    o = a.parse_args()
    if o.gerar_modulo:
        return gerar_modulo()
    d, us = ler(), None
    us = d["usuarios"]
    login = (o.novo or o.senha or o.escolher or o.renovar or o.remover or "").strip().lower()
    if login and not o.novo and login not in us:
        sys.exit("esse usuário não existe")
    if o.novo:
        if login in us:
            sys.exit("esse usuário já existe (use --senha ou --renovar)")
        us[login] = {"nome": o.nome, "exp": None if o.sem_validade else int(time.time() * 1000) + o.dias * DIA}
    if o.novo or o.senha:
        senha = sortear()
        por_senha(d, login, senha)
        subprocess.run("clip", input=senha, text=True, shell=True, check=True)
        print(f"{login}: senha nova copiada para a área de transferência")
    if o.escolher:
        s1, s2 = getpass.getpass("Senha nova (não aparece): "), getpass.getpass("Repita: ")
        if s1 != s2 or len(s1.strip()) < 10:
            sys.exit("as senhas não batem ou têm menos de 10 caracteres; nada mudou")
        por_senha(d, login, s1)
        print("senha trocada")
    if o.renovar:
        us[login]["exp"] = int(time.time() * 1000) + o.dias * DIA
    if o.remover:
        us.pop(login)
    if login:
        salvar(d)
    if o.listar or login:
        for k, u in us.items():
            print(f"  {k} ({u.get('nome') or '-'}): " + (f"até {datetime.fromtimestamp(u['exp'] / 1000):%d/%m/%Y}" if u.get("exp") else "sem validade"))
    if o.publicar:
        return publicar(d)


if __name__ == "__main__":
    sys.exit(main())
