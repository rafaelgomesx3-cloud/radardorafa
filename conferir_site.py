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
ARQS = ("index.html", "apostas.json", "criterios.json", "planilha.json", "planilha_aovivo.json")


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
    for a in ("", "planilha.json", "planilha.csv", "criterios.json", "bandeiras/de.svg"):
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
        url = site + ("" if a == "index.html" else a)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **_robo()}), timeout=20) as r:
                if r.read() != (Path(pasta) / a).read_bytes():
                    ruins.append(f"{a} desatualizado")
        except Exception as e:
            ruins.append(f"{a}: {type(e).__name__} {getattr(e, 'code', '')}".strip())
    return ruins


def avisar(ruins):
    topico = os.environ.get("NTFY_TOPICO", "").strip()
    if not topico:
        return
    d = {"topic": topico, "title": "Radar do Rafa: problema no site novo", "priority": 3,
         "message": "O site na Cloudflare não atualizou (" + "; ".join(ruins)[:300] + "). Os alertas continuam normais. "
                    "Enquanto isso use https://rafaelgomesx3-cloud.github.io/radardorafa/"}
    req = urllib.request.Request("https://ntfy.sh/", json.dumps(d).encode("utf-8"), {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).read()
        print("aviso enviado")
    except Exception as e:
        print(f"aviso falhou: {type(e).__name__}")  # sem a mensagem: o tópico é secreto


if __name__ == "__main__":
    for tentativa in range(4):  # a troca de versão pode levar alguns segundos
        ruins = diferencas() + aberto()
        if not ruins:
            print("SITE OK: no ar, igual ao publicado e fechado para quem não tem login")
            sys.exit(0)
        if tentativa < 3:
            time.sleep(10)
    print("SITE COM PROBLEMA: " + "; ".join(ruins))
    if "--avisar" in sys.argv:
        avisar(ruins)
    sys.exit(1)
