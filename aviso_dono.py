"""Aviso técnico só para o dono, por e-mail (26/12/2026: ele desinstalou o ntfy, e o Telegram é um grupo).

Usa a mesma conta do aviso de primeiro acesso do site (Resend; segredos RESEND_KEY e AVISO_EMAIL). Sem os segredos, não envia."""
import html
import json
import os
import urllib.request


def ligado():
    return bool(os.environ.get("RESEND_KEY", "").strip() and os.environ.get("AVISO_EMAIL", "").strip())


def enviar(titulo, texto):
    """Levanta erro se o envio falhar: quem chama tenta de novo depois."""
    if not ligado():
        raise RuntimeError("e-mail de aviso não configurado")
    corpo = {"from": "Radar do Rafa <onboarding@resend.dev>", "to": [os.environ["AVISO_EMAIL"].strip()], "subject": f"Radar do Rafa · {titulo}",
             "html": f'<div style="font-family:Segoe UI,Arial,sans-serif;font-size:15px"><p><b>{html.escape(titulo)}</b></p><p>{html.escape(texto)}</p></div>'}
    req = urllib.request.Request("https://api.resend.com/emails", json.dumps(corpo).encode("utf-8"),
                                 {"Authorization": "Bearer " + os.environ["RESEND_KEY"].strip(), "Content-Type": "application/json", "User-Agent": "python-client/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()
    print(f"e-mail enviado ao dono: {titulo}", flush=True)
