"""Confere se o site no ar (Cloudflare Pages) é o que acabou de ser publicado. Roda no bot.yml logo depois da publicação.
Sai com 1 se estiver fora do ar ou desatualizado. Aviso no celular (ntfy) só com --avisar (2 rodadas por dia, para não encher)."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SITE = "https://radardorafa.pages.dev/"
ARQS = ("index.html", "stats.html", "versao.txt")
PLANILHAS = ("planilha.json", "planilha_aovivo.json")  # vêm do GitHub na hora do acesso (functions/_middleware.js)


def _robo():
    """Passe do robô para ler o site por trás do login (ver functions/_middleware.js)."""
    try:
        import usuarios_site
        return {"X-Robo": usuarios_site.cabecalho_robo(json.loads(os.environ["USUARIOS_SITE"])["segredo"])}
    except (KeyError, ValueError):
        return {}


def aberto(site=SITE):
    """Arquivos que saem SEM login (não pode haver nenhum)."""
    out = []
    for a in ("", "planilha.json", "planilha.csv", "criterios.json", "versao.txt", "stats", "stats_nba.json", "stats_futebol.json"):
        try:
            urllib.request.urlopen(urllib.request.Request(site + a, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).close()
            out.append(f"{a or 'página'} aberto sem login")
        except urllib.error.HTTPError as e:
            if e.code != 401:
                out.append(f"{a or 'página'}: HTTP {e.code}")
    return out


def diferencas(site=SITE, pasta="web"):
    ruins = []
    for a in ARQS:
        url = site + {"index.html": "", "stats.html": "stats"}.get(a, a)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **_robo()}), timeout=20) as r:
                if r.read() != (Path(pasta) / a).read_bytes():
                    ruins.append(f"{a} desatualizado")
        except Exception as e:
            ruins.append(f"{a}: {type(e).__name__} {getattr(e, 'code', '')}".strip())
    for a in ("stats_nba.json", "stats_futebol.json"):
        try:
            with urllib.request.urlopen(urllib.request.Request(site + a, headers={"User-Agent": "Mozilla/5.0", **_robo()}), timeout=20) as r:
                if not isinstance(json.loads(r.read()), dict):
                    ruins.append(f"{a} inválido")
        except Exception as e:
            ruins.append(f"{a}: {type(e).__name__} {getattr(e, 'code', '')}".strip())
    for a in PLANILHAS:
        try:
            with urllib.request.urlopen(urllib.request.Request(site + a, headers={"User-Agent": "Mozilla/5.0", **_robo()}), timeout=20) as r:
                if not isinstance(json.loads(r.read()), list):
                    ruins.append(f"{a} inválida")
                elif r.headers.get("X-Dados") != "github":
                    ruins.append(f"{a}: o site não conseguiu ler do GitHub (mostra a cópia antiga)")
        except Exception as e:
            ruins.append(f"{a}: {type(e).__name__} {getattr(e, 'code', '')}".strip())
    return ruins


def avisar(ruins):
    topico = os.environ.get("NTFY_TOPICO", "").strip()
    if not topico:
        return
    d = {"topic": topico, "title": "Radar do Rafa: problema no site novo", "priority": 3,
         "message": "O site na Cloudflare não atualizou (" + "; ".join(ruins)[:300] + "). Os alertas continuam normais."}
    req = urllib.request.Request("https://ntfy.sh/", json.dumps(d).encode("utf-8"), {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
        print("aviso enviado")
    except Exception as e:
        print(f"aviso falhou: {type(e).__name__}")  # sem a mensagem: o tópico é secreto


def versao(pasta="web"):
    """Código do que obriga a publicar de novo: página, imagens, login e usuários (as planilhas não contam)."""
    import hashlib
    raiz, h = Path(__file__).resolve().parent, hashlib.sha256()
    arqs = [p for p in Path(pasta).rglob("*") if p.is_file() and p.suffix not in (".json", ".csv", ".txt")]
    for p in sorted(arqs, key=lambda p: p.as_posix()) + [Path(pasta) / "_routes.json", raiz / "functions" / "_middleware.js", raiz / "site_usuarios.js"]:
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def precisa_publicar():
    """Grava web/versao.txt e diz se o site no ar é outro. Na dúvida (site fora, erro), publica."""
    v = versao()
    Path("web/versao.txt").write_text(v, encoding="utf-8")
    try:
        with urllib.request.urlopen(urllib.request.Request(SITE + "versao.txt", headers={"User-Agent": "Mozilla/5.0", **_robo()}), timeout=20) as r:
            return r.read().decode() != v
    except Exception:
        return True


if __name__ == "__main__":
    if "--precisa" in sys.argv:
        sys.exit(0 if precisa_publicar() else 1)
    for tentativa in range(4):  # a troca de versão pode levar alguns segundos
        ruins = diferencas() + aberto()
        if not ruins:
            print("SITE OK: no ar, atualizado e fechado para quem não tem login")
            sys.exit(0)
        if tentativa < 3:
            time.sleep(10)
    print("SITE COM PROBLEMA: " + "; ".join(ruins))
    if "--avisar" in sys.argv:
        avisar(ruins)
    sys.exit(1)
