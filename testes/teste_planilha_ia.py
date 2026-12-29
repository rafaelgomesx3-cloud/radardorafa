"""Fluxo entre a planilha e a IA (29/12/2026): aposta da planilha nunca fica atrás de aposta que os filtros cortam, e sai da rodada com parecer."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import bot

INI = (datetime.now(timezone.utc) + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ")


NOMES = ("Arsenal", "Chelsea", "Everton", "Fulham", "Burnley", "Watford")


def ap(i, **k):
    if k.pop("nomes", False):           # a planilha reconhece o jogo pelo dia e pelo nome dos times
        k.update(jogo=f"{NOMES[i]} x {NOMES[-i]}", casa_time=NOMES[i], fora_time=NOMES[-i], esporte="Vôlei")
    return {"evento_id": f"e{i}", "sport_key": "soccer_epl", "esporte": "Futebol", "liga": "Premier League", "jogo": f"Casa{i} x Fora{i}", "casa_time": f"Casa{i}", "fora_time": f"Fora{i}", "inicio": INI,
            "mercado": "totals", "selecao": "Over 2.5", "casa": "Betano", "odd": 2.0, "odd_justa": 1.9, "prob": .52, "ev": .04, "stake": 50, "resultado": "pendente", **k}


ch = lambda a: (a["jogo"], a["mercado"], a["selecao"])


class Fila(unittest.TestCase):
    def fila(self, n, revisao=False, na_planilha=(), cortadas=(), prontas=(), cfg=None):
        aps = [ap(i, ev=.10 - i / 1000) for i in range(n)]
        un = {ch(a): a for a in aps}
        resumo = {k: {"selo": "confirmada", "ev_ajustado": a["ev"], **({"parecer": {"veredito": "APOSTAR"}, "analisado_em": analista.AGORA.isoformat()} if a["jogo"] in prontas else {})} for k, a in un.items()}
        nome = lambda ids: {ch(aps[i]) for i in ids}
        with mock.patch.object(analista, "AGORA", datetime.now(timezone.utc)):
            f = analista.fila_de_jogos(resumo, un, cfg or {}, revisao, lambda a: a["jogo"], False, nome(na_planilha), nome(cortadas))
        return [int(ks[0][0].split(" ")[0][4:]) for ks in f]

    def test_sem_novidade_fica_como_era(self):
        self.assertEqual(self.fila(9), [0, 1, 2, 3, 4, 5])
        self.assertEqual(self.fila(9, True), [0, 1, 2, 3, 4])

    def test_planilha_na_frente_mesmo_com_menos_valor(self):
        self.assertEqual(self.fila(9, na_planilha=(8, 7)), [7, 8, 0, 1, 2, 3])

    def test_cortada_so_usa_vaga_que_sobra(self):
        self.assertEqual(self.fila(9, cortadas=(0, 1, 2, 3)), [4, 5, 6, 7, 8, 0])

    def test_planilha_nao_fica_de_fora_pelo_limite(self):
        self.assertEqual(self.fila(20, True, na_planilha=range(8)), list(range(8)))
        self.assertEqual(len(self.fila(20, True, na_planilha=range(20))), 12)       # teto da rodada


class Fechar(unittest.TestCase):
    def rodar(self, plan, apostas, falha=()):
        pasta = Path(tempfile.mkdtemp())
        self.plan, self.vistos = plan, []
        (pasta / "c.json").write_text(json.dumps({"apostas": apostas}), encoding="utf-8")

        def parecer(prompt):
            self.vistos.append(prompt)
            if prompt[0][0]["jogo"] in falha:
                raise RuntimeError("fora do ar")
            return {}, "Groq (x)"
        with mock.patch.multiple(bot, CACHE=pasta / "c.json", ler_planilha=lambda: self.plan, salvar_planilha=lambda p: setattr(self, "plan", p)), \
                mock.patch.multiple(analista, parecer=parecer, montar_prompt=lambda ls, info: ls, coletar_espn=lambda a: {}, noticias=lambda a: [], elo=lambda a: [], xg_recente=lambda *a: [], prob_modelo=lambda a: (None, None),
                                    separar_pareceres=lambda r, n, *a: {j: {"veredito": "APOSTAR"} for j in range(1, n + 1)}, INICIO=analista.time.monotonic(), AGORA=datetime.now(timezone.utc)), \
                mock.patch.object(analista.time, "sleep", lambda s: None), mock.patch("historico_ia.guardar"):
            n = bot.fechar_pareceres({"apostas": apostas}, {"ev_minimo": .02})
        return n, json.loads((pasta / "c.json").read_text(encoding="utf-8"))["apostas"]

    def test_aposta_nova_sai_com_parecer_na_mesma_rodada(self):
        a, b, fora = ap(1, nomes=True), ap(2, nomes=True, veredito_ia="APOSTAR"), ap(3, nomes=True)
        n, copia = self.rodar([dict(a), b], [a, fora])
        self.assertEqual((n, len(self.vistos)), (1, 1))                              # só o jogo que esperava; o que não está na planilha não gasta IA
        self.assertEqual(self.plan[0]["veredito_ia"], "APOSTAR")
        self.assertEqual([bool((x.get("analise") or {}).get("parecer")) for x in copia], [True, False])   # a próxima rodada não analisa de novo

    def test_aposta_que_ja_saiu_da_busca_tambem_recebe(self):
        n, _ = self.rodar([ap(5, nomes=True)], [])
        self.assertEqual((n, self.plan[0]["veredito_ia"]), (1, "APOSTAR"))

    def test_ia_fora_do_ar_nao_derruba(self):
        n, _ = self.rodar([ap(1, nomes=True), ap(2, nomes=True)], [], falha=("Chelsea x Watford",))
        self.assertEqual((n, [p.get("veredito_ia") for p in self.plan]), (1, [None, "APOSTAR"]))

    def test_nada_esperando_nao_chama_a_ia(self):
        self.assertEqual(self.rodar([ap(1, nomes=True, veredito_ia="APOSTAR"), ap(2, nomes=True, resultado="ganhou")], [ap(3, nomes=True)])[0], 0)
        self.assertEqual(self.vistos, [])


class Cortadas(unittest.TestCase):
    def test_so_o_que_nao_entra_de_jeito_nenhum(self):
        cfg = {"ev_minimo": .02}
        boa, ruim, sem = ap(1, odd=2.2), ap(2, odd=1.9), ap(3)
        for a in (boa, ruim):
            a["mercado_info"] = {"odds_referencia": {"Over 2.5": 1.95, "Under 2.5": 1.95}}
        self.assertEqual(bot.fora_pelos_filtros([boa, ruim, sem], cfg), {ch(ruim)})


if __name__ == "__main__":
    unittest.main()
