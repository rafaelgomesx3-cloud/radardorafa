"""Varredura do pré-jogo com a cota do OddsPapi (pedido do usuário em 24/12/2026: "gasta tudo; se sobrar em um dia, gasta no seguinte").

A cada 30 min (varredura.yml) compara o preço de AGORA da Pinnacle (OddsPapi) com o da Unibet nos jogos das próximas horas e anota
as odds com valor, dizendo se já estavam na planilha: mede o que o radar deixa passar entre uma busca e outra. SÓ ANOTA
(dados/varredura.json): sem alerta, fora da planilha e do lucro. Não consulta a Pinnacle direto.
Desde 26/12/2026, valor novo que o radar não tem pede na hora uma revisão completa do bot (pedir_revisao): quem decide a aposta é o
bot, com os mesmos critérios, limites e IA. Desligar: "revisao_imediata": false.
A cota que resta é dividida pelas varreduras que faltam até zerar (dia 1º, 00:00 UTC): o que uma não usa passa às seguintes."""
import json
import math
import random
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor
import oddspapi

ARQ = Path(__file__).resolve().parent / "dados" / "varredura.json"  # {"nomes": {...}, "nomes_ate": {...}, "odds": [...]}
HORAS_UTC = range(11, 24)  # 08:00 às 20:59 de Brasília, 2 por hora; igual ao cron do varredura.yml
JANELA_H = 14              # jogos que começam em até 14 h
FOLGA = 0.7                # o GitHub pula horários do cron: gasta um pouco adiantado para não sobrar no fim do mês
RESERVA_DIA = 14           # por dia que falta, para o preço de agora nas buscas (oddspapi.Fresco); no máximo 60% da parte do dia
_ini = oddspapi._ini
z = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _gravar(d):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def ler():
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"nomes": {}, "nomes_ate": {}, "odds": []}


def cota():
    s = next((x for x in (oddspapi._get("account") or {}).get("subscriptions") or [] if x.get("is_active")), {})  # não é cobrada
    return max(0, int(s.get("request_limit") or 0) - int(s.get("request_count") or 0))


def faltam(agora):
    """(varreduras até a cota zerar, contando esta; dias que faltam depois de hoje)."""
    a = agora.astimezone(timezone.utc)
    fim = (a.replace(day=28) + timedelta(days=4)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    dias = (fim.date() - a.date()).days - 1
    hoje = sum(1 for h in HORAS_UTC for m in (0, 30) if (h, m) > (a.hour, a.minute))
    return 1 + hoje + dias * len(HORAS_UTC) * 2, dias


def peso(t, inicios):
    """Quanto vale varrer em t: cresce com os jogos que começam nas 4 h seguintes, quando a odd mais anda e ainda dá para entrar."""
    return 0.25 + min(12, sum(t < i <= t + timedelta(hours=4) for i in inicios)) ** 0.5


def parte(resta, agora, sorte=random.random, inicios=()):
    """Consultas desta varredura. A parte do dia vai mais para os horários com jogo perto (inicios); sem agenda, igual para todos.
    Menos de uma por vez (mês com pouca cota): sorteia, e no fim do mês a conta fecha."""
    n, dias = faltam(agora)
    hoje, a = n - dias * len(HORAS_UTC) * 2, agora.astimezone(timezone.utc)
    livre = max(0, resta - min(RESERVA_DIA, int(0.6 * resta / (dias + 1))) * dias)
    outras = [a.replace(hour=h, minute=m, second=0, microsecond=0) for h in HORAS_UTC for m in (0, 30) if (h, m) > (a.hour, a.minute)]
    meu = peso(a, inicios)
    x = livre * hoje / n * meu / (meu + sum(peso(t, inicios) for t in outras)) / FOLGA
    return min(resta, math.floor(x) + (sorte() < x % 1))


def _nomes(d, esporte, agora):
    """Nomes dos times por jogo (as odds vêm sem nome): 1 consulta por esporte a cada ~20 h. Devolve quantas gastou."""
    k = str(esporte)
    if d["nomes_ate"].get(k, "") >= z(agora + timedelta(hours=JANELA_H)):
        return 0
    r = oddspapi._get("fixtures", sportId=esporte, statusId=0, hasOdds="true", **{"from": z(agora), "to": z(agora + timedelta(hours=36))})
    time.sleep(0.6)
    if isinstance(r, list):
        ids = set(oddspapi.IDS.values())
        d["nomes"] = {f: n for f, n in d["nomes"].items() if _ini(n[2]) > agora}
        d["nomes"].update({j["fixtureId"]: [j["participant1Name"], j["participant2Name"], j["startTime"], j["tournamentId"]] for j in r
                           if j.get("tournamentId") in ids and j.get("participant1Name") and j.get("participant2Name")})
        d["nomes_ate"][k] = z(agora + timedelta(hours=36))
    return 1


def selecoes(casa, fora, of, basquete):
    """(mercado, seleção, odd) da Unibet, com os mesmos nomes da planilha. Futebol: só linhas terminadas em ,5 (sem devolução)."""
    ok = lambda l: basquete or l % 1 == 0.5
    for m in ("h2h",) if basquete else ("h2h", "h2h_1t"):
        yield from ((m, s, o) for s, o in of[m].items())
    for m in ("totals",) if basquete else ("totals", "escanteios"):
        yield from ((m, f"{s} {l:g}", o) for l, x in of[m].items() if ok(l) and len(x) == 2 for s, o in x.items())
    for m in ("spreads",) if basquete else ("spreads", "spreads_1t"):
        yield from ((m, f"{casa if s == 'home' else fora} {(l if s == 'home' else -l) + 0.0:+g}", o) for l, x in of[m].items() if ok(l) and len(x) == 2
                    for s, o in x.items() if basquete or (l if s == "home" else -l) != -0.5)  # -0,5 = vencer, já está no 1x2
    per = {0: "pontos_time", 1: "pontos_1t", 3: "pontos_q1", 4: "pontos_q2", 5: "pontos_q3", 6: "pontos_q4"} if basquete else {0: "gols_time", 1: "gols_1t"}
    for (p, lado), linhas in of["parciais"].items():
        m = per.get(p)
        m = m + "_time" if m and basquete and lado and p else m
        if m in coletor.MERCADOS_FECH:
            time_ = {"home": casa + " ", "away": fora + " "}.get(lado, "")
            yield from ((m, f"{time_}{s} {l:g}", o) for l, x in linhas.items() if ok(l) and len(x) == 2 for s, o in x.items())


def varrer(cfg, plan, agora=None, sorte=random.random, janela=JANELA_H):
    """Devolve o texto do log. plan: planilha pré-jogo, para saber o que o radar já tinha."""
    from analista import casar
    agora = agora or datetime.now(timezone.utc)
    d, resta = ler(), cota()
    pode = parte(resta, agora, sorte, [_ini(n[2]) for n in d["nomes"].values()])
    if not pode:
        return f"não é a vez de gastar; restam {resta} no mês"
    gastas = sum(_nomes(d, e, agora) for e in (10, 11))
    _gravar(d)
    fim = agora + timedelta(hours=janela)
    prox = {}  # campeonato -> início do próximo jogo
    for n in d["nomes"].values():
        if agora < _ini(n[2]) <= fim:
            prox[n[3]] = min(prox.get(n[3], n[2]), n[2])
    chave_de = {i: k for k, i in oddspapi.IDS.items()}
    ligas = sorted(prox, key=prox.get)
    por_chave = {(o["evento_id"], o["mercado"], o["selecao"]): o for o in d["odds"]}
    ja = {(p["evento_id"], p["mercado"], p["selecao"]) for p in plan}
    config = {l[3]: l for l in coletor.LIGAS + coletor.LIGAS_BASQ}
    lidos = novas = vistas = comparadas = 0
    for i in range(0, len(ligas), 5):
        if pode <= 0:
            break
        pode, gastas = pode - 1, gastas + 1
        # Unibet primeiro e Pinnacle logo depois: a diferença entre as duas leituras fica em segundos
        uni, achados = [], []
        for tid in ligas[i:i + 5]:
            nome, _, kpath, sk, _ = config[chave_de[tid]]
            try:
                evs = [e for e in coletor.kambi_eventos(kpath) if agora < _ini(e["start"]) <= fim]
            except Exception as e:
                print(f"Unibet {nome}: {type(e).__name__} {getattr(e, 'code', '')}", flush=True)
                continue
            achados += [(tid, nome, sk, e) for e in evs]
        for n, (tid, nome, sk, e) in enumerate(achados):
            try:
                if not coletor._no_lote(e["id"]):
                    coletor.adiantar_odds(cfg, (x[3] for x in achados[n:]))
                uni.append((tid, nome, sk, e, coletor.kambi_ofertas(e)))
                time.sleep(0.1)
            except Exception:
                continue
        r = oddspapi._get("odds-by-tournaments", tournamentIds=",".join(map(str, ligas[i:i + 5])), bookmaker="pinnacle")
        time.sleep(0.6)
        if not isinstance(r, list):
            break
        pin = oddspapi.converter(r, por_fixture=True)
        for tid, nome, sk, e, of in uni:
            casa, fora = e["homeName"], e["awayName"]
            f = next((f for f, n in d["nomes"].items() if n[3] == tid and f in pin and abs((_ini(n[2]) - _ini(e["start"])).total_seconds()) <= 3 * 3600
                      and casar(casa, [n[0]], 0.6) and casar(fora, [n[1]], 0.6)), None)
            if not f:
                continue
            lidos += 1
            base = {"evento_id": f"k{e['id']}", "sport_key": sk, "esporte": "Basquete" if tid in (132, 138) else "Futebol", "liga": nome,
                    "jogo": f"{casa} x {fora}", "casa_time": casa, "fora_time": fora, "inicio": z(_ini(e["start"]))}
            for merc, sel, odd in selecoes(casa, fora, of, base["esporte"] == "Basquete"):
                k = (base["evento_id"], merc, sel)
                try:
                    pr = coletor.prob_fechamento({**base, "mercado": merc, "selecao": sel}, pin[f])
                except Exception:
                    pr = None
                if not pr:
                    continue
                comparadas += 1
                ev, o = pr * odd - 1, por_chave.get(k)
                if o:  # já anotada: guarda como o valor andou até o jogo
                    if o.get("ev_ultima", o["ev"]) < cfg["ev_minimo"] <= ev:
                        o.pop("revisao", None)  # o valor tinha sumido e voltou: pode pedir outra revisão
                    o.update(vezes=o["vezes"] + 1, ultima=agora.isoformat(timespec="seconds"), odd_ultima=odd, ev_ultima=round(ev, 4), clv=round(o["odd"] * pr - 1, 4))
                    vistas += 1
                elif cfg["odd_minima"] <= odd <= cfg["odd_maxima"] and cfg["ev_minimo"] <= ev <= cfg.get("ev_maximo", 0.15):
                    por_chave[k] = {**base, "mercado": merc, "selecao": sel, "casa": "Unibet (Kambi)", "odd": odd, "odd_justa": round(1 / pr, 3), "ev": round(ev, 4),
                                    "stake": cfg.get("unidade", 100), "detectada": agora.isoformat(timespec="seconds"), "na_planilha": k in ja, "vezes": 1,
                                    "placar": "", "resultado": "pendente", "lucro": 0, "lucro_unidade": 0}
                    d["odds"].append(por_chave[k])
                    novas += 1
        _gravar(d)
    return f"{gastas} consulta(s), {lidos} jogo(s) de {len(ligas)} liga(s), {comparadas} odd(s) comparada(s), {novas} nova(s) com valor, {vistas} revista(s); restavam {resta} no mês, faltam {faltam(agora)[0] - 1} varreduras"


def para_revisar(cfg, plan, agora):
    """Odds com valor NESTA varredura que o radar não tem e ainda não pediram revisão. Fora: jogo além do dia do bot (ele não olharia)
    e odd alta com EV abaixo do que o bot exige."""
    import bot
    em, fim, d = agora.isoformat(timespec="seconds"), bot.fim_do_dia(cfg, agora), ler()
    ja = {(p["evento_id"], p["mercado"], p["selecao"]) for p in plan}

    def serve(o):
        vista = o.get("ultima") or o["detectada"]
        odd, ev = (o["odd_ultima"], o["ev_ultima"]) if o.get("ultima") else (o["odd"], o["ev"])
        minimo = cfg.get("odd_alta_ev_pre", 0.04) if odd >= cfg.get("odd_teto", 2.3) else cfg["ev_minimo"]
        return (vista == em and not o.get("revisao") and agora < _ini(o["inicio"]) <= fim and (o["evento_id"], o["mercado"], o["selecao"]) not in ja
                and cfg["odd_minima"] <= odd <= cfg["odd_maxima"] and minimo <= ev <= cfg.get("ev_maximo", 0.15))
    return d, [o for o in d["odds"] if serve(o)]


def _sh(*a):
    return subprocess.run(a, cwd=Path(__file__).parent, capture_output=True, text=True, timeout=60)


def pedir_revisao(cfg, plan, agora, sh=_sh, espera=time.sleep):
    """Pede ao bot uma revisão agora, só dos jogos que mostraram valor (revisao_so_do_jogo; desligada = todos). O GitHub guarda 1 rodada na fila e pedir outra cancelaria a que espera (pode ser a da
    escalação): espera a fila esvaziar; se quem espera já é uma busca ou revisão de todos os jogos, ela mesma vai olhar essas odds."""
    import relogio
    so = cfg.get("revisao_so_do_jogo", True)
    if not cfg.get("revisao_imediata", True):
        return "desligada"
    d, odds = para_revisar(cfg, plan, agora)
    if not odds:
        return "nada novo para o radar olhar"
    txt = f"{len(odds)} odd(s) em {len({o['evento_id'] for o in odds})} jogo(s)"
    for _ in range(18):  # até ~3 min
        lista = relogio.rodadas("bot.yml", sh)
        fila = [x for x in lista or [] if x["status"] in relogio.NA_FILA]
        if any(x["displayTitle"].startswith(("Relógio", "Agendada") if so else ("Relógio", "Agendada", "Revisão")) for x in fila):
            como = "a rodada que está na fila já vai olhar"
            break
        if lista is not None and not fila:
            r = sh("gh", "workflow", "run", "bot.yml", "-f", "imediata=true",
                   *(("-f", "jogos=" + ",".join(sorted({f"{o['evento_id']}:{o['sport_key']}" for o in odds}))) if so else ()))
            if r.returncode:
                return f"{txt}; pedido recusado: {r.stderr.strip()[:200]}"
            como = "pedida"
            break
        espera(10)
    else:
        return f"{txt}; fila do bot ocupada, tenta na próxima varredura"
    for o in odds:
        o["revisao"] = agora.isoformat(timespec="seconds")
    _gravar(d)
    return f"{txt}; {como}"


def dar_resultado(odds, agora):
    """Preenche pela ESPN (grátis) o resultado das odds anotadas. Devolve quantas."""
    import analista
    import bot
    import espn
    feitas = 0
    for o in odds:
        if o["resultado"] != "pendente" or agora < _ini(o["inicio"]) + timedelta(hours=2):
            continue
        try:
            r = analista.resultado_espn(o)
        except Exception:
            r = None
        if r:
            o["placar"], o["resultado"] = r
            o["lucro_unidade"] = bot.lucro_un(o["odd"], r[1])
            o["lucro"] = round(o["stake"] * o["lucro_unidade"], 2)
        elif agora > _ini(o["inicio"]) + timedelta(days=3) and not espn.falhando():
            o["resultado"] = "sem placar"
        else:
            continue
        feitas += 1
    return feitas


def liquidar(plan, agora=None):
    """Resultado e se a aposta entrou na planilha depois."""
    d, agora, feitas = ler(), agora or datetime.now(timezone.utc), 0
    ja = {(p["evento_id"], p["mercado"], p["selecao"]) for p in plan}
    for o in d["odds"]:
        if not o["na_planilha"] and not o.get("entrou_depois") and (o["evento_id"], o["mercado"], o["selecao"]) in ja:
            o["entrou_depois"] = True
            feitas += 1
    feitas += dar_resultado(d["odds"], agora)
    if feitas:
        _gravar(d)
    return feitas


def resumo():
    """Linhas do relatório local. Várias odds do mesmo jogo ganham e perdem juntas: olhar também o número de jogos."""
    import relatorio
    odds = ler()["odds"]
    out = [("", False), (f"VARREDURA DO PRÉ-JOGO com o preço de agora da Pinnacle ({len(odds)} odds com valor; não apostadas, 1 unidade cada):", True)]
    fora = [o for o in odds if not o["na_planilha"] and not o.get("entrou_depois")]
    for rot, q in (("o radar já tinha", [o for o in odds if o["na_planilha"]]), ("o radar pegou depois", [o for o in odds if o.get("entrou_depois")]),
                   ("o radar NÃO pegou", fora), ("  futebol", [o for o in fora if o["esporte"] == "Futebol"]), ("  basquete", [o for o in fora if o["esporte"] == "Basquete"]),
                   ("  vistas 2 vezes ou mais", [o for o in fora if o["vezes"] > 1]),
                   ("pediu revisão imediata e ENTROU", [o for o in odds if o.get("revisao") and o.get("entrou_depois")]),
                   ("pediu revisão imediata e não entrou", [o for o in fora if o.get("revisao")])):
        out.append((f"  {rot} ({len(q)} em {len({o['evento_id'] for o in q})} jogo(s)): {relatorio.resumo(q, 100)} | {relatorio.clv(q)}", False))
    return out


def repetir(resta, agora):
    """No dia em que a cota zera, com poucas ligas em jogo, uma consulta por varredura não gasta tudo: repete se sobraria."""
    n, dias = faltam(agora)
    return dias == 0 and agora.astimezone(timezone.utc).hour in HORAS_UTC and resta > (n - 1) * 1.5


def main():
    import os

    import bot
    cfg, agora = bot.carregar_config(), datetime.now(timezone.utc)
    p = cfg.get("pausa") or {}
    if "--manual" not in sys.argv and p and _ini(p["inicio"]) <= agora < _ini(p["fim"]):
        print("Varredura: pausa programada")
        return
    if not cfg.get("oddspapi_varredura") or not os.environ.get("ODDSPAPI_KEY", "").strip():
        print("Varredura: desligada")
        return
    plan, coletor.PRE[0] = bot.ler_planilha(), True
    parada = lambda: (p := coletor.pausa_unibet()) and not p.get("so_pacote")
    for volta in range(3):
        if parada():
            print("Varredura: Unibet pausada até o dono decidir, nada consultado", flush=True)
            break
        print(f"Varredura (OddsPapi): {varrer(cfg, plan, agora, janela=24 if '--manual' in sys.argv else JANELA_H)}", flush=True)
        try:
            print(f"Revisão imediata: {pedir_revisao(cfg, plan, agora)}", flush=True)
        except Exception as e:
            print(f"ERRO revisão imediata: {type(e).__name__} {e}", flush=True)
        if volta == 2 or "--manual" in sys.argv or not repetir(cota(), datetime.now(timezone.utc)):
            break
        time.sleep(240)  # último dia do mês com cota de sobra: olha de novo em 4 min
        agora = datetime.now(timezone.utc)
    print(f"Varredura: {liquidar(plan)} anotação(ões) atualizada(s)", flush=True)
    try:  # as consultas da varredura entram na conta do dia (antes de 27/12/2026 ficavam de fora)
        coletor.guardar_saude(coletor.SAUDE_VARREDURA)
        coletor.avisar_pausa()
    except Exception as e:
        print(f"saúde das fontes: {e}", flush=True)


if __name__ == "__main__":
    main()
