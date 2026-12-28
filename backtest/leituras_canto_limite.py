"""Quantas leituras da Unibet o canto limite precisa, simulado nas fotos por minuto (radar-stats/ao_vivo/cantos), sem perder aposta. Só leitura.
Uso: python backtest/leituras_canto_limite.py [pasta cantos]"""
import collections
import json
import math
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
import canto_limite as cl  # noqa: E402

BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else R.parent / "radar-stats" / "ao_vivo" / "cantos"
CFG = json.loads((R / "config.json").read_text(encoding="utf-8"))


def fotos():
    J = collections.defaultdict(list)
    for a in sorted(BASE.glob("*/*.jsonl")):
        for l in a.read_text(encoding="utf-8").splitlines():
            x = json.loads(l)
            t = cl.PERIODO.get(x.get("per"))
            if t and not x.get("fim") and x.get("corre") is not False and (x["min"] + 1 in cl.BASE[t] or cl.MIN_FIM[t] <= x["min"] <= cl.MIN_FIM[t] + 8):
                J[x["id"], t].append(x)
    return J


def odd(x, t):
    if not x.get("cantos") or None in x["cantos"]:
        return None
    o = ((x.get("uni_1t" if t == "1T" else "uni") or {}).get(f"{sum(x['cantos']) + 0.5:g}") or [None])[0]
    return o


INI, FIM = {"1T": 38, "FT": 83}, {"1T": 42, "FT": 87}


def serve(x):
    return bool(x.get("cantos") and None not in x["cantos"] and not any(x.get("verm") or []) and abs(x["placar"][0] - x["placar"][1]) < 3)


def chance(x, t, acr):
    """canto_limite.chance antes da placa, sem o bônus do momento."""
    p = cl.BASE[t][x["min"] + 1]
    return 1 - math.exp(-max(-math.log(1 - p) + cl.EFEITO[t] * (acr[0] - cl.ACR_MEDIA[t]), .02)) if acr else p


def precisa(x, t):
    """Menor odd que ainda pode virar aposta neste minuto, com 9 min de acréscimo no fim e 6 no 1º tempo, e o maior bônus."""
    if x["min"] + 1 not in cl.BASE[t]:
        return 0
    return max(CFG["cantos_odd_minima"], 1.05 / min(.97, chance(x, t, (9 if t == "FT" else 6, "")) + cl.BONUS))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    J = fotos()
    tot = sum(len(v) for v in J.values())
    lidas = sum(x.get("uni") is not None or x.get("uni_1t") is not None for v in J.values() for x in v)
    print(f"{len({k[0] for k in J})} jogos, {len(J)} fins de tempo, {tot} minutos na janela, {lidas} com odds lidas")
    c = collections.Counter()
    por_min = collections.defaultdict(list)
    apostas = {"boa": {}, "alguma": {}}
    for (i, t), xs in J.items():
        for x in xs:
            if x.get("uni") is None and x.get("uni_1t") is None:
                continue
            c["lidas"] += 1
            if not x.get("cantos") or None in x["cantos"]:
                c["sem escanteios na ficha"] += 1
                continue
            if any(x.get("verm") or []) or abs(x["placar"][0] - x["placar"][1]) >= 3:
                c["expulsão ou decidido"] += 1
                continue
            o = odd(x, t)
            if not o:
                c["mercado fechado ou sem a linha"] += 1
                continue
            if x["min"] + 1 not in cl.BASE[t]:
                c["depois dos 45/90"] += 1
                continue
            ac = x.get("acrescimo")
            c["elegível; acréscimo " + ("conhecido" if ac else "desconhecido")] += 1
            p = cl.BASE[t][x["min"] + 1]
            por_min[t, x["min"]].append((o, p * o - 1, o >= CFG["cantos_odd_minima"]))
            if o >= CFG["cantos_odd_minima"] and p * o - 1 >= .05:
                apostas["alguma"].setdefault((i, t), x["min"])
                if ac and ac[0] >= CFG["canto_limite_acrescimo_min"][t]:
                    apostas["boa"].setdefault((i, t), x["min"])
    for k, v in c.most_common():
        print(f"   {v:>5} {k}")
    print("minuto: leituras | odd mediana e as 10% maiores | odd que precisa (EV 5%) | pagaram")
    for (t, m), v in sorted(por_min.items()):
        o = sorted(a[0] for a in v)
        print(f"   {t} {m}: {len(v)} | {o[len(o) // 2]:.2f}, {o[int(len(o) * .9)]:.2f}, máx {o[-1]:.2f} | {max(1.57, 1.05 / cl.BASE[t][m + 1]):.2f} | {sum(a[1] >= .05 and a[2] for a in v)}")
    print({k: len(v) for k, v in apostas.items()}, "fins de tempo com odd que paga a chance básica;", collections.Counter(v for v in apostas["alguma"].values()))

    print("\nmercado do +0,5 canto aberto, por minuto do relógio (jogo que serve):")
    ab = collections.defaultdict(list)
    for (i, t), xs in J.items():
        for x in xs:
            if serve(x) and (x.get("uni") is not None or x.get("uni_1t") is not None):
                ab[t, x["min"]].append(bool(odd(x, t)))
    print("   " + "; ".join(f"{t} {m}: {sum(v)}/{len(v)}" for (t, m), v in sorted(ab.items())))
    cresc = []
    for (i, t), xs in J.items():
        for x, y in zip(xs, xs[1:]):
            if x["cantos"] == y["cantos"] and odd(x, t) and odd(y, t) and 0 < y["min"] - x["min"] <= 2 and odd(x, t) > 1.15:
                cresc.append((odd(y, t) - 1) / (odd(x, t) - 1) if y["min"] - x["min"] == 1 else ((odd(y, t) - 1) / (odd(x, t) - 1)) ** .5)
    cresc.sort()
    q = lambda f: cresc[int(len(cresc) * f)]
    print(f"\nlucro da odd (odd - 1) cresce por minuto: mediana x{q(.5):.2f}, 90% até x{q(.9):.2f}, 97% até x{q(.97):.2f}, máx x{cresc[-1]:.2f} ({len(cresc)} pares)")

    def alvo(x, t):
        """A odd de agora pagaria com a chance desta foto, já com o maior bônus? (mesmos cortes de canto_limite.avaliar)"""
        o = odd(x, t)
        if not serve(x) or not o or x["min"] + 1 not in cl.BASE[t] or not CFG["cantos_odd_minima"] <= o <= CFG.get("odd_maxima", 3.5):
            return False
        return (chance(x, t, x.get("acrescimo")) + cl.BONUS) * o >= 1.05

    print("\nREGRAS (leituras, uma por minuto no máximo; apostas possíveis mantidas = fim de tempo em que a odd pagou com o maior bônus):")
    possiveis = {k: [x["min"] for x in xs if alvo(x, k[1])] for k, xs in J.items()}
    n_pos = sum(bool(v) for v in possiveis.values())
    print(f"   apostas possíveis nas fotos: {n_pos}; minutos {sum(len(v) for v in possiveis.values())}: {sorted((k[1], m) for k, v in possiveis.items() for m in v)}")
    dias = collections.Counter()
    for nome, ini, fim, filtra, g in (("como hoje", {"1T": 0, "FT": 0}, {"1T": 99, "FT": 199}, False, None), ("só jogo que serve", {"1T": 0, "FT": 0}, {"1T": 99, "FT": 199}, True, None),
                                      ("+ só nos minutos com chance", INI, FIM, True, None), ("+ volta só quando a odd pode pagar", INI, FIM, True, 1.35), ("idem, folga maior", INI, FIM, True, 1.6)):
        n, perd, atraso = 0, 0, 0
        for k, xs in J.items():
            t, ult, li = k[1], None, []
            for x in xs:
                if x.get("uni") is None and x.get("uni_1t") is None:
                    continue
                if filtra and not serve(x) or not ini[t] <= x["min"] <= fim[t]:
                    continue
                if g and ult and ult[2] == x["cantos"]:  # mesmo número de cantos: a odd pode ter chegado ao mínimo?
                    pode = 1 + (ult[1] - 1) * g ** (x["min"] - ult[0])
                    if pode < precisa(x, t):
                        continue
                li.append(x["min"])
                if odd(x, t):
                    ult = (x["min"], odd(x, t), x["cantos"])
            n += len(li)
            if nome.startswith("+ volta"):
                dias[xs[0]["hora"][:10]] += len(li)
            pos = possiveis[k]
            if pos and not set(pos) & set(li):
                perd += 1
            elif pos and pos[0] not in li:
                atraso += 1
        print(f"   {nome}: {n} leituras | perdidas {perd} de {n_pos}, atrasadas {atraso}")
    print("   por dia, regra final:", dict(dias), "| hoje:", dict(collections.Counter(x["hora"][:10] for xs in J.values() for x in xs if x.get("uni") is not None or x.get("uni_1t") is not None)))
    print("\nPor liga, na janela curta: leituras | com acréscimo previsto | bom acréscimo")
    lg = collections.defaultdict(lambda: [0, 0, 0, set()])
    for (i, t), xs in J.items():
        for x in xs:
            if serve(x) and INI[t] <= x["min"] <= FIM[t] and (x.get("uni") is not None or x.get("uni_1t") is not None):
                v = lg[x["liga"]]
                v[0] += 1
                v[1] += bool(x.get("acrescimo"))
                v[2] += bool(x.get("acrescimo") and x["acrescimo"][0] >= CFG["canto_limite_acrescimo_min"][t])
                v[3].add(i)
    for k, v in sorted(lg.items(), key=lambda z: -z[1][0]):
        print(f"   {k}: {v[0]} | {v[1]} | {v[2]} ({len(v[3])} jogos)")
    print("possíveis, liga e acréscimo:", [(xs[0]["liga"], k[1], [(x["min"], odd(x, k[1]), x.get("acrescimo")) for x in xs if x["min"] in possiveis[k]]) for k, xs in J.items() if possiveis[k]])
    tem = lambda x: x.get("uni") is not None or x.get("uni_1t") is not None
    antes, novo, n2, sobra, perd = collections.Counter(), collections.Counter(), collections.Counter(), 0, []
    for k, xs in J.items():
        aberto, li = False, []
        for x in xs:
            if tem(x):
                antes[x["hora"][:10]] += 1
                n2[k[1], "antes"] += 1
                if cl.vale_ler(dict(CFG, canto_limite_leitura_curta=True), x, aberto):
                    novo[x["hora"][:10]] += 1
                    n2[k[1], "novo"] += 1
                    li.append(x["min"])
                    aberto = bool(odd(x, k[1]))
        if possiveis[k] and not possiveis[k][0] in li:
            perd.append((xs[0]["liga"], k[1], possiveis[k]))
    print("\nREGRA DO MONITOR (canto_limite.vale_ler): antes", dict(antes), sum(antes.values()), "| depois", dict(novo), sum(novo.values()), dict(n2))
    print("   apostas possíveis perdidas ou atrasadas (só liga sem narração, que nunca alerta):", perd)

if __name__ == "__main__":
    main()
