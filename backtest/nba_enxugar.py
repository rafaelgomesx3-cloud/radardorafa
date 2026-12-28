"""Histórico pesado do OddsPapi no basquete -> arquivo leve: a cada minuto de JOGO, a linha principal de cada casa agora e 30 s depois. Lê um jogo por vez.
Uso: python backtest/nba_enxugar.py <relogio.json> <saida.json> <parte.json.gz>... [--fatia n/4]   (4 processos ao mesmo tempo, um por fatia)"""
import bisect
import gzip
import json
import re
import sys
from datetime import datetime

INI = re.compile(r'"((?:\d{9}|E\d{4}-\d+))":\{"ini"')


def jogos(arq, n=0, de=1):
    """(id, jogo) um por vez, sem abrir o arquivo todo na memória"""
    buf, ident, k = "", None, -1
    with gzip.open(arq, "rt", encoding="utf-8") as f:
        while True:
            t = f.read(1 << 22)
            buf += t
            while True:
                m = INI.search(buf, 1 if ident is None else 12)
                if not m and t:
                    break
                if ident is not None:
                    fim, k = m.start() if m else len(buf), k + 1
                    if k % de == n:
                        yield ident, json.loads(buf[buf.index("{"):fim].rstrip().rstrip(",") if m else buf[buf.index("{"):].rstrip()[:-1])
                if not m:
                    return
                ident, buf = m[1], buf[m.start():]
                if t:
                    break
            if not t and ident is None:
                return


def em(s, t):
    i = bisect.bisect_right(s, t, key=lambda x: x[0]) - 1
    return s[i][1] or 0 if i >= 0 else 0


def main():
    n, de = 0, 1
    if "--fatia" in sys.argv:
        k = sys.argv.index("--fatia")
        n, de = map(int, sys.argv[k + 1].split("/"))
        del sys.argv[k:k + 2]
    N, out = json.load(open(sys.argv[1])), {}
    for a in sys.argv[3:]:
        for i, j in jogos(a, n, de):
            p, ini = N[i]["p"], datetime.fromisoformat(j["ini"].replace("Z", "+00:00")).timestamp()
            r = {}
            for t in range(5, 47):
                k = next((x for x in p if x[1] >= t * 60), None)
                ant = [x for x in p if x[1] <= t * 60]
                if not k or not ant:
                    continue
                T, l = k[0] - ini, {}
                for casa, o in j["odds"].items():
                    for merc in ("p", "s", "pc", "pf"):
                        c, mudou = [], -1e9
                        for q, s in o.items():
                            m, linha, lado = q.split("|")
                            if m == merc:
                                n = bisect.bisect_right(s, T, key=lambda x: x[0]) - 1
                                mudou = max(mudou, s[n][0] if n >= 0 else -1e9)
                            if m == merc and lado in ("over", "home"):
                                u = o.get(f"{m}|{linha}|{'under' if lado == 'over' else 'away'}")
                                x, y = em(s, T), u and em(u, T)
                                if x and y:
                                    c.append((abs(x - y), float(linha), x, y, em(s, T + 30), em(u, T + 30)))
                        if c:
                            l[f"{casa}|{merc}"] = [*min(c)[1:], round(min(9999, T - mudou))]  # último: segundos desde a última mudança em qualquer linha do mercado
                r[t] = [ant[-1][2], ant[-1][3], l]
            pre = {}
            for casa, o in j["odds"].items():
                for merc in ("p", "s"):
                    c = [(abs(x - y), float(q.split("|")[1]), x, y) for q, s in o.items() if q.startswith(merc + "|") and q.endswith(("over", "home"))
                         for u in [o.get(q.replace("over", "under").replace("home", "away"))] if u for x, y in [(em(s, 0), em(u, 0))] if x and y]
                    if c:
                        pre[f"{casa}|{merc}"] = min(c)[1:]
            out[i] = {"c": N[i]["c"], "f": N[i]["f"], "ini": j["ini"], "fim": p[-1][2:], "seg": p[-1][1], "pre": pre, "t": r}
            if len(out) % 50 == 0:
                print(len(out), flush=True)
    json.dump(out, open(sys.argv[2], "w"), separators=(",", ":"))
    print(len(out), "jogos")


if __name__ == "__main__":
    main()
