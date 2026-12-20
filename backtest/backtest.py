"""Backtest da estratégia de value bet do bot em temporadas passadas de futebol.

Dados: football-data.co.uk (grátis), baixados pela biblioteca sports-betting.
Regra (igual ao modo "Consenso" do bot): probabilidade justa = odd média do mercado sem margem;
aposta quando a odd máxima do mercado dá EV >= limite e a odd está na faixa da config.

Rodar:  .venv-sb\\Scripts\\python.exe backtest\\backtest.py
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
RAIZ = Path(__file__).resolve().parent
CACHE = RAIZ / "dados" / "jogos.pkl"
CFG = json.loads((RAIZ.parent / "config.json").read_text(encoding="utf-8"))

LIGAS = {"England": [1, 2], "Spain": [1], "Italy": [1], "Germany": [1], "France": [1],
         "Portugal": [1], "Netherlands": [1], "Belgium": [1], "Turkey": [1]}
ANOS = list(range(2018, 2026))  # temporadas 2017/18 a 2024/25
RESULT = {"home_win": "Casa", "draw": "Empate", "away_win": "Fora"}


def baixar():
    if CACHE.exists():
        return pd.read_pickle(CACHE)
    from sportsbet.dataloaders import DataLoader
    from sportsbet.sources import FootballDataOdds, FootballDataStats
    partes = []
    for liga, divs in LIGAS.items():
        for div in divs:
            grid = {"league": [liga], "division": [div], "year": ANOS}
            try:
                dfs = {}
                for tipo in ("market_average", "market_maximum"):
                    dl = DataLoader(param_grid=grid, stats=FootballDataStats(), odds=FootballDataOdds())
                    X, Y, O = dl.extract_train_data(odds_type=tipo)
                    dfs[tipo] = O
                base = X[["league", "division", "year", "home_team", "away_team"]].copy()
                for r in RESULT:
                    base[f"res_{r}"] = Y[f"{r}__postplay__0min"].values
                    base[f"avg_{r}"] = dfs["market_average"][f"market_average__{r}__preplay__0min"].values
                    base[f"max_{r}"] = dfs["market_maximum"][f"market_maximum__{r}__preplay__0min"].values
                partes.append(base.reset_index())
                print(f"  {liga} {div}: {len(base)} jogos", flush=True)
            except Exception as e:
                print(f"  {liga} {div}: erro {e}", flush=True)
    df = pd.concat(partes, ignore_index=True)
    CACHE.parent.mkdir(exist_ok=True)
    df.to_pickle(CACHE)
    return df


def apostas(df, ev_min, odd_min, odd_max, odds_usadas="max"):
    """Gera uma linha por aposta que a regra faria."""
    avg = df[[f"avg_{r}" for r in RESULT]].to_numpy(float)
    inv = 1 / avg
    justa = inv / inv.sum(axis=1, keepdims=True)  # tira a margem (normalização proporcional)
    odd = df[[f"{odds_usadas}_{r}" for r in RESULT]].to_numpy(float)
    ev = justa * odd - 1
    ok = (ev >= ev_min) & (odd >= odd_min) & (odd <= odd_max) & np.isfinite(ev)
    linhas = []
    for i, j in zip(*np.nonzero(ok)):
        r = list(RESULT)[j]
        ganhou = df.iloc[i][f"res_{r}"] == 1
        o = odd[i, j]
        linhas.append({"data": df.iloc[i]["date"], "liga": f"{df.iloc[i]['league']} {df.iloc[i]['division']}",
                       "temporada": int(df.iloc[i]["year"]), "jogo": f"{df.iloc[i]['home_team']} x {df.iloc[i]['away_team']}",
                       "aposta": RESULT[r], "odd": o, "prob": justa[i, j], "ev": ev[i, j],
                       "lucro_u": (o - 1) if ganhou else -1.0})
    return pd.DataFrame(linhas)


def resumo(a):
    if a.empty:
        return {"apostas": 0}
    return {"apostas": len(a), "acerto_%": round(100 * (a.lucro_u > 0).mean(), 1),
            "odd_media": round(a.odd.mean(), 2), "ev_medio_%": round(100 * a.ev.mean(), 1),
            "lucro_u": round(a.lucro_u.sum(), 1), "roi_%": round(100 * a.lucro_u.mean(), 2)}


def kelly(a, banca=1000.0):
    """Simula a banca com Kelly fracionado e teto, como o bot sugere."""
    b = banca
    for _, x in a.sort_values("data").iterrows():
        f = min(x.ev / (x.odd - 1) * CFG["fracao_kelly"], CFG["aposta_maxima_pct"])
        b += b * f * x.lucro_u
    return round(b, 2)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("Baixando/lendo dados...")
    df = baixar().dropna(subset=[f"avg_{r}" for r in RESULT] + [f"max_{r}" for r in RESULT])
    print(f"{len(df)} jogos, {df.league.nunique()} países, temporadas {df.year.min()-1}/{df.year.min()} a {df.year.max()-1}/{df.year.max()}\n")

    lo, hi = CFG["odd_minima"], CFG["odd_maxima"]
    print("=== Regra do bot com a MELHOR odd do mercado (odd máxima) ===")
    tab = []
    for ev in (0.0, 0.02, 0.04, 0.06, 0.10):
        a = apostas(df, ev, lo, hi)
        tab.append({"EV mínimo": f"{ev:.0%}", **resumo(a), "banca_final_kelly (R$1000)": kelly(a) if len(a) else 1000})
    print(pd.DataFrame(tab).to_string(index=False))

    print("\n=== Controle: mesma regra usando a odd MÉDIA (casa comum, sem procurar a melhor) ===")
    a_med = apostas(df, -0.02, lo, hi, odds_usadas="avg")
    print(pd.DataFrame([resumo(a_med)]).to_string(index=False))

    a = apostas(df, CFG["ev_minimo"], lo, hi)
    print(f"\n=== Configuração atual do bot (EV >= {CFG['ev_minimo']:.0%}, odds {lo}-{hi}) por temporada ===")
    print(a.groupby("temporada").apply(lambda g: pd.Series(resumo(g))).to_string())
    print("\n=== Por liga ===")
    print(a.groupby("liga").apply(lambda g: pd.Series(resumo(g))).sort_values("roi_%", ascending=False).to_string())
    print("\n=== Por tipo de aposta ===")
    print(a.groupby("aposta").apply(lambda g: pd.Series(resumo(g))).to_string())

    out = RAIZ / "resultado_backtest.csv"
    a.assign(data=a.data.astype(str)).to_csv(out, sep=";", decimal=",", index=False, encoding="utf-8-sig")
    print(f"\nApostas da configuração atual salvas em {out}")


if __name__ == "__main__":
    main()
