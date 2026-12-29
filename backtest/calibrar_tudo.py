"""Calibragem de 10 em 10 dias (pedido do usuário, 28/12/2026): roda todas as conferências da odd justa de uma vez e guarda o relatório com a data.
Só mede, não muda nada. Um ajuste só entra se melhorar em jogos que a conta não viu, e com o ok do usuário.
Antes: git pull no radar-stats e, para o futebol, os CSV novos de football-data.co.uk em dados/football-data.
Uso: python backtest/calibrar_tudo.py [pasta dos dados] [pasta radar-stats]"""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

A = Path(__file__).resolve().parent
DADOS = Path(sys.argv[1]) if len(sys.argv) > 1 else A.parents[1] / "apostas-value" / "backtest" / "dados"
STATS = Path(sys.argv[2]) if len(sys.argv) > 2 else A.parents[1] / "radar-stats"
FD, JOGOS, CANTOS = DADOS / "football-data", STATS / "dados" / "futebol" / "jogos", DADOS / "cantos_minuto.json"
PARTES = [("NBA: a nossa conta contra Pinnacle, Unibet e placar final", "conta_propria_linhas.py", [STATS]),
          ("NBA: margem de erro", "calibrar_margem.py", [DADOS / "nba_2025-26.json"]),
          ("EuroLeague: margem de erro", "calibrar_margem_el.py", [DADOS]),
          ("Basquete: a conta na temporada atual, nunca vista", "precificacao_basquete.py", ["nova", STATS / "dados" / "nba" / "jogos_2026-27.json", DADOS]),
          ("Futebol: gols que faltam", "calibrar_futebol.py", [FD, JOGOS]),
          ("Futebol: 2º tempo em 10 temporadas", "precificacao_futebol.py", ["intervalo", FD]),
          ("Futebol: a conta minuto a minuto na temporada", "precificacao_futebol.py", ["minuto", FD, JOGOS]),
          ("Futebol: ajuste por quantidade de gols e odds reais", "precificacao_futebol.py", ["correcao", FD, JOGOS, DADOS]),
          ("Futebol: pré-jogo contra a Pinnacle", "precificacao_futebol.py", ["pre", FD]),
          ("Futebol: Under", "under_temporada.py", [FD, JOGOS]),
          ("Futebol: over limite do 1º tempo", "calibrar_1t.py", [FD, JOGOS]),
          ("Canto limite: chance", "chance_canto_limite.py", [CANTOS]),
          ("Canto limite: histórico dos times", "historico_canto_limite.py", [CANTOS, JOGOS]),
          ("Canto limite: leituras da Unibet", "leituras_canto_limite.py", [STATS / "ao_vivo" / "cantos"])]


def rodar(p):
    nome, arq, args = p
    try:
        r = subprocess.run([sys.executable, str(A / arq), *map(str, args)], capture_output=True, text=True, encoding="utf-8", timeout=400, cwd=A.parent, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        return nome, r.returncode, r.stdout if r.returncode == 0 else r.stdout[-500:] + r.stderr[-800:]
    except subprocess.TimeoutExpired:
        return nome, 1, "passou de 400 s"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with ThreadPoolExecutor(3) as ex:  # 3 por vez, para não travar o PC
        R = list(ex.map(rodar, PARTES))
    saida = DADOS / "calibragem" / f"{date.today()}.txt"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text("\n\n".join(f"===== {n} ({'ok' if c == 0 else 'FALHOU'})\n{t}" for n, c, t in R), encoding="utf-8")
    for n, c, _ in R:
        print("ok    " if c == 0 else "FALHOU", n)
    print("relatório:", saida, "| próxima:", f"{date.today() + timedelta(days=10):%d/%m/%Y}")
    sys.exit(any(c for _, c, _ in R))


if __name__ == "__main__":
    main()
