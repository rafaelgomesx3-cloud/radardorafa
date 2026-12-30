"""Conferência automática da volta (30/12/2026): os robôs só voltam da pausa se as fontes novas responderem de verdade.

Obrigatórias: modelo novo ligado, API-Football e balldontlie (plano pago, jogos, odds). As outras são anotadas e não seguram a volta.
O que já passou não é repetido, para não gastar crédito. Resultado em dados/volta.json (pausa.liberada lê) e por e-mail ao dono: quando passa e
quando o motivo da espera muda. Uso: python volta.py [--liberar]   (--liberar = o dono mandou voltar assim mesmo)"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pausa

MINIMO_FUTEBOL = 7000                 # pedidos por dia do plano Pro (7.500), com folga


class Falhou(Exception):
    pass


def exigir(cond, motivo):
    if not cond:
        raise Falhou(motivo)


def modelo():
    import coletor
    import espn
    exigir(coletor._novas() and espn.desligada(), "o modelo novo não está ligado no config")
    import fontes
    return "ligado: só API-Football e balldontlie, e o OddsPapi no pré-jogo da NBA" if fontes.SO_PAGAS[0] else "ligado: nada vai para Unibet, Pinnacle ou ESPN"


def api_football():
    import api_futebol
    import fontes
    exigir(api_futebol.chave(), "sem a chave")
    d = api_futebol._uma("status", True, {})
    exigir(d and isinstance(d.get("response"), dict), "a conta não respondeu")
    r = d["response"]
    plano, lim, usadas = r["subscription"], int(r["requests"]["limit_day"]), r["requests"]["current"]
    exigir(plano.get("active") and lim >= MINIMO_FUTEBOL, f"plano {plano.get('plan')} com {lim} pedidos por dia; o Pro ainda não está ativo")
    fs = [f for x in fontes._dias(0, 1) for f in fontes.agenda(x)]
    prox = sorted({fontes.ponte.LIGAS[f["league"]["id"]] for f in fs if fontes._inicio(f) > fontes._agora()})
    com = 0
    for sk in prox[:4]:
        com = sum(bool(p and casas) for p, casas in fontes._pre(sk).values())
        if com:
            break
    exigir(com or not prox, f"{len(prox)} liga(s) com jogo, mas sem odds da Pinnacle e das casas")
    vivo = api_futebol.pegar("odds/live", True)
    exigir(vivo is not None, "as odds ao vivo não responderam")
    return f"plano {plano.get('plan')}, {usadas} de {lim} pedidos usados hoje; {len(fs)} jogo(s) nosso(s) hoje e amanhã, {com} com odds; ao vivo respondeu ({len(vivo)} jogo(s) agora)"


def balldontlie_():
    import balldontlie as b
    exigir(b._chave(), "sem a chave")
    b.ESPERA[0] = True
    agora = datetime.now(timezone.utc)
    js = b.tudo(f"/v1/games?start_date={agora - timedelta(days=2):%Y-%m-%d}&end_date={agora + timedelta(days=1):%Y-%m-%d}")
    exigir(js, f"os jogos não responderam ({b._EST['motivo'] or 'lista vazia'})")
    fim = [j for j in js if b._fim(j) and b._lado(j, "home")]
    exigir(fim, "nenhum placar por quarto dos últimos jogos")
    import fontes
    if fontes.NBA_CREDITOS[0]:        # só o placar é obrigatório; as odds vêm dos créditos grátis
        les = b.tudo("/v1/player_injuries")
        return f"{len(fim)} placar(es) por quarto; " + (f"{len(les)} desfalque(s) na liga" if les else "SEM desfalques neste plano")
    les = b.tudo("/v1/player_injuries")
    exigir(les, f"os desfalques não responderam ({b._EST['motivo'] or 'lista vazia'}); o plano GOAT ainda não está ativo")
    prox = sorted((j for j in js if not b._fim(j)), key=lambda j: j.get("datetime") or "")
    casas, com = set(), None
    for j in prox[:3]:
        o = b.tudo(f"/v2/odds?game_ids[]={j['id']}")
        exigir(o is not None, f"as odds não responderam ({b._EST['motivo']}); o plano GOAT ainda não está ativo")
        casas |= {x.get("vendor") for x in o}
        com = o or com
    exigir(com or not prox, "nenhum dos próximos jogos tem odds")
    exigir("betrivers" in casas or not prox, f"as odds vieram sem a BetRivers, que é a casa usada no alerta ({', '.join(sorted(map(str, casas)))})")
    return f"{len(fim)} placar(es) por quarto, {len(les)} desfalque(s) na liga, odds de {len(casas)} casa(s) com a BetRivers" if prox else f"{len(fim)} placar(es) por quarto, {len(les)} desfalque(s); sem jogo próximo para ver odds"


def pre_nba():
    import bot
    import cobertura
    import nba_pre
    js = nba_pre.agenda("basketball_nba")
    exigir(js, "sem jogo da NBA na agenda")
    exigir(nba_pre._AGENDA["basketball_nba"][2] >= nba_pre.CUSTO, "sem créditos na The Odds API")
    try:
        r, resta, _ = bot._get("/sports/basketball_nba/odds", {"apiKey": nba_pre._chave(), "bookmakers": ",".join(["pinnacle", *nba_pre.CASAS]), "markets": nba_pre.MERCADOS, "oddsFormat": "decimal"})
    except Exception as e:            # sem a mensagem: ela pode trazer o endereço com a chave
        raise Falhou(f"{type(e).__name__} {getattr(e, 'code', '')}") from None
    agora = datetime.now(timezone.utc)
    pin, casas = cobertura.converter(r, agora), [n for k, n in nba_pre.CASAS.items() if cobertura.converter(r, agora, casa=k)]
    exigir(pin and casas, f"{len(pin)} jogo(s) com a Pinnacle, {len(casas)} casa(s) com preço novo")
    return f"{len(pin)} jogo(s) com a Pinnacle; casas: {', '.join(casas)}; restam {resta} créditos"


def oddspapi_():
    import oddspapi
    oddspapi.LIBERADO[0] = True
    s = next((x for x in (oddspapi._get("account") or {}).get("subscriptions") or [] if x.get("is_active")), None)
    oddspapi.LIBERADO[0] = False
    exigir(s, "a conta não respondeu")
    return f"restam {int(s.get('request_limit') or 0) - int(s.get('request_count') or 0)} consultas no mês"


def relatorio_nba():
    import lesoes_nba as l
    r = l.relatorio()
    if not r:                         # de madrugada pode não haver um de agora: o de ontem às 17h prova a leitura
        ontem = l.nova_york(datetime.now(timezone.utc)) - timedelta(days=1)
        r = l.ler(l._texto(l._baixar(l.URL.format(f"{ontem:%Y-%m-%d}_05_00PM"))))
    n = sum(len(v or []) for v in r.values())
    exigir(n, "o relatório veio sem jogadores")
    return f"{len(r)} times e {n} jogadores lidos"


def euroliga():
    import analista
    import el_vivo
    js = [g for g in analista._euroleague_jogos() if g.get("played")]
    exigir(js, "sem jogos encerrados na agenda")
    g = max(js, key=lambda g: g.get("utcDate") or g["date"])
    h = json.loads(analista._get(f"https://live.euroleague.net/api/Header?gamecode={g['gameCode']}&seasoncode=E{g['season']['year']}"))
    p = el_vivo.placar(h)
    exigir(p, "o relógio do jogo não foi entendido")
    lido = f"placar do último jogo lido ({p[1]:g} x {p[2]:g})"
    import bot
    import fontes
    import nba_pre
    if not fontes.EL_CREDITOS[0]:
        return lido
    fontes.ODDS_API[0] = True
    try:
        _, resta, _ = bot._get("/sports", {"apiKey": nba_pre._chave()})   # não gasta crédito
    except Exception as e:            # sem a mensagem: ela pode trazer o endereço com a chave
        raise Falhou(f"{lido}, mas a The Odds API falhou: {type(e).__name__} {getattr(e, 'code', '')}") from None
    finally:
        fontes.ODDS_API[0] = False
    return f"{lido}; restam {resta} créditos da The Odds API"


ITENS = [("Modelo novo", modelo, True), ("API-Football", api_football, True), ("balldontlie", balldontlie_, True), ("Pré-jogo da NBA (The Odds API)", pre_nba, False),
         ("OddsPapi", oddspapi_, False), ("Relatório de desfalques da NBA", relatorio_nba, False), ("EuroLeague", euroliga, False)]


def _itens():
    """Com "so_fontes_pagas", só as fontes pagas são conferidas."""
    import fontes
    return [x for x in ITENS if x[2] or not fontes.SO_PAGAS[0] or x[0] == "OddsPapi" and fontes.PRE_NBA[0] and os.environ.get("ODDSPAPI_KEY") or x[0] == "EuroLeague" and fontes.EL_CREDITOS[0]]


def conferir(antes, itens=None):
    """{nome: {"ok", "texto"}}. O que passou nesta pausa vale; o resto é tentado de novo."""
    out = {}
    for nome, f, _ in itens or _itens():
        velho = (antes or {}).get(nome)
        if velho and velho["ok"] and f is not modelo:
            out[nome] = velho
            continue
        try:
            out[nome] = {"ok": True, "texto": f()}
        except Falhou as e:
            out[nome] = {"ok": False, "texto": str(e)}
        except Exception as e:
            out[nome] = {"ok": False, "texto": f"erro {type(e).__name__}"}  # a mensagem pode trazer endereço com chave
        print(f"{'ok    ' if out[nome]['ok'] else 'FALHOU'} {nome}: {out[nome]['texto']}", flush=True)
    return out


def so_com_ordem(fim, agora):
    """Pausa sem hora marcada (fim a mais de 1 dia): a conferência só informa; quem volta é o dono, mudando o "fim" no config."""
    return fim - agora > timedelta(days=1)


def carta(res, passou, fim, itens=None):
    linhas = [f"{'OK' if res[n]['ok'] else 'FALHOU'} - {n}: {res[n]['texto']}." for n, _, _ in itens or _itens()]
    if passou and so_com_ordem(fim, datetime.now(timezone.utc)):
        return "Fontes novas aprovadas: o radar segue em pausa e espera a sua ordem", " ".join(linhas)
    if passou:
        quando = f"às {fim.astimezone(timezone(timedelta(hours=-3))):%Hh%M}" if datetime.now(timezone.utc) < fim else "agora"
        return f"Conferência aprovada: o radar volta {quando}", " ".join(linhas)
    return "O radar segue em pausa: a conferência não passou", " ".join(linhas) + " Tento de novo sozinho a cada 30 minutos, mais ou menos."


def _sh(*a):
    return subprocess.run(a, cwd=pausa.RAIZ, capture_output=True, text=True, timeout=60)


def religar(sh=_sh):
    """Pede a base de stats e o monitor. O monitor espera a hora da volta sozinho (pausa.py no workflow); se já há um esperando, não pede outro."""
    sh("gh", "workflow", "run", "base_stats.yml", "-f", "agora=true")
    r = sh("gh", "run", "list", "--workflow", "aovivo.yml", "-L", "10", "--json", "status", "-q", ".[].status")
    if r.returncode == 0 and any(x in ("in_progress", "queued", "pending", "waiting", "requested") for x in r.stdout.split()):
        return False
    return sh("gh", "workflow", "run", "aovivo.yml").returncode == 0


def main(agora=None):
    p, agora = pausa.periodo(), agora or datetime.now(timezone.utc)
    if not p or agora < p[0] or pausa._config().get("fontes_diretas", True) is not False:
        return print("sem pausa em vigor no modelo novo: nada a conferir")
    try:
        d = json.loads(pausa.VOLTA.read_text(encoding="utf-8"))
        d = d if datetime.fromisoformat(d["em"]) >= p[0] else {}
    except (OSError, ValueError, KeyError):
        d = {}
    if d.get("ok"):
        return print("conferência já aprovada nesta pausa")
    import aviso_dono
    import bot
    import fontes
    bot.carregar_config()
    res = conferir(d.get("itens"))
    solto = "balldontlie" if fontes.BASQ_ATUAL[0] else None   # com o basquete no modelo atual ela só alimenta o modelo que anota: não segura a volta
    passou = "--liberar" in sys.argv or all(res[n]["ok"] for n, _, obrig in _itens() if obrig and n != solto)
    falhas = sorted(n for n in res if not res[n]["ok"])
    novo = {"ok": passou, "em": agora.isoformat(timespec="seconds"), "itens": res, "avisado": d.get("avisado")}
    marca = "ok" if passou else "|".join(falhas)
    if marca != d.get("avisado"):
        try:
            aviso_dono.enviar(*carta(res, passou, p[1]))
            novo["avisado"] = marca
        except Exception as e:        # sem e-mail a volta não trava: fica no log e a próxima tentativa avisa
            print(f"e-mail: {type(e).__name__}", flush=True)
    pausa.VOLTA.write_text(json.dumps(novo, ensure_ascii=False, indent=1), encoding="utf-8")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"passou={'true' if passou and not so_com_ordem(p[1], agora) else 'false'}\n")
    print(("FONTES APROVADAS, ESPERANDO A ORDEM DO DONO" if so_com_ordem(p[1], agora) else "VOLTA LIBERADA") if passou else f"SEGUE EM PAUSA: {', '.join(falhas)}", flush=True)


if __name__ == "__main__":
    if "--religar" in sys.argv:
        time.sleep(5)                 # o resultado acabou de ser gravado no GitHub
        print("monitor pedido" if religar() else "monitor já estava esperando (ou o pedido falhou)")
    else:
        main()
