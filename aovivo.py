"""Monitor ao vivo (grátis): favorito e super favorito perdendo, com EV+ real.

Roda em turnos de ~5h50 no GitHub Actions (4 por dia = 24h). A cada minuto:
  1. odds PRÉ-JOGO da Pinnacle (20 ligas, atualizadas a cada 15 min) definem quem é o favorito
     - super favorito: odd pré-jogo <= 1,40 | favorito: <= 1,80
  2. jogos AO VIVO na Kambi (placar, minuto, odds) e na Pinnacle (odds ao vivo = preço justo)
  3. alerta se o favorito está perdendo, entre os minutos 10 e 75, e a odd ao vivo da Kambi
     tem EV entre o mínimo e o máximo realista contra a Pinnacle ao vivo
Uso: python aovivo.py [minutos]
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import bot
import coletor
from analista import casar

RAIZ = Path(__file__).resolve().parent
FAVORITOS = RAIZ / "dados" / "favoritos.json"
AVISADOS = RAIZ / "dados" / "aovivo_avisados.json"
KAMBI_LIVE = f"{coletor.KAMBI}/listView/football/all/all/all/in-play.json?lang=en_GB&market=GB"
CAMINHOS = {l[2]: l[0] for l in coletor.LIGAS}


def _ler(p, padrao):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return padrao


def atualizar_favoritos(fav):
    """Guarda a odd pré-jogo da Pinnacle de cada jogo das 20 ligas (antes de começar)."""
    agora = datetime.now(timezone.utc)
    for nome, pin_id, *_ in coletor.LIGAS:
        try:
            jogos = coletor.pinnacle(pin_id)
        except Exception:
            continue
        for j in jogos.values():
            try:
                ini = datetime.fromisoformat(j["inicio"].replace("Z", "+00:00"))
            except Exception:
                continue
            if ini <= agora or not j["h2h"].get("home") or not j["h2h"].get("away"):
                continue  # só odds de antes do jogo começar
            fav[f"{j['casa']}|{j['fora']}"] = {"liga": nome, "inicio": j["inicio"], "casa": j["casa"], "fora": j["fora"],
                                               "odd_casa": j["h2h"]["home"], "odd_fora": j["h2h"]["away"]}
    # limpa jogos com mais de 1 dia
    for k in [k for k, v in fav.items() if (agora - datetime.fromisoformat(v["inicio"].replace("Z", "+00:00"))).days >= 1]:
        fav.pop(k)
    FAVORITOS.parent.mkdir(exist_ok=True)
    FAVORITOS.write_text(json.dumps(fav, ensure_ascii=False), encoding="utf-8")


def pinnacle_ao_vivo():
    """{(casa, fora): {"home": odd, "draw": odd, "away": odd}} com as odds ao vivo da Pinnacle."""
    ms = coletor._json(f"{coletor.PIN}/sports/29/matchups/live")
    nomes = {}
    for m in ms:
        if m.get("type") == "matchup" and m.get("units") == "Regular":  # ao vivo vem com parentId (o jogo pré-jogo)
            ps = {p.get("alignment"): p.get("name") for p in m.get("participants", [])}
            if "home" in ps and "away" in ps:
                nomes[m["id"]] = (ps["home"], ps["away"])
    out = {}
    for mk in coletor._json(f"{coletor.PIN}/sports/29/markets/live/straight?primaryOnly=true"):
        if mk.get("type") == "moneyline" and mk.get("period") == 0 and mk.get("status") == "open" and mk.get("matchupId") in nomes:
            out[nomes[mk["matchupId"]]] = {p["designation"]: coletor._dec(p["price"]) for p in mk["prices"]}
    return out


def checar(cfg, fav, avisados):
    d = coletor._json(KAMBI_LIVE)
    pin = None
    alertas = []
    for e in d.get("events", []):
        ev, live = e.get("event", {}), e.get("liveData", {})
        caminho = "/".join(p.get("termKey", "") for p in ev.get("path", []))
        liga = next((n for c, n in CAMINHOS.items() if caminho.endswith(c.split("/", 1)[1]) or caminho == c), None)
        if not liga:
            continue
        casa, fora = ev.get("homeName"), ev.get("awayName")
        placar = live.get("score") or {}
        minuto = (live.get("matchClock") or {}).get("minute")
        try:
            gc, gf = int(placar.get("home")), int(placar.get("away"))
        except (TypeError, ValueError):
            continue
        if minuto is None or not (cfg.get("aovivo_minuto_min", 10) <= minuto <= cfg.get("aovivo_minuto_max", 75)):
            continue
        # favorito pela odd pré-jogo da Pinnacle
        chave = next((k for k, v in fav.items() if casar(casa, [v["casa"]], 0.6) and casar(fora, [v["fora"]], 0.6)), None)
        if not chave:
            continue
        f = fav[chave]
        lado_fav, odd_pre = ("casa", f["odd_casa"]) if f["odd_casa"] < f["odd_fora"] else ("fora", f["odd_fora"])
        if odd_pre > cfg.get("aovivo_favorito_max", 1.80):
            continue
        perdendo = gc < gf if lado_fav == "casa" else gf < gc
        if not perdendo:
            continue
        tipo = "SUPER FAVORITO" if odd_pre <= cfg.get("aovivo_super_max", 1.40) else "FAVORITO"
        time_fav = casa if lado_fav == "casa" else fora
        # odds ao vivo da Kambi (1x2) e preço justo ao vivo da Pinnacle
        bo = next((b for b in e.get("betOffers", []) if b.get("criterion", {}).get("label") in ("Full Time", "Match Odds")), None)
        if not bo:
            continue
        mapa = {"OT_ONE": "home", "OT_CROSS": "draw", "OT_TWO": "away"}
        kodds = {mapa[o["type"]]: o["odds"] / 1000 for o in bo.get("outcomes", []) if o.get("type") in mapa and o.get("odds")}
        if pin is None:
            try:
                pin = pinnacle_ao_vivo()
            except Exception:
                pin = {}
        pk = next((k for k in pin if casar(casa, [k[0]], 0.6) and casar(fora, [k[1]], 0.6)), None)
        if not pk or len(pin[pk]) != 3:
            continue
        justa = coletor._shin(pin[pk])
        if len(kodds) == 3:  # trava: Pinnacle e Kambi ao vivo têm que estar "vendo" o mesmo jogo
            kp = coletor._shin(kodds)
            if max(abs(kp[x] - justa[x]) for x in justa) > cfg.get("aovivo_divergencia_max", 0.10):
                continue  # um dos dois está atrasado/suspenso: ignora
        else:
            continue
        sel = "home" if lado_fav == "casa" else "away"
        for s, rotulo in ((sel, f"{time_fav} vence"), ("draw", "Empate")):
            odd = kodds.get(s)
            if not odd or s not in justa:
                continue
            evp = justa[s] * odd - 1
            if not (cfg["ev_minimo"] <= evp <= cfg.get("ev_maximo", 0.15)) or odd < cfg.get("aovivo_odd_minima", 1.5):
                continue
            k = f"{ev.get('id')}|{s}|{gc}-{gf}"  # um aviso por placar
            if k in avisados:
                continue
            frac = min(evp / (odd - 1) * cfg["fracao_kelly"], cfg.get("aovivo_aposta_maxima_pct", 0.02))
            avisados.append(k)
            alertas.append([("", False), (f"🔴 AO VIVO | {tipo} PERDENDO ({liga})", True),
                            (f"{casa} {gc} x {gf} {fora} | {minuto}'", False),
                            (f"{time_fav} era {odd_pre:.2f} antes do jogo", False),
                            (f"Aposta: {rotulo} @ {odd:.2f} na Unibet (Kambi)", True),
                            (f"Pinnacle ao vivo: odd justa {1 / justa[s]:.2f} | EV {evp * 100:.1f}%", False),
                            (f"Stake: {frac * 100:.2f}% = {cfg['banca'] * frac / cfg.get('unidade', 100):.2f} un = R$ {cfg['banca'] * frac:.2f}", True),
                            ("Odd ao vivo muda rápido: confira antes de apostar.", False)])
    return alertas


def main(minutos):
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = bot.carregar_config()
    fav, avisados = _ler(FAVORITOS, {}), _ler(AVISADOS, [])
    fim = time.monotonic() + minutos * 60
    ult_fav = 0
    while time.monotonic() < fim:
        if time.monotonic() - ult_fav > 15 * 60:
            atualizar_favoritos(fav)
            ult_fav = time.monotonic()
            print(f"{datetime.now(timezone.utc):%H:%M} favoritos conhecidos: {len(fav)}", flush=True)
        try:
            al = checar(cfg, fav, avisados)
            for linhas in al:
                bot.enviar(cfg, linhas)
                print(" | ".join(t for t, _ in linhas if t), flush=True)
            if al:
                AVISADOS.write_text(json.dumps(avisados[-2000:]), encoding="utf-8")
        except Exception as e:
            print(f"erro: {e}", flush=True)
        time.sleep(60)


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 350)
