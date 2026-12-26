"""Fim do mês: OddsPapi e The Odds API grátis gastam a cota até o dia 1º, nos melhores momentos, sem tocar na do mês novo."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import acompanhar
import bot
import cobertura
import confirmar
import lote
import varredura as v

CFG = json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))
U = lambda *a: datetime(*a, tzinfo=timezone.utc)
# início dos jogos (Brasília) de 26 a 31/12/2026, pela ESPN, em 26/12: NBA e Premier League
NBA = {26: (15, 17.5, 19, 20, 21, 22, 22), 27: (.5, 17.5, 20, 20, 20, 20, 20, 21, 21, 22, 22.5, 23, 23), 28: (21.5, 22, 23), 29: (.5, 21, 21, 21, 22, 22, 22),
       30: (0, 0, .5, 21, 21.5, 22, 23, 23), 31: (0, 15, 17, 17, 17, 18, 20, 22, 22, 23)}
EPL = {26: (9.5, 12, 12, 12, 12, 14.5, 17), 27: (11, 13.5, 16), 29: (16.5, 16.5, 17.25), 30: (16.5,) * 5 + (17.25,) * 2}
inis = lambda g: [U(2026, 12, d) + timedelta(hours=h + 3) for d, hs in g.items() for h in hs]


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        for alvo, nome, valor in ((bot, "BTTS_USO", Path(t.name) / "b.json"), (confirmar, "ARQ", Path(t.name) / "c.json"),
                                  (confirmar, "_COTA", {"ate": 0.0, "pago": None, "gratis": 40}), (confirmar, "_PAUSA", {"ate": 0.0}), (confirmar, "_EVENTOS", {}),
                                  (lote, "LOTES", {}), (lote, "_RITMO", {"ate": -1e9, "v": None}), (acompanhar, "JOGOS", {})):
            p = mock.patch.object(alvo, nome, valor)
            p.start()
            self.addCleanup(p.stop)
        bot.BTTS_USO.write_text('{"dia": "2026-12-23", "usadas": 3, "jogos": [], "pre_gasto": 3}', encoding="utf-8")


class OddsPapi(Base):
    def test_dezembro_acaba_e_prefere_hora_com_jogo(self):
        jogos, sobras, perto, longe = inis(NBA) + inis(EPL), [], [], []
        for s in range(30):
            random.seed(s)
            resta, t = 174, U(2026, 12, 26, 12, 7)
            while t < U(2027, 1, 1):
                if t.hour % 2 == 1 and t.minute == 7:
                    resta -= min(resta, random.choice((0, 1, 1)))  # buscas e revisões do bot
                if t.hour in v.HORAS_UTC and random.random() > .1:  # 10% das varreduras puladas
                    for volta in range(3):
                        g = min(v.parte(resta, t, random.random, [i for i in jogos if i < t + timedelta(hours=36)]), 1 if t.day in (28, 31) else 2)
                        resta -= g
                        (perto if sum(t < i <= t + timedelta(hours=4) for i in jogos) >= 4 else longe).append(g)
                        if not v.repetir(resta, t):
                            break
                t += timedelta(minutes=30)
            sobras.append(resta)
        media = sum(sobras) / len(sobras)
        print("OddsPapi, dezembro: sobra média", round(media, 1), "pior", max(sobras), "| por varredura: jogo perto", round(sum(perto) / len(perto), 2), "longe", round(sum(longe) / len(longe), 2))
        self.assertLessEqual(max(sobras), 2)
        self.assertGreater(sum(perto) / len(perto), 1.5 * sum(longe) / len(longe))

    def test_janeiro_varre_desde_o_comeco(self):
        self.assertGreater(v.parte(250, U(2027, 1, 1, 11, 7), lambda: 0.0), 0)
        self.assertFalse(v.repetir(200, U(2027, 1, 30, 12)))
        self.assertFalse(v.repetir(250, U(2027, 1, 1, 0, 5)))  # já é a cota do mês novo


class OddsApi(Base):
    def teto(self, cota, usadas, dia, usada_mes, agora):
        return bot.creditos_vivo(CFG, cota, usadas, dia, usada_mes, agora)

    def test_parte_do_dia(self):
        self.assertEqual(self.teto(278, 0, date(2026, 12, 26), 222, U(2026, 12, 26, 15)), 40)
        self.assertEqual(self.teto(200, 0, date(2026, 12, 29), 300, U(2026, 12, 29, 15)), 64)
        self.assertEqual(self.teto(90, 10, date(2026, 12, 31), 410, U(2026, 12, 31, 18)), 100)  # último dia: tudo

    def test_noite_da_virada_nao_gasta_janeiro(self):
        # 22h de 31/12: cota nova (500, 5 usados); a noite já gastou 60 da velha
        t = self.teto(495, 65, date(2026, 12, 31), 5, U(2027, 1, 1, 1))
        self.assertEqual(t, 60 + 500 // 31 - 3)
        self.assertEqual(self.teto(495, 5, date(2027, 1, 1), 5, U(2027, 1, 1, 15)), 500 // 31 - 3)
        self.assertEqual(cobertura.dia_da_cota(U(2027, 1, 1, 1)), date(2027, 1, 1))
        self.assertEqual(cobertura.dia_da_cota(U(2026, 12, 31, 23)), date(2026, 12, 31))
        self.assertEqual(cobertura.dia_da_cota(U(2026, 12, 30, 1)), date(2026, 12, 29))

    def test_reserva_das_confirmacoes(self):
        A = U(2026, 12, 26, 23)
        self.assertEqual(lote.reserva(CFG, {"usadas": 0}, A), 12)
        self.assertEqual(lote.reserva(CFG, {"usadas": 14, "lote": {"basketball_nba": 8}}, A), 6)
        self.assertEqual(lote.reserva(CFG, {"usadas": 40}, A), 0)
        self.assertEqual(lote.reserva(CFG, {"usadas": 0}, U(2026, 12, 31, 19)), 0)
        self.assertFalse(lote.ultimo_dia(U(2026, 12, 31, 3)))  # ainda é a noite do dia 30
        self.assertFalse(lote.ultimo_dia(U(2027, 1, 1, 1)))

    def test_dezembro_acaba(self):
        """Simula os 6 dias, volta a volta: confirmações pelo que se viu até aqui e lote nos intervalos e fins de quarto."""
        agenda, sobras = {"basketball_nba": ("Basquete", inis(NBA))}, []  # sem contar o futebol, que gasta só em jogo escolhido
        for s in range(3):
            random.seed(s)
            cota, uso, ult, t, por_dia, seg = 278, {"dia": "", "usadas": 0}, {}, U(2026, 12, 26, 15), {}, {}
            while t < U(2027, 1, 1):
                dia = (t - timedelta(hours=9)).date()
                if uso["dia"] != dia.isoformat():
                    uso, conf = {"dia": dia.isoformat(), "usadas": 0, "lote": {}}, random.choice((3, 10, 23))
                vivos = {sk: [i for i in x if timedelta() < t - i < timedelta(hours=lote.DURA[e])] for sk, (e, x) in agenda.items()}
                if any(vivos.values()):
                    teto = self.teto(cota, uso["usadas"], dia, 500 - cota, t)
                    if uso["usadas"] - sum(uso["lote"].values()) < conf and random.random() < .04 and uso["usadas"] < teto and cota:
                        uso["usadas"] += 1
                        cota -= 1
                    if t.minute % 20 == 0 or not seg:  # o monitor refaz a cada minuto; aqui basta a cada 20
                        seg = lote.calcular(CFG, uso, teto, {k: (e, [i for i in x if t - timedelta(hours=3) < i < t + timedelta(hours=24)]) for k, (e, x) in agenda.items()}, t)["seg"]
                    for sk, x in vivos.items():
                        nba, m = sk.endswith("nba"), [(t - i).total_seconds() / 60 for i in x]
                        calmo = any(33 < k < 36 or 68 < k < 83 or 115 < k < 118 for k in m) if nba else any(47 < k < 62 for k in m)
                        calmo = calmo or (nba and lote.ultimo_dia(t) and x and random.random() < .5)
                        custo = len(lote.MERCADOS[agenda[sk][0]])
                        if calmo and sk in seg and (t - ult.get(sk, U(2026, 1, 1))).total_seconds() >= seg[sk] and teto - uso["usadas"] - lote.reserva(CFG, uso, t) >= custo and cota >= custo:
                            ult[sk], cota = t, cota - custo
                            uso["usadas"] += custo
                            uso["lote"][sk] = uso["lote"].get(sk, 0) + custo
                    por_dia[f"{dia:%d}"] = uso["usadas"]
                t += timedelta(minutes=2)
            sobras.append(cota)
        print("The Odds API, dezembro: sobra", sobras, "| por dia", por_dia)
        self.assertLessEqual(max(sobras), 6)
        self.assertLess(por_dia["31"], 80)  # não deixa tudo para a última hora

    def consulta(self, **k):
        n = datetime.now(timezone.utc)
        ini, q = lote.z(n - timedelta(hours=1)), []
        ev = {"id": "e1", "home_team": "Boston Celtics", "away_team": "Miami Heat", "commence_time": ini}

        def get(c, p):
            q.append(c)
            if c == "/sports":
                return [], "278", "222"
            if c.endswith("/events"):
                return ([ev] if "nba" in c else []), None, None
            mk = [{"key": "totals", "last_update": lote.z(n), "outcomes": [{"name": x, "point": 226.5, "price": 1.95} for x in ("Over", "Under")]}]
            return [{**ev, "bookmakers": [{"key": "pinnacle", "markets": mk}]}], "276", "224"
        with mock.patch.object(bot, "_get", get), mock.patch.object(lote.time, "sleep", lambda s: None):
            r = acompanhar.basquete({**CFG, "api_key": "x", **k.pop("cfg", {})}, "basketball_nba", {"id": 7, "homeName": "Boston Celtics", "awayName": "Miami Heat", "start": ini}, **k)
        return r, sum(c.endswith("/odds") for c in q)

    def test_so_gasta_na_hora_boa(self):
        p = mock.patch.object(lote, "ultimo_dia", lambda t: False)
        p.start()
        self.assertEqual(self.consulta()[1], 0)                                 # bola rolando
        self.assertEqual(self.consulta(parado=True)[1], 0)                      # falta: só no último dia
        self.assertEqual(self.consulta(calmo=True, idade_copia=30)[1], 0)       # cópia grátis ainda nova
        self.assertEqual(self.consulta(calmo=True, idade_copia=300, cfg={"lote_gratis": False})[1], 0)
        lote._RITMO.update(ate=-1e9, v=None)  # no monitor ele vence a cada minuto
        r, n = self.consulta(calmo=True, idade_copia=300, cfg={"lote_gratis_reserva": 0})
        self.assertEqual(n, 1)
        self.assertIn(226.5, r["totals"])
        self.assertEqual(confirmar._uso()["usadas"], 2)
        r, n = self.consulta(calmo=True, idade_copia=300)                       # logo depois: usa a mesma leitura
        self.assertTrue(r and n == 0)
        p.stop()
        with mock.patch.object(lote, "ultimo_dia", lambda t: True):
            self.assertTrue(lote.hora_boa(False, True, 300))
            self.assertFalse(lote.hora_boa(False, False, 300))


if __name__ == "__main__":
    unittest.main()
