"""Aviso técnico só para o dono, por e-mail (26/12/2026: ele desinstalou o ntfy, e o Telegram é um grupo).

Usa a mesma conta do aviso de primeiro acesso do site (Resend; segredos RESEND_KEY e AVISO_EMAIL). Sem os segredos, não envia."""
import html
import json
import os
import urllib.request


def ligado():
    return bool(os.environ.get("RESEND_KEY", "").strip() and os.environ.get("AVISO_EMAIL", "").strip())


def fontes_paradas(arq=None):
    """No fim de cada rodada dos robôs do modelo de 30/12: e-mail se a balldontlie ou o API-Football falhou nela. Com `arq`, no máximo 1 a cada 6 h por fonte.
    (O monitor, que fica ligado, avisa a queda e a volta: aovivo.avisar_fontes.)"""
    import time

    import api_futebol
    import balldontlie
    try:
        ja = json.loads(arq.read_text(encoding="utf-8")) if arq else {}
    except (OSError, ValueError):
        ja = {}
    n = 0
    for nome, est in (("balldontlie", balldontlie._EST), ("API-Football", api_futebol._EST)):
        if not est["seguidas"] or time.time() - ja.get(nome, 0) < 6 * 3600:
            continue
        chave = " Confira a chave e o plano." if est.get("motivo") in ("HTTP 401", "HTTP 403") else ""
        try:
            enviar(f"{nome} falhou", f"Motivo: {est.get('motivo') or 'sem resposta'}.{chave} O robô segue com o que tem e tenta de novo na próxima rodada.")
            ja[nome], n = time.time(), n + 1
        except Exception as e:
            print(f"aviso das fontes: {type(e).__name__}", flush=True)
    if n and arq:
        arq.parent.mkdir(exist_ok=True)
        arq.write_text(json.dumps(ja), encoding="utf-8")
    return n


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
