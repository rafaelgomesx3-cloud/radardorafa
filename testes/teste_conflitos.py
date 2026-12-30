"""Alertas ao vivo nunca se contradizem (pedido do usuário, 28/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import itertools
import unittest
from unittest import mock

import bot
import tenis


def ap(mercado, selecao, casa="Manchester City", fora="Manchester United", esporte="Futebol", minuto=60, **k):
    return {"esporte": esporte, "mercado": mercado, "selecao": selecao, "casa_time": casa, "fora_time": fora, "inicio": "2026-12-28T20:00:00Z", "minuto": minuto,
            "placar_alerta": "0 x 0", "resultado": "pendente", "evento_id": "k1", "jogo": f"{casa} x {fora}", **k}


def contra(a, p):
    return bot.contra_aberta(a, [p]) is not None


class Conflitos(unittest.TestCase):
    def test_nomes_parecidos(self):
        for casa, fora in (("Manchester City", "Manchester United"), ("Los Angeles Lakers", "Los Angeles Clippers"), ("New York Knicks", "New Orleans Pelicans"),
                           ("Sheffield United", "Sheffield Wednesday"), ("Arsenal", "Chelsea")):
            x = lambda m, s: ap(m, s, casa, fora)
            casa_, fora_ = [x("h2h", casa), x("spreads", f"{casa} -1.5"), x("spreads", f"{casa} +3")], [x("h2h", fora), x("spreads", f"{fora} +1.5")]
            for a, b in itertools.product(casa_, fora_):
                self.assertTrue(contra(a, b) and contra(b, a), (a["selecao"], b["selecao"]))
            for a, b in itertools.permutations(casa_, 2):
                self.assertFalse(contra(a, b), (a["selecao"], b["selecao"]))
            self.assertTrue(contra(x("h2h", "Draw"), casa_[0]) and contra(fora_[0], x("h2h", "Draw")))

    def test_nome_escrito_de_outro_jeito(self):
        a, b = ap("h2h", "Philadelphia", "Charlotte Hornets", "Philadelphia 76ers"), ap("spreads", "Philadelphia 76ers -4.5", "Charlotte Hornets", "Philadelphia 76ers")
        self.assertFalse(contra(a, b))
        self.assertTrue(contra(a, ap("h2h", "Charlotte Hornets", "Charlotte Hornets", "Philadelphia 76ers")))

    def test_mercados_ligados(self):
        c, f = "Manchester City", "Manchester United"
        for a, b, sai in ((("escanteios_time", f"{f} Over 2.5"), ("escanteios", "Under 9.5"), True),       # Stoke x Wrexham, 26/12/2026
                          (("escanteios_1t", "Over 4.5"), ("escanteios", "Under 9.5"), True),
                          (("gols_1t", "Over 0.5"), ("totals", "Under 2.5"), True),
                          (("escanteios_time", f"{c} Over 5.5"), ("escanteios_time", f"{f} Under 4.5"), False),
                          (("escanteios_time", f"{c} Over 5.5"), ("escanteios_time", f"{c} Under 7.5"), True),
                          (("escanteios_time", f"{c} Over 5.5"), ("escanteios", "Over 9.5"), False),
                          (("totals", "Over 2.5"), ("escanteios", "Under 9.5"), False),                    # gols e escanteios são coisas diferentes
                          (("h2h", c), ("totals", "Under 2.5"), False)):
            minuto = 40
            self.assertEqual((contra(ap(*a, minuto=minuto), ap(*b)), contra(ap(*b, minuto=minuto), ap(*a))), (sai, sai), (a, b))

    def test_aposta_do_1o_tempo_nao_segura_o_2o(self):
        p = ap("escanteios_1t", "Under 4.5")
        self.assertTrue(contra(ap("escanteios", "Over 8.5", minuto=45), p))
        self.assertFalse(contra(ap("escanteios", "Over 8.5", minuto=46), p))
        self.assertFalse(contra(ap("totals", "Over 1.5", minuto=45, tipo="Intervalo"), ap("gols_1t", "Under 0.5")))

    def test_basquete(self):
        x = lambda m, s, **k: ap(m, s, "Toronto Raptors", "Houston Rockets", "Basquete", **{"minuto": "Q2 5:00", **k})
        self.assertTrue(contra(x("totals", "Over 231.5"), x("pontos_time", "Houston Rockets Under 114.5")))
        self.assertFalse(contra(x("pontos_time", "Toronto Raptors Over 110.5"), x("pontos_time", "Houston Rockets Under 114.5")))
        pre = x("pontos_time", "Houston Rockets Under 114.5", minuto=None)
        self.assertFalse(contra(x("totals", "Over 231.5"), pre))           # contra o pré-jogo quem decide é contra_pontos_pre
        for folga, forte in ((1, False), (5, True)):                       # exceção mantida pelo usuário (28/12/2026): com folga, sai com aviso
            a = x("totals", "Over 231.5", folga=folga, quartos=1)
            self.assertEqual(bot.contra_pontos_pre({}, a, [pre]), (pre, forte))
            self.assertEqual(bot.contra_pontos_pre({"aovivo_contra_pre_sombra": True}, a, [pre]), (pre, False))

    def test_basquete_contra_o_pre_em_sombra(self):
        """Até 15/01/2027 só anota, com filtro próprio para medir (pedido do usuário, 28/12/2026)."""
        import json
        import tempfile
        from pathlib import Path
        import aovivo
        import aovivo_nba
        real = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(real["aovivo_contra_pre_sombra"])
        x = lambda m, s, **k: dict(ap(m, s, "Toronto Raptors", "Houston Rockets", "Basquete", tipo="Total de pontos", liga="NBA", sport_key="basketball_nba", odd=1.9, odd_justa=1.8,
                                 ev=0.055, stake=100, stake_pct=0.01, detectada="2026-12-28T20:30:00+00:00", lucro=0.0, lucro_unidade=0.0, **k), casa="x", placar="", momento="")
        pre = x("pontos_time", "Houston Rockets Under 114.5", minuto=None)
        for sombra, folga, aberta, sai, filtro in ((True, 12, [pre], 0, ["pontos contra o pré-jogo, folga boa (sombra)"]), (True, 2, [pre], 0, ["pontos contra o pré-jogo, folga pequena"]),
                                                   (True, 12, [], 1, []), (False, 12, [pre], 1, [])):
            env, notas = [], []
            with tempfile.TemporaryDirectory() as t, mock.patch.multiple(aovivo, PLAN_AV=Path(t) / "a.json", PLAN_AV_CSV=Path(t) / "a.csv", PLAN_SO=Path(t) / "so.json", AVISADOS=Path(t) / "v.json"), \
                    mock.patch.object(aovivo_nba, "quase", lambda av, ch, l, f: notas.append(f)), mock.patch.object(bot, "ler_planilha", lambda: aberta), \
                    mock.patch.object(bot, "enviar", lambda c, l, push=None: env.append(l)):
                saiu = aovivo.despachar(dict(real, aovivo_contra_pre_sombra=sombra), [(x("totals", "Over 231.5", minuto="Q2 5:00", folga=folga, quartos=1.5), [("m", True)])], [])
            self.assertEqual((len(saiu), len(env), notas), (sai, sai, filtro), (sombra, folga))

    def test_encerrada_ou_de_outro_jogo_nao_conta(self):
        a = ap("h2h", "Manchester City")
        self.assertFalse(contra(a, ap("h2h", "Manchester United", resultado="perdeu")))
        self.assertFalse(contra(a, ap("h2h", "Manchester United", inicio="2026-12-30T20:00:00Z")))

    def test_tenis(self):
        x = lambda s, **k: ap("h2h", s, "Sinner J.", "Alcaraz C.", "Tênis", **k)
        saiu, salvo = [], {}
        for pre, vivo, al, n in (([], [], [x("Sinner J."), x("Alcaraz C.")], 1), ([], [x("Alcaraz C.")], [x("Sinner J.")], 0), ([dict(x("Alcaraz C."), mercado="spreads", selecao="Alcaraz C. +3.5")], [], [x("Sinner J.")], 0),
                                 ([], [x("Alcaraz C.", resultado="perdeu")], [x("Sinner J.")], 1), ([], [x("Sinner J.")], [x("Sinner J.")], 1)):
            with mock.patch.object(tenis, "checar_aovivo", lambda c, a: [(p, [("m", True)]) for p in al]), mock.patch.object(tenis, "_ler", lambda arq, padrao: list(pre if arq == tenis.PLAN else vivo)), \
                    mock.patch.object(tenis, "_salvar", lambda arq, p: salvo.update(n=len(p))), mock.patch.object(tenis.bot, "enviar", lambda *a, **k: saiu.append(1)), mock.patch.object(tenis.coletor, "somar", lambda *a: None):
                saiu.clear()
                self.assertEqual((tenis.rodar_aovivo({}, []), len(saiu), salvo["n"] - len(vivo)), (n, n, n))


if __name__ == "__main__":
    unittest.main()
