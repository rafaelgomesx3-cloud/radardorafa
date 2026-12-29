"""Usuário, 29/12/2026: em dia de EuroLeague e NBA, até 7 dicas de pré-jogo no TOTAL (as da escalação contam nas 7).
É exceção: em dia de uma liga só são 3 antes da escalação + 2 depois."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import bot
import nba_pre

CFG = json.loads((Path(bot.__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
AGORA = datetime(2026, 12, 29, 15, tzinfo=timezone.utc)
LETRAS = "ABCDEFGHIJKLMNOP"


def aposta(i, ev, busca="", registrada=AGORA, so_nba=False):
    a, b = LETRAS[i] * 6, LETRAS[i].lower() * 2 + "zzzz"
    liga = "basketball_euroleague" if i < 4 and not so_nba else "basketball_nba"
    return {"evento_id": i, "esporte": "Basquete", "sport_key": liga, "jogo": f"{a} x {b}", "casa_time": a, "fora_time": b, "inicio": "2026-12-29T23:00:00Z", "mercado": "totals", "selecao": "Over 220.5",
            "resultado": "pendente", "ev": ev, "ev_pinnacle": ev, "odd": 1.9, "stake": 100, "stake_pct": .01, "busca": busca, "registrada": registrada.isoformat()}


class MaxDia(unittest.TestCase):
    def escolher(self, plan, lidas=None, agenda=None):
        with mock.patch.object(bot, "anotar_cortadas"), mock.patch.object(nba_pre, "_ler", return_value=lidas or {}), mock.patch.dict(nba_pre._AGENDA, agenda or {}, clear=True):
            return bot.mais_fortes_basquete(plan, CFG, AGORA, AGORA)[0]

    def test_sete_no_total_pelas_de_maior_valor(self):
        fica = self.escolher([aposta(i, .04 + i / 200) for i in range(10)])
        self.assertEqual(sorted(p["evento_id"] for p in fica), list(range(3, 10)))

    def test_escalacao_nao_passa_de_sete(self):
        antigas = [aposta(i, .06, registrada=datetime(2026, 12, 29, 12, tzinfo=timezone.utc)) for i in range(6)]
        fica = self.escolher(antigas + [aposta(i, .08, "pos_escalacao") for i in range(6, 9)])
        self.assertEqual(len(fica), 7)
        self.assertEqual(sum(p["busca"] == "pos_escalacao" for p in fica), 1)

    def test_uma_liga_so_tres_antes_e_duas_depois(self):
        plan = [aposta(i, .05, so_nba=True) for i in range(8)] + [aposta(i, .05, "pos_escalacao", so_nba=True) for i in range(8, 12)]
        fica = self.escolher(plan)
        self.assertEqual((len(fica), sum(p["busca"] == "pos_escalacao" for p in fica)), (5, 2))
        self.assertEqual(len(self.escolher(plan[:8])), 3)

    def test_duas_ligas_mesmo_com_dicas_de_uma_so(self):
        plan = [aposta(i, .05, so_nba=True) for i in range(8)]
        euro = "basketball_euroleague"
        self.assertEqual(len(self.escolher(plan, lidas={euro: {"dia": "2026-12-29", "feitas": [{"jogos": [1]}]}})), 7)
        self.assertEqual(len(self.escolher(plan, agenda={euro: (0, [{"commence_time": "2026-12-29T17:45:00Z"}], 0)})), 7)
        self.assertEqual(len(self.escolher(plan, lidas={euro: {"dia": "2026-12-28", "feitas": [{"jogos": [1]}]}})), 3)

    def test_e_teto_nao_meta(self):
        self.assertEqual(len(self.escolher([aposta(1, .05), aposta(5, .05)])), 2)


if __name__ == "__main__":
    unittest.main()
