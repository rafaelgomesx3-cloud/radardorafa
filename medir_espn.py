"""Mede se a ESPN recusa o robô: consultas no ritmo do monitor ao vivo por N minutos, pela mesma proteção (espn.py).

Uso (só no GitHub, workflow teste_espn.yml): python medir_espn.py 30. Não é teste de carga: a cada 25 s lê o placar do dia e a
ficha de até 6 jogos, como numa noite cheia. Não grava nada em dados/."""
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import analista
import coletor
import espn

API = "https://site.api.espn.com/apis/site/v2/sports/"


def jogos(liga, dia):
    d = json.loads(analista._get(f"{API}{liga}/scoreboard?dates={dia}"))
    ordem = {"in": 0, "pre": 1, "post": 2}
    evs = sorted(d.get("events", []), key=lambda e: ordem.get(e["status"]["type"].get("state"), 3))
    return [(liga, e["id"]) for e in evs]


def avisar(titulo, texto):
    """E-mail ao dono na hora em que a ESPN bloqueia ou volta (pedido do usuário)."""
    import aviso_dono
    aviso_dono.enviar(f"Teste da ESPN: {titulo}", texto)


def main(minutos):
    if espn.PC[0]:
        raise SystemExit("só no GitHub: este PC tem limite próprio")
    dia = f"{datetime.now(timezone.utc) - timedelta(hours=6):%Y%m%d}"
    try:
        avisar("começou", f"Vou consultar a ESPN por {minutos:.0f} minutos. Se ela bloquear, você recebe outro e-mail na hora; o resultado final também chega aqui.")
    except Exception as e:
        print(f"aviso: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
    fim, ult, erros, tempos = time.monotonic() + minutos * 60, -1e9, {}, []
    while time.monotonic() < fim:
        volta = time.monotonic()
        try:
            alvo = (jogos("basketball/nba", dia) + jogos("soccer/eng.1", dia))[:6]
        except Exception as e:
            erros[type(e).__name__] = erros.get(type(e).__name__, 0) + 1
            alvo = []
        for liga, i in alvo:
            t = time.monotonic()
            try:
                espn._COPIA.pop(f"{API}{liga}/summary?event={i}", None)  # jogo encerrado também é relido: o que se mede é a recusa
                analista._get(f"{API}{liga}/summary?event={i}")
                tempos.append(time.monotonic() - t)
            except Exception as e:
                erros[type(e).__name__] = erros.get(type(e).__name__, 0) + 1
        espn.medir()
        try:
            espn.avisar(avisar)
        except Exception as e:
            print(f"aviso: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
        if time.monotonic() - ult >= 300:
            ult = time.monotonic()
            print(f"{datetime.now(coletor.TZ_BR):%H:%M} parcial: {json.dumps(espn._contas(), ensure_ascii=False)}", flush=True)
        time.sleep(max(1, 25 - (time.monotonic() - volta)))
    tempos.sort()
    print(f"FINAL {datetime.now(coletor.TZ_BR):%H:%M}: {json.dumps(espn._contas(), ensure_ascii=False)} | erros {erros} | "
          f"resposta mediana {tempos[len(tempos) // 2] if tempos else 0:.2f} s, pior {tempos[-1] if tempos else 0:.2f} s", flush=True)
    c = espn._contas()
    try:
        avisar("terminou", f"{c['ok']} consultas aceitas, {c['recusas']} recusadas, {c.get('bloqueios', 0)} bloqueio(s), {c.get('min_bloqueio', 0):.0f} min bloqueada.")
    except Exception as e:
        print(f"aviso: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 30)
