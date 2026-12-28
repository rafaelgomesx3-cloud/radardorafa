"""Nossa odd justa ao vivo na NBA, em TODOS os momentos gravados (linhas_nba.py), e não só onde a Pinnacle via valor. Só leitura.
Base da conta = expectativa do jogo na 1ª foto (6 a 12 min), no lugar da linha de antes do jogo; a prova usa só o que vem depois dos 12 min.
Uso: python backtest/conta_propria_linhas.py [pasta radar-stats]"""
import collections
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

R = Path(__file__).resolve().parents[1]
S = Path(sys.argv[1]) if len(sys.argv) > 1 else R.parent / "radar-stats"
sys.path[:0] = [str(R), str(R / "backtest")]
sys.argv = sys.argv[:1]
import projecao  # noqa: E402
from conta_propria import FI, ic  # noqa: E402
import odd_propria  # noqa: E402

H = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
sem_margem = lambda a, b: (1 / a) / (1 / a + 1 / b)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fim = [j for j in json.loads((S / "dados/nba/jogos_2026-27.json").read_text(encoding="utf-8"))]
    J = collections.defaultdict(list)
    for a in sorted((S / "odds").rglob("*.jsonl")):
        if "justa" in a.parts:
            continue
        for l in a.read_text(encoding="utf-8").splitlines():
            x = json.loads(l)
            if x["liga"] == "NBA" and x["pin"]["total"] and x["pin"]["hcp"]:
                J[x["id"]].append(x)
    am, sem = [], 0
    for i, xs in J.items():
        xs.sort(key=lambda x: x["min"])
        c, f = xs[0]["jogo"].split(" x ")
        ult = lambda n: n.split()[-1]
        r = [j for j in fim if ult(j["c"]["time"]) == ult(c) and ult(j["f"]["time"]) == ult(f) and abs(H(j["inicio"]) - H(xs[0]["inicio"])) < timedelta(hours=8)]
        if not r or xs[0]["min"] > 12:
            sem += 1
            continue
        r, b = r[0], xs[0]
        t0, rest0 = sum(b["placar"]), 48 - b["min"]
        esp = (b["pin"]["total"][0] - t0) / rest0 * 48                         # pontos esperados em 48 min
        pre = (-b["pin"]["hcp"][0] - projecao._peso(projecao.PESO_PLACAR, b["min"]) * (b["placar"][0] - b["placar"][1])) / (projecao._peso(projecao.PESO_LINHA, b["min"]) * rest0 / 48)
        visto = set()
        for x in xs:
            faixa = int(x["min"] // 2)
            if x["min"] < 12 or x["min"] > 46 or not x["uni"] or not x["uni"]["total"] or not x["uni"]["hcp"] or faixa in visto:
                continue
            visto.add(faixa)                                                   # uma foto a cada 2 min de jogo
            pc, pf = x["placar"]
            rest, q = 48 - x["min"], x["min"] / 12
            nt, nd = sum(projecao.nova({}, pc, pf, rest, 48, None, None, esp)), projecao.diferenca(pc - pf, pre, rest)
            for merc, real, nossa_l in (("totals", r["c"]["pts"] + r["f"]["pts"], nt), ("spreads", r["c"]["pts"] - r["f"]["pts"], nd)):
                k, s = {"totals": "total", "spreads": "hcp"}[merc], odd_propria.margem({"totals": "total", "spreads": "hcp"}[merc], q)
                L, u, p = x["uni"][k], None, x["pin"][k]
                alvo = L[0] if merc == "totals" else -L[0]                     # valor que o final precisa passar
                pin_l = p[0] if merc == "totals" else -p[0]
                if real == alvo:
                    continue
                from statistics import NormalDist
                pin_c = pin_l + s * NormalDist().inv_cdf(sem_margem(p[1], p[2]))   # centro da Pinnacle
                am.append({"evento_id": i, "merc": merc, "min": x["min"], "g": real > alvo, "nossa": min(.97, max(.03, FI((nossa_l - alvo) / s))), "pin": min(.97, max(.03, FI((pin_c - alvo) / s))),
                           "uni": sem_margem(L[1], L[2]), "o": (L[1], L[2]), "idade": x["idade"], "en": abs(nossa_l - real), "ep": abs(pin_c - real)})
    print(f"{len(J)} jogos gravados, {len({a['evento_id'] for a in am})} usados, {sem} sem começo ou sem placar final; {len(am)} fotos de mercado")
    import math
    erro = lambda ps, k: mean(-math.log(p[k] if p["g"] else 1 - p[k]) for p in ps)
    for nome, x in (("total", [a for a in am if a["merc"] == "totals"]), ("handicap", [a for a in am if a["merc"] == "spreads"]), ("tudo", am), ("Pinnacle com até 60 s", [a for a in am if (a["idade"] or 999) <= 60]), ("Pinnacle com mais de 300 s", [a for a in am if (a["idade"] or 0) > 300])):
        if len(x) < 20:
            print(nome, len(x), "fotos: pouco")
            continue
        a, b = ic(x, lambda y: erro(y, "nossa") - erro(y, "pin")), ic(x, lambda y: erro(y, "nossa") - erro(y, "uni"))
        print(f"\n{nome}: {len(x)} fotos | erro médio em pontos: nossa {mean(p['en'] for p in x):.1f}, Pinnacle {mean(p['ep'] for p in x):.1f}")
        print(f"   erro da chance: nossa {erro(x, 'nossa'):.4f}, Pinnacle {erro(x, 'pin'):.4f}, Unibet {erro(x, 'uni'):.4f} (moeda 0.6931)")
        print(f"   nossa - Pinnacle: 95% de {a[0]:+.4f} a {a[1]:+.4f} | nossa - Unibet: 95% de {b[0]:+.4f} a {b[1]:+.4f}")
    lg = lambda p: math.log(p / (1 - p))
    print("\nPeso da nossa conta contra a Unibet (0 = só Unibet, 1 = só a nossa), erro da chance:")
    for k in ("totals", "spreads", None):
        x = [a for a in am if k in (None, a["merc"])]
        L = {}
        for w in (0, .25, .4, .5, .6, .75, 1):
            for a in x:
                a["mix"] = 1 / (1 + math.exp(-w * lg(a["nossa"]) - (1 - w) * lg(a["uni"])))
            L[w] = erro(x, "mix")
        print(f"   {k or 'tudo'}: " + " ".join(f"{w:g} {v:.4f}" for w, v in L.items()))
    for a in am:
        a["mix"] = 1 / (1 + math.exp(-.5 * lg(a["nossa"]) - .5 * lg(a["uni"])))
    b = ic(am, lambda y: erro(y, "mix") - erro(y, "uni"))
    print(f"   meio a meio - Unibet: 95% de {b[0]:+.4f} a {b[1]:+.4f}")
    print("\nApostas com valor em cada conta, na odd da Unibet (1 por jogo e mercado, a primeira que aparece):")
    for k in ("nossa", "mix", "pin"):
        for corte in (.01, .03, .05, .08, .12):
            v, L = set(), []
            for a in am:
                for lado, p, odd in ((True, a[k], a["o"][0]), (False, 1 - a[k], a["o"][1])):
                    c = (a["evento_id"], a["merc"])
                    if p * odd - 1 >= corte and c not in v:
                        v.add(c)
                        L.append({"evento_id": a["evento_id"], "g": a["g"] == lado, "odd": odd})
            if L:
                luc = lambda y: mean(p["odd"] - 1 if p["g"] else -1 for p in y)
                c = ic(L, luc)
                print(f"   { {'nossa': 'nossa   ', 'mix': 'meio a meio', 'pin': 'Pinnacle'}[k] } {corte:.0%}+: {sum(p['g'] for p in L)}V {sum(not p['g'] for p in L)}D | {luc(L):+.1%} por aposta, 95% de {c[0]:+.0%} a {c[1]:+.0%}")


if __name__ == "__main__":
    main()
