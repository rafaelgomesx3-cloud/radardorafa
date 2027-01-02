"""Folga da escada_pin: quantas linhas boas da Pinnacle sairiam com cada folga. Uso: python backtest/escada_pin.py <quadro.json da PinnRadar>"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import coletor
import escada_pin
import pinnradar

FOLGAS = (.01, .015, .02, .025, .03, .035, .04, .05)


def medir(j):
    return [escada_pin.tortas(j, coletor._shin, f) for f in FOLGAS]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    nossas = {lg[1]: lg[0] for lg in coletor.LIGAS}
    js = [(nossas[lg], j) for lg, d in pinnradar.quadro(json.load(open(sys.argv[1], encoding="utf-8"))["events"], "x").items() if lg in nossas for j in d.values() if len(j["spreads"]) >= 3]
    t = time.time()
    with ProcessPoolExecutor(4) as ex:
        r = list(ex.map(medir, [j for _, j in js], chunksize=4))
    print(f"{len(js)} jogos, {sum(len(j['spreads']) for _, j in js)} linhas de handicap e {sum(len(j['totals']) for _, j in js)} de gols, {time.time() - t:.0f} s")
    for i, f in enumerate(FOLGAS):
        print(f"folga {f}: saem {sum(len(x[i]['spreads']) for x in r)} de handicap e {sum(len(x[i]['totals']) for x in r)} de gols, em {sum(any(x[i].values()) for x in r)} jogos")
    for (lg, j), x in zip(js, r):
        if any(x[3].values()):
            print(lg, j["casa"], "x", j["fora"], x[3], {ln: tuple(d.values()) for ln, d in sorted(j["spreads"].items())})
