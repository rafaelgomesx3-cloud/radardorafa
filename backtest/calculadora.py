"""Calculadora da odd justa (pedido do usuário, 28/12/2026): as mesmas contas calibradas do radar, para um jogo digitado à mão. Não consulta nada.
  gols 1x0 62 1.80/2.00 2.5 [odd over/odd under]        placar, minuto, odds do Over/Under 2.5 ANTES do jogo, linha de agora
  basquete nba 58x55 24 228.5 -6.5 total 231.5 [o/u]    placar, minutos JOGADOS, total e handicap do mandante antes do jogo, mercado, linha
     mercados: total | casa | fora (pontos do time) | hcp (linha do mandante; odds mandante/visitante). Ligas: nba | el
  canto 1T 39   ou   canto FT 85                        relógio; chance de sair mais 1 escanteio até o fim do tempo"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aovivo  # noqa: E402
import canto_limite  # noqa: E402
import odd_propria  # noqa: E402
import projecao  # noqa: E402

EV = 0.03


def par(t, s="/"):
    a, b = t.split(s)
    return float(a), float(b)


def gols(placar, minuto, pre, linha):
    (gc, gf), m, (o, u), linha = par(placar, "x"), int(minuto), par(pre), float(linha)
    faltam = int(linha + .5 - gc - gf)
    if linha % 1 != .5 or faltam < 1:
        raise ValueError("a linha precisa terminar em .5 e ainda não ter batido")
    if not 10 <= m <= 80:
        raise ValueError("a conta foi conferida só dos 10 aos 80 minutos")
    return aovivo.chance_mais(faltam, m, (1 / o) / (1 / o + 1 / u)), "Over", "Under"


def basquete(liga, placar, jogados, total, hcp, merc, linha):
    el, (c, f), linha = liga == "el", par(placar, "x"), float(linha)
    tot = 40 if el else 48
    resta = tot - float(jogados)
    if not (5 if el else 6) <= float(jogados) <= tot - 2:
        raise ValueError("a conta foi conferida do 5º/6º minuto até 2 minutos do fim")
    pts = projecao.nova({}, c, f, resta, tot, esperado=float(total))
    r = projecao.resultado({}, c, f, resta, tot, -float(hcp), pts)  # reparte os pontos pelo handicap de antes do jogo
    centro = {"total": sum(pts), "casa": r[0], "fora": r[1], "hcp": r[0] - r[1]}[merc]
    p = odd_propria.chance_basquete({"casa": "time", "fora": "time"}.get(merc, merc), centro, linha, 4 * float(jogados) / tot, el)
    print(f"projeção: {r[0]:.0f} x {r[1]:.0f}")
    return p, *(("Mandante", "Visitante") if merc == "hcp" else ("Over", "Under"))


def canto(tempo, relogio):
    return canto_limite.BASE[tempo.upper()][int(relogio) + 1], "Mais 1 escanteio", None


def main(a):
    n = {"gols": 4, "basquete": 7, "canto": 2}[a[0]]
    p, x, y = {"gols": gols, "basquete": basquete, "canto": canto}[a[0]](*a[1:n + 1])
    ev = .05 if a[0] == "canto" else EV
    for nome, q in ((x, p), (y, 1 - p)):
        if nome:
            print(f"{nome}: chance {q:.1%} | odd justa {1 / q:.2f} | só entra com {(1 + ev) / q:.2f} ou mais")
    if len(a) > n + 1 and y:
        o, u = par(a[n + 1])
        m = odd_propria.mista(p, o, u)
        for nome, q, odd in ((x, m, o), (y, 1 - m, u)):
            print(f"{nome} a {odd:.2f}, metade nossa conta e metade mercado: chance {q:.1%}, valor {q * odd - 1:+.1%} -> {'ENTRA' if q * odd - 1 >= ev else 'não entra'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main(sys.argv[1:])
    except (KeyError, IndexError, TypeError, ValueError) as e:
        sys.exit(f"não calculei: {e}\n{__doc__}")
