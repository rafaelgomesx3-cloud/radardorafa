"""TESTE SILENCIOSO (pedido do usuário, 29/12/2026: "the odds api pode dar suporte nos cantos limites com a técnica do gatilho, quando você estiver com dúvida", em
jogo dentro do método): a The Odds API traz a linha do canto limite do FIM DO JOGO ao vivo? Em 28/12, num jogo, veio vazia. Só anota, sempre DEPOIS do envio: não
atrasa, não segura e não muda alerta nenhum. Só com a odd estimada (canto_limite.odd_agora). 1º tempo: ela não tem esse mercado.
Custo: a lista de jogos é grátis e já diz o saldo; a resposta vazia também; com preço, 1 crédito. Teto do teste e reserva da NBA sempre valem.
Resumo: python canto_confere.py"""
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "dados" / "canto_confere.json"
MERCADO, ESPERA = "alternate_totals_corners", 8


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _pegar(caminho, **p):
    """(dados, créditos que restam)"""
    import bot
    import fontes
    import nba_pre
    url = f"{bot.API}{caminho}?{urllib.parse.urlencode({'apiKey': nba_pre._chave(), **p})}"
    antes, fontes.ODDS_API[0] = fontes.ODDS_API[0], True
    try:
        fontes.cortar(url)
        with urllib.request.urlopen(url, timeout=ESPERA) as r:
            resta = r.headers.get("x-requests-remaining")
            return json.loads(r.read().decode("utf-8")), int(float(resta)) if resta else None
    finally:
        fontes.ODDS_API[0] = antes


def linhas(d, linha, agora):
    """{casa: [odd do Over nesta linha ou None, idade em s]} de quem tem escanteios."""
    out = {}
    for b in d.get("bookmakers") or []:
        for m in b.get("markets") or []:
            if m.get("key") == MERCADO:
                odd = next((o["price"] for o in m.get("outcomes") or [] if o.get("name") == "Over" and o.get("point") == linha), None)
                hora = m.get("last_update") or b.get("last_update")
                out[b["key"]] = [odd, round((agora - datetime.fromisoformat(hora.replace("Z", "+00:00"))).total_seconds()) if hora else None]
    return out


def conferir(cfg, cantos):
    """`cantos`: linhas da planilha dos alertas de canto limite desta volta, já enviados. Devolve quantos jogos anotou."""
    alvo = [p for p in cantos if p.get("odd_origem") and p.get("mercado") == "escanteios"] if cfg.get("canto_confere", False) else []
    if not alvo:
        return 0
    import analista
    import el_vivo
    import nba_creditos
    import nba_pre
    feitas, n = ler(), 0
    for p in alvo:
        if not nba_pre._chave() or sum(x.get("gasto") or 0 for x in feitas) >= cfg.get("canto_confere_creditos", 10) or any(x["evento_id"] == p["evento_id"] for x in feitas):
            continue
        agora = datetime.now(timezone.utc)
        reg = {"hora": agora.isoformat(timespec="seconds"), "evento_id": p["evento_id"], "jogo": p["jogo"], "liga": p["liga"], "minuto": p["minuto"], "selecao": p["selecao"],
               "odd": p["odd"], "odd_origem": p["odd_origem"], "odd_lida": p.get("odd_lida"), "gasto": 0}
        try:
            jogos, resta = _pegar(f"/sports/{p['sport_key']}/events")
            j = next((j for j in jogos if analista.casar(p["casa_time"], [j["home_team"]], .6) and analista.casar(p["fora_time"], [j["away_team"]], .6)), None)
            if j is None:
                reg["fim"] = "jogo fora da lista"
            elif resta is None or resta <= el_vivo.RESERVA + nba_creditos.guardar():
                print(f"canto, conferência: sem consulta, saldo {resta} é a reserva da NBA", flush=True)
                continue
            else:
                d, depois = _pegar(f"/sports/{p['sport_key']}/events/{j['id']}/odds", markets=MERCADO, oddsFormat="decimal", bookmakers=",".join([*list(nba_pre.CASAS)[:9], "pinnacle"]))
                casas = linhas(d, float(p["selecao"].split()[1]), agora)
                reg.update(casas=casas, fim="com a linha" if any(o for o, _ in casas.values()) else "outra linha" if casas else "vazia")
                reg["gasto"] = max(0, resta - depois) if depois is not None else 1
        except Exception as ex:                      # sem a mensagem: ela pode trazer o endereço com a chave
            reg["fim"] = f"falha: {type(ex).__name__} {getattr(ex, 'code', '')}".strip()
        feitas.append(reg)
        n += 1
        print(f"canto, conferência na The Odds API: {reg['fim']} | {reg['gasto']} crédito(s)", flush=True)
    if n:
        ARQ.write_text(json.dumps(feitas, ensure_ascii=False, indent=1), encoding="utf-8")
    return n


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    from collections import Counter
    x = ler()
    print(len(x), "jogos |", dict(Counter(r["fim"] for r in x)), "| créditos", sum(r["gasto"] for r in x))
    for r in x:
        print(r["hora"][:16], r["jogo"], f"{r['minuto']}'", r["selecao"], "alerta", r["odd"], r["odd_origem"], "| lida", r["odd_lida"], "|", r.get("casas") or r["fim"])
