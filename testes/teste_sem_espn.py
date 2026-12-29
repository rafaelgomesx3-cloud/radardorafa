"""ESPN fora do modelo de 30/12: nenhuma consulta sai para ela; futebol pelo API-Football, NBA pela balldontlie (reserva: OddsPapi) e aviso ao dono."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import api_futebol
import aviso_dono
import balldontlie
import base_stats
import canto_limite
import coletor
import contexto
import espn
import fontes
import futebol_perfil
import oddspapi
import sem_espn

INI = "2027-01-04T20:00:00+00:00"
P = {"sport_key": "soccer_epl", "casa_time": "Arsenal", "fora_time": "Coventry City", "inicio": "2027-01-04T20:00:00Z", "evento_id": "k5"}


def fx(i=5, casa=(42, "Arsenal"), fora=(1346, "Coventry"), gols=(3, 1), meio=(1, 1), short="FT", extra=None, cheio=True, liga=39, quando=INI):
    s = lambda t, v: {"team": {"id": t}, "statistics": [{"type": k, "value": x} for k, x in zip(("Total Shots", "Shots on Goal", "Corner Kicks", "Fouls", "Ball Possession"), v)]}
    ev = lambda t, m, d="Normal Goal", tipo="Goal": {"time": {"elapsed": m, "extra": None}, "team": {"id": t}, "type": tipo, "detail": d, "comments": None}
    f = {"fixture": {"id": i, "date": quando, "referee": "M. Oliver, England", "status": {"short": short, "elapsed": 90}}, "league": {"id": liga, "season": 2026},
         "teams": {"home": {"id": casa[0], "name": casa[1]}, "away": {"id": fora[0], "name": fora[1]}}, "goals": {"home": gols[0], "away": gols[1]},
         "score": {"halftime": {"home": meio[0], "away": meio[1]}, "fulltime": {"home": gols[0] - (extra or (0, 0))[0], "away": gols[1] - (extra or (0, 0))[1]},
                   "extratime": {"home": (extra or (None,) * 2)[0], "away": (extra or (None,) * 2)[1]}}}
    if cheio:
        f.update(statistics=[s(casa[0], (15, 6, 7, 10, "61%")), s(fora[0], (5, 2, None, 12, "39%"))],
                 events=[ev(casa[0], 12), ev(fora[0], 40), ev(casa[0], 70), ev(fora[0], 80, "Own Goal"), ev(casa[0], 85, "Missed Penalty"), ev(fora[0], 88, "Yellow Card", "Card")],
                 lineups=[{"team": {"name": casa[1]}, "startXI": [{"player": {"name": "D. Raya"}}]}])
    return f


def jogo(i, casa, fora, q=(28, 30, 27, 29), r=(25, 26, 28, 27), fim=True, dia="2027-01-04T00:00:00.000Z"):
    j = {"id": i, "status": "Final" if fim else "3rd Qtr", "period": 4, "datetime": dia, "postseason": False, "home_team": {"id": casa[0], "full_name": casa[1]},
         "visitor_team": {"id": fora[0], "full_name": fora[1]}, "home_team_score": sum(q), "visitor_team_score": sum(r)}
    for l, v in (("home", q), ("visitor", r)):
        j.update({f"{l}_q{n + 1}": x for n, x in enumerate(v)})
    return j


class Base(unittest.TestCase):
    def setUp(self):
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        fontes.LIGADO[0] = True
        for d in (sem_espn._COPIA, fontes._COPIA, balldontlie._LESOES, balldontlie._COPIA, contexto._CACHE, contexto._NBA, oddspapi._PLACARES):
            d.clear()
            self.addCleanup(d.clear)
        self.saiu, self.rotas = [], []
        est = (dict(balldontlie._EST), dict(api_futebol._EST))
        self.addCleanup(lambda: (balldontlie._EST.clear(), balldontlie._EST.update(est[0]), api_futebol._EST.clear(), api_futebol._EST.update(est[1])))
        self.resp = {}

        def pegar(rota, essencial=False, **p):
            self.rotas.append((rota, p))
            r = self.resp.get(rota)
            return r(p) if callable(r) else r
        for m in (mock.patch.object(analista, "_abrir", lambda u, *a: self.saiu.append(u) or b"{}"), mock.patch.object(api_futebol, "pegar", pegar)):
            m.start()
            self.addCleanup(m.stop)


class Futebol(Base):
    def setUp(self):
        super().setUp()
        self.jogo = fx()
        self.resp["fixtures"] = lambda p: [self.jogo]

    def res(self, m, s):
        return analista.resultado_espn({**P, "mercado": m, "selecao": s})

    def test_resultado_de_cada_mercado(self):
        for m, s, r in (("h2h", "Arsenal", "ganhou"), ("totals", "Over 3.5", "ganhou"), ("totals", "Under 3.5", "perdeu"), ("gols_1t", "Over 1.5", "ganhou"), ("spreads", "Arsenal -1.5", "ganhou"),
                        ("btts", "Sim", "ganhou"), ("escanteios", "Over 6.5", "ganhou"), ("escanteios", "Under 7", "anulada"), ("chutes_gol", "Over 8.5", "perdeu")):
            self.assertEqual(self.res(m, s)[1], r, (m, s))
        self.assertEqual(self.saiu, [])

    def test_jogo_em_andamento_ou_adiado_fica_pendente(self):
        for short in ("2H", "HT", "PST", "SUSP", "ABD"):
            sem_espn._COPIA.clear()
            self.jogo = fx(short=short)
            self.assertIsNone(self.res("totals", "Over 1.5"), short)

    def test_prorrogacao_vale_so_os_90(self):
        self.jogo = fx(gols=(3, 1), meio=(1, 1), extra=(2, 0), short="AET")
        self.assertEqual(self.res("totals", "Over 2.5"), ("1 x 1 (90 min)", "perdeu"))

    def test_escanteio_vazio_dos_dois_nao_vira_zero(self):
        for t in self.jogo["statistics"]:
            t["statistics"][2]["value"] = None
        self.assertIsNone(self.res("escanteios", "Under 9.5"))

    def test_calendario_com_gol_contra_do_lado_certo(self):
        self.resp["fixtures"] = lambda p: [fx(cheio="ids" in p or "from" not in p)]
        with mock.patch.object(api_futebol, "ao_vivo", lambda ids: [fx()]):
            d = json.loads(analista._get("https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=202701&limit=1000"))
        j = base_stats.ler_fut(d["events"][0])
        self.assertEqual((j["c"]["min_gols"], j["f"]["min_gols"], j["f"]["amarelos"], j["f"]["escanteios"], j["dados"]), ([12, 70, 80], [40], 1, 0, True))
        self.assertIsNone(base_stats.conferir_fut(j))
        self.assertEqual(self.rotas[0][1]["season"], 2026)

    def test_tabela_e_arbitro_e_desfalques(self):
        e = lambda r, n, d: {"rank": r, "team": {"name": n}, "points": 40 - r, "description": d, "all": {"played": 19, "goals": {"for": 30, "against": 20}}}
        self.resp["standings"] = [{"league": {"standings": [[e(1, "Arsenal", "Promotion - Champions League (League phase)"), e(20, "Coventry", "Relegation - Championship")]]}}]
        self.assertEqual([(t["time"], t["zona"], t["pts"]) for t in contexto._tabela("soccer/eng.1")[0]], [("Arsenal", "+", 39), ("Coventry", "-", 20)])
        self.assertEqual(futebol_perfil.arbitro_do_jogo("soccer/eng.1", "a5"), "M. Oliver")
        self.resp["injuries"] = [{"player": {"name": "B. Saka", "type": "Missing Fixture", "reason": "Knock"}, "team": {"name": "Arsenal"}}, {"player": {"name": "X", "type": "Questionable", "reason": "Y"}, "team": {"name": "Coventry"}}]
        self.jogo = fx(short="NS", cheio=False)
        sem_espn._COPIA.clear()
        self.assertEqual(analista.coletar_espn(P)["lesoes"], ["Arsenal: B. Saka - Out (Knock)", "Coventry: X - Day-To-Day (Y)"])
        self.assertEqual(self.saiu, [])

    def test_falha_nao_volta_para_a_espn(self):
        self.resp = {}
        antes = espn.FALHAS[0]
        with self.assertRaises(coletor.EmDescanso):
            analista._get("https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings")
        for u in ("https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard", "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/x", "https://site.api.espn.com/apis/site/v2/sports/soccer/bra.2/scoreboard?dates=202612&limit=1000"):
            with self.assertRaises(coletor.EmDescanso):
                analista._get(u)
        self.assertEqual((self.saiu, espn.FALHAS[0] - antes), ([], 4))

    def test_chave_do_config_desliga_sozinha(self):
        """Programa que não leu a configuração (base_stats.py) também respeita a chave."""
        fontes.LIGADO[0] = False
        for texto, fora in (('{"fontes_diretas": false}', True), ('{"fontes_diretas": true}', False), ("{}", False)):
            with mock.patch.dict(espn._CONFIG, clear=True), mock.patch.object(espn.Path, "read_text", lambda *a, **k: texto):
                self.assertEqual(espn.desligada(), fora, texto)

    def test_no_radar_de_hoje_nada_muda(self):
        fontes.LIGADO[0] = False
        with mock.patch.dict(espn._CONFIG, {"v": False}), mock.patch.object(espn, "pegar", lambda u, a: a(u)):
            self.assertFalse(espn.desligada())
            analista._get("https://site.api.espn.com/apis/v2/sports/soccer/eng.1/standings")
        self.assertEqual(len(self.saiu), 1)


class NBA(Base):
    CASA, FORA = (10, "Golden State Warriors"), (13, "LA Clippers")

    def test_calendario_ficha_e_tabela(self):
        est = lambda t, pts: {"team": {"id": t}, "fgm": 40, "fga": 88, "fg3m": 14, "fg3a": 36, "ftm": 20 if t == 10 else 12, "fta": 24, "oreb": 10, "reb": 44, "ast": 25, "turnover": 12}
        def tudo(c):
            if c.startswith("/v1/games"):
                self.assertIn("start_date=2027-01-01&end_date=2027-01-31", c)
                return [jogo(7, self.CASA, self.FORA)]
            if c.startswith("/v1/stats"):
                return [est(10, 114), est(13, 106)]
            return [{"team": {"full_name": "LA Clippers", "conference": "West"}, "conference_rank": 9, "wins": 18, "losses": 17}]
        with mock.patch.object(balldontlie, "tudo", tudo):
            ev = json.loads(analista._get(f"{base_stats.API}basketball/nba/scoreboard?dates=202701&limit=1000"))["events"][0]
            j = base_stats.ler_nba(ev, json.loads(analista._get(f"{base_stats.API}basketball/nba/summary?event={ev['id']}")))
            self.assertIn("9º no Western Conf.", contexto.necessidade_nba("Los Angeles Clippers")["txt"])
        self.assertEqual((j["c"]["pts"], j["c"]["q"], j["f"]["pts"], j["fase"]), (114, [28, 30, 27, 29], 106, 2))
        self.assertIsNone(base_stats.conferir_nba(j))
        self.assertEqual(self.saiu, [])

    def test_resultado_com_reserva_do_oddspapi(self):
        p = {"sport_key": "basketball_nba", "mercado": "totals", "selecao": "Over 219.5", "casa_time": "Golden State Warriors", "fora_time": "Los Angeles Clippers", "inicio": "2027-01-04T00:00:00Z"}
        s = lambda a, b: {"participant1Score": a, "participant2Score": b}
        pontos = {"0": s(114, 106), "1": s(28, 25), "2": s(30, 26), "3": s(27, 28), "4": s(29, 27)}
        pedidos = []

        def get(c, **q):
            pedidos.append(c)
            return [{"fixtureId": "x1", "startTime": "2027-01-04T00:00:00Z", "participant1Name": "Golden State Warriors", "participant2Name": "Los Angeles Clippers"}] if c == "fixtures" else {"scores": pontos}
        with mock.patch.dict(os.environ, {"BALLDONTLIE_KEY": "x", "ODDSPAPI_KEY": "x"}), mock.patch.object(balldontlie, "_jogos", lambda d: None), mock.patch.object(oddspapi, "_get", get), \
             mock.patch.object(oddspapi, "_gravar", lambda d: None), mock.patch.object(oddspapi, "ler", lambda: {"uso": {}, "apostas": {}}), mock.patch.object(oddspapi.time, "sleep", lambda s: None):
            self.assertEqual(analista.resultado_espn(p), ("114 x 106", "ganhou"))
            self.assertEqual(analista.resultado_espn({**p, "mercado": "pontos_1t", "selecao": "Under 110.5"})[1], "ganhou")
            self.assertEqual(pedidos, ["fixtures", "scores"])                 # várias apostas do mesmo jogo: 1 consulta
            oddspapi._PLACARES.clear()
            pontos["0"] = s(115, 106)                                            # não fecha com os quartos: não vale
            self.assertIsNone(analista.resultado_espn(p))
        self.assertEqual(self.saiu, [])


class Troca(unittest.TestCase):
    def test_nba_continua_com_os_mesmos_jogos_e_times(self):
        velho = {"id": "401", "inicio": "2027-01-04T00:00Z", "c": {"id": "9", "time": "Golden State Warriors"}, "f": {"id": "12", "time": "LA Clippers"}}
        evs = [sem_espn._evento_nba(jogo(7, NBA.CASA, NBA.FORA)), sem_espn._evento_nba(jogo(8, NBA.FORA, NBA.CASA, dia="2027-01-06T00:00:00.000Z"))]
        base_stats.continuar_nba(evs, [velho])
        self.assertEqual([(e["id"], e["novo_id"]) for e in evs], [("401", "b7"), ("b8", "b8")])
        j = base_stats.mesmo_time_nba({"c": {"id": "b13", "time": "LA Clippers"}, "f": {"id": "b10", "time": "Golden State Warriors"}}, [velho])
        self.assertEqual((j["c"]["id"], j["f"]["id"]), ("12", "9"))

    def test_futebol_liga_os_times_pelos_jogos_em_comum(self):
        g = lambda i, d, c, f, gc, gf: {"id": i, "inicio": d, "c": {"id": c[0], "time": c[1], "gols": gc}, "f": {"id": f[0], "time": f[1], "gols": gf}}
        base = [g("401", "2026-12-20T15:00Z", ("382", "Manchester City"), ("393", "Nottingham Forest"), 2, 1), g("402", "2026-12-20T15:00Z", ("360", "Manchester United"), ("349", "AFC Bournemouth"), 2, 1)]
        novos = [g("a1", "2026-12-20T15:00Z", ("a50", "Manchester City"), ("a65", "Nottingham Forest"), 2, 1), g("a2", "2026-12-20T15:00Z", ("a33", "Manchester United"), ("a35", "Bournemouth"), 2, 1),
                 g("a3", "2026-12-29T15:00Z", ("a35", "Bournemouth"), ("a50", "Manchester City"), 0, 0), g("a4", "2026-12-29T17:00Z", ("a99", "Time Novo"), ("a33", "Manchester United"), 1, 0)]
        base_stats.continuar_fut(novos, base, {"eng.1": base})
        self.assertEqual([(n["id"], n["c"]["id"], n["f"]["id"]) for n in novos], [("401", "382", "393"), ("402", "360", "349"), ("a3", "349", "382"), ("a4", "a99", "360")])


class Aviso(Base):
    def test_dono_e_avisado_da_queda_e_da_volta(self):
        erro = mock.Mock(side_effect=urllib.error.HTTPError("u", 500, "x", {}, None))
        cartas = []
        with mock.patch.dict(os.environ, {"BALLDONTLIE_KEY": "x"}), mock.patch.object(balldontlie, "_abrir", erro):
            for _ in range(3):
                balldontlie._EST["ate"] = 0.0
                balldontlie._PEDIDAS.clear()
                balldontlie.dia_ao_vivo("2027-01-05")
                balldontlie.avisar(lambda t, x: cartas.append((t, x)))
            erro.side_effect, erro.return_value = None, {"data": []}
            balldontlie._EST["ate"] = 0.0
            balldontlie._PEDIDAS.clear()
            balldontlie.dia_ao_vivo("2027-01-05")
            balldontlie.avisar(lambda t, x: cartas.append((t, x)))
        self.assertEqual([t for t, _ in cartas], ["balldontlie parou de responder", "balldontlie voltou"])
        self.assertIn("OddsPapi", cartas[0][1])
        self.assertNotIn("ESPN", cartas[0][1])

    def test_robo_avisa_uma_vez_a_cada_6_horas(self):
        cartas = []
        with tempfile.TemporaryDirectory() as t, mock.patch.object(aviso_dono, "enviar", lambda a, b: cartas.append((a, b))):
            arq = Path(t) / "a.json"
            self.assertEqual(aviso_dono.fontes_paradas(arq), 0)
            balldontlie._EST.update(seguidas=1, motivo="HTTP 401")
            self.assertEqual((aviso_dono.fontes_paradas(arq), aviso_dono.fontes_paradas(arq)), (1, 0))
        self.assertIn("Confira a chave", cartas[0][1])


if __name__ == "__main__":
    unittest.main()
