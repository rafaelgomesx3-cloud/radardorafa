"""NBA 2025/26 inteira num arquivo pequeno: placar por minuto, final e linhas de antes do jogo. Uso: python backtest/calibrar_extrai.py play_by_play_2026.csv saida.json"""
import csv
import json
import sys

with open(sys.argv[1], encoding="utf-8", newline="") as f:
    r = csv.reader(f)
    h = next(r)
    print([c for c in h if "spread" in c or "over" in c or "under" in c or "total" in c])
    n = {k: h.index(k) for k in ("game_id", "season_type", "game_date", "home_team_name", "home_team_mascot", "away_team_name", "away_team_mascot", "qtr", "clock_minutes", "clock_seconds", "home_score", "away_score",
                                "home_team_spread", "game_spread_available")}
    ou = next((h.index(c) for c in ("over_under", "game_over_under", "overUnder") if c in h), None)
    G = {}
    for x in r:
        v = {k: x[i] for k, i in n.items()}
        try:
            q, seg, a, b = int(float(v["qtr"])), float(v["clock_minutes"]) * 60 + float(v["clock_seconds"]), int(float(v["home_score"])), int(float(v["away_score"]))
        except ValueError:
            continue
        j = G.setdefault(v["game_id"], {"st": v["season_type"], "d": v["game_date"], "c": f"{v['home_team_name']} {v['home_team_mascot']}", "f": f"{v['away_team_name']} {v['away_team_mascot']}", "p": [], "fim": [0, 0], "q": 0,
                                        "sp": v["home_team_spread"] if v["game_spread_available"].lower() == "true" else None, "ou": x[ou] if ou is not None else None})
        j["fim"] = [max(j["fim"][0], a), max(j["fim"][1], b)]
        j["q"] = max(j["q"], q)
        if q <= 4:
            j["p"].append(((q - 1) * 720 + 720 - seg, a, b))
for j in G.values():
    m, p, a, b, i = [], sorted(j.pop("p")), 0, 0, 0
    for t in range(49):
        while i < len(p) and p[i][0] <= t * 60:
            a, b, i = max(a, p[i][1]), max(b, p[i][2]), i + 1
        m.append([a, b])
    j["m"] = m
json.dump(G, open(sys.argv[2], "w"), separators=(",", ":"))
print(len(G), "jogos;", sum(j["sp"] is not None for j in G.values()), "com handicap;", next(iter(G.values()))["ou"])
