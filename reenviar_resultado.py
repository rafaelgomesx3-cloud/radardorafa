"""Manda ao grupo do Telegram o green/red de um jogo já conferido (pré-jogo ou ao vivo) (workflow teste_telegram.yml, campo "jogo")."""
import html
import os
import sys

import aovivo
import bot

sys.stdout.reconfigure(encoding="utf-8")
nome = os.environ.get("JOGO", "").strip().lower()
feitos = [(p, rot) for rot, plan in (("Pré-jogo", bot.ler_planilha()), ("Ao vivo", aovivo._ler(aovivo.PLAN_AV, []))) for p in plan
          if nome and nome in p["jogo"].lower() and p["resultado"] in aovivo.GREEN + aovivo.RED]
if not feitos:
    sys.exit("nenhum resultado conferido para esse jogo")
ult, rotulo = max(feitos, key=lambda x: (x[0]["inicio"], x[1] == "Ao vivo"))  # jogo mais recente; se tiver os dois, o ao vivo
ps = [p for p, rot in feitos if rot == rotulo and p["evento_id"] == ult["evento_id"]]
linhas = aovivo._aviso_resultado(ps, rotulo, 10)
print("\n".join(t for t, _ in linhas))
if "--ver" not in sys.argv:
    bot.enviar_telegram(bot.carregar_config(), "\n".join(f"<b>{html.escape(t)}</b>" if b else html.escape(t) for t, b in linhas))
    print("mensagem enviada")
