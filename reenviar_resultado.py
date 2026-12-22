"""Manda ao grupo do Telegram o green/red de um jogo já conferido da planilha ao vivo (workflow teste_telegram.yml, campo "jogo")."""
import html
import os
import sys

import aovivo
import bot

sys.stdout.reconfigure(encoding="utf-8")
nome = os.environ.get("JOGO", "").strip().lower()
ps = [p for p in aovivo._ler(aovivo.PLAN_AV, []) if nome and nome in p["jogo"].lower() and p["resultado"] in aovivo.GREEN + aovivo.RED]
ps = [p for p in ps if p["evento_id"] == ps[-1]["evento_id"]]  # só o jogo mais recente com esse nome
if not ps:
    sys.exit("nenhum resultado conferido para esse jogo")
linhas = aovivo._aviso_resultado(ps, "Ao vivo", 10)
print("\n".join(t for t, _ in linhas))
if "--ver" not in sys.argv:
    bot.enviar_telegram(bot.carregar_config(), "\n".join(f"<b>{html.escape(t)}</b>" if b else html.escape(t) for t, b in linhas))
    print("mensagem enviada")
