"""Varredura -> revisão imediata do bot: quando pede, quando não pede, a fila do GitHub e a rotina do bot."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import varredura as v

CFG = json.load(open("config.json", encoding="utf-8"))
A = datetime(2026, 12, 26, 17, 7, tzinfo=timezone.utc)  # 14:07 em Brasília
EM = A.isoformat(timespec="seconds")
v.ARQ = Path(tempfile.mkdtemp()) / "v.json"


def odd(i=1, h=4, **k):
    return {"evento_id": f"k{i}", "mercado": "totals", "selecao": "Under 224.5", "sport_key": "basketball_nba", "odd": 1.94, "ev": 0.026, "detectada": EM, "inicio": v.z(A + timedelta(hours=h)), "na_planilha": False, "vezes": 1, **k}


class Gh:
    """gh de mentira: listas = filas que cada consulta devolve (a última se repete)."""
    def __init__(self, *listas, recusa=False):
        self.listas, self.pedidos, self.recusa = list(listas) or [[]], [], recusa

    def __call__(self, *a):
        if a[1] == "run":
            l = self.listas.pop(0) if len(self.listas) > 1 else self.listas[0]
            return NS(returncode=0 if l is not None else 1, stdout=json.dumps(l), stderr="")
        self.pedidos.append(a)
        return NS(returncode=int(self.recusa), stdout="", stderr="HTTP 403")


def R(titulo, status="queued"):
    return {"displayTitle": titulo, "status": status, "conclusion": "", "event": "workflow_dispatch", "createdAt": v.z(A)}


class Revisao(unittest.TestCase):
    def pedir(self, odds, gh=None, plan=(), cfg=CFG):
        v._gravar({"nomes": {}, "nomes_ate": {}, "odds": odds})
        gh, self.esperas = gh or Gh(), []
        txt = v.pedir_revisao(cfg, plan, A, gh, self.esperas.append)
        return len(gh.pedidos), txt

    def test_pede_uma_vez(self):
        gh = Gh([R("Bot de value bets", "in_progress")])  # rodada em andamento não atrapalha: a nova espera a vez
        self.assertEqual(self.pedir([odd(), odd(selecao="Under 225.5")], gh)[0], 1)
        self.assertEqual(gh.pedidos[0], ("gh", "workflow", "run", "bot.yml", "-f", "imediata=true", "-f", "jogos=k1:basketball_nba"))
        self.assertTrue(all(o["revisao"] == EM for o in v.ler()["odds"]))
        self.assertEqual(self.pedir(v.ler()["odds"])[0], 0)  # a mesma odd não pede de novo

    def test_nao_pede(self):
        velha = (A - timedelta(minutes=30)).isoformat(timespec="seconds")
        for nome, o in (("já sumiu", odd(detectada=velha, ultima=EM, odd_ultima=1.81, ev_ultima=-0.04)), ("não vista agora", odd(detectada=velha)), ("jogo de amanhã", odd(h=22)),
                        ("começou", odd(h=-1)), ("odd alta com EV baixo", odd(odd=2.5, ev=0.03)), ("odd fora da faixa", odd(detectada=velha, ultima=EM, odd_ultima=1.45, ev_ultima=0.03))):
            self.assertEqual(self.pedir([o])[0], 0, nome)
        self.assertEqual(self.pedir([odd()], plan=[odd()])[0], 0)
        self.assertEqual(self.pedir([odd()], cfg=dict(CFG, revisao_imediata=False))[0], 0)
        self.assertEqual(self.pedir([odd(odd=2.5, ev=0.05)])[0], 1)  # odd alta com EV de 4% ou mais: a IA decide no bot
        self.assertEqual(self.pedir([odd(h=10)])[0], 1)  # 0h07 em Brasília: ainda é o dia do radar

    def test_fila(self):
        esc = R("Bot de value bets")
        self.assertEqual(self.pedir([odd()], Gh([esc], [esc], []))[0], 1)  # espera a da escalação sair da fila
        self.assertEqual(len(self.esperas), 2)
        n, txt = self.pedir([odd()], Gh([esc]))
        self.assertEqual((n, "revisao" in v.ler()["odds"][0]), (0, False))  # ocupada até o fim: tenta na próxima
        for t in ("Relógio [15 */2 * * *] 2026-12-26T16:15Z", "Agendada [0 15 * * *]"):
            n, txt = self.pedir([odd()], Gh([R(t)]))
            self.assertEqual((n, "revisao" in v.ler()["odds"][0]), (0, True), t)
        rev = R("Revisão imediata (varredura)")  # olha só os jogos dela: a nova espera a vez
        self.assertEqual(self.pedir([odd()], Gh([rev], []))[0], 1)
        todos, gh = dict(CFG, revisao_so_do_jogo=False), Gh([])
        self.assertEqual(self.pedir([odd()], Gh([rev]), cfg=todos)[0], 0)  # botão desligado: como antes
        self.pedir([odd()], gh, cfg=todos)
        self.assertEqual(gh.pedidos[0][-1], "imediata=true")
        self.assertEqual(self.pedir([odd()], Gh(None, []))[0], 1)  # consulta falhou uma vez
        n, txt = self.pedir([odd()], Gh([], recusa=True))
        self.assertIn("403", txt)
        self.assertNotIn("revisao", v.ler()["odds"][0])

    def test_rotinas(self):
        b, w = (Path(".github/workflows", f).read_text(encoding="utf-8") for f in ("bot.yml", "varredura.yml"))
        linhas = {l.split("then ")[0].strip(): l.split('FLAGS="')[1].split('"')[0] for l in b.splitlines() if 'then FLAGS="' in l}
        self.assertEqual(linhas['elif [ "${{ inputs.imediata }}" = "true" ];'], linhas['elif [ "$HORARIO" = "15 */2 * * *" ];'])  # mesma revisão de sempre
        self.assertIn("inputs.imediata && 'Revisão imediata (varredura)'", b)
        self.assertIn("actions: write", w)
        self.assertIn("GH_TOKEN", w)


if __name__ == "__main__":
    unittest.main()
