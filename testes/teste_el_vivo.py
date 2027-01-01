"""EuroLeague do modelo de 30/12: placar do site oficial, alerta com odd mínima aos 30' e dos 33 aos 37', poucas consultas; tênis em pausa e teto do futebol."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import analista
import aovivo_nba
import bot
import el_vivo as e
import fontes
import linha_pre
import nba_perfil
import sem_preco

CFG = {**json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8")), "fontes_diretas": False, "basquete_atual": False, "so_fontes_pagas": False, "sem_odd_varias": True}
CASA, FORA = "Real Madrid", "Dubai Basketball"


def cab(minuto, a, b, **mais):
    s = round(minuto * 60)
    r = (600 - s % 600) % 600
    return {"Live": True, "GameTime": f"{s // 60:02d}:{s % 60:02d}", "RemainingPartialTime": f"{r // 60:02d}:{r % 60:02d}", "ScoreA": str(a), "ScoreB": str(b), **mais}


class Euro(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        e._AGENDA.update(t=-1e9, jogos=[])
        e._EST.update(falhas=0, ate=0.0)
        e._VOLTA.clear()
        e._FEITAS.clear()
        fontes.ligar(CFG)
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        self.ini, self.relogio = datetime.now(timezone.utc) - timedelta(minutes=80), 1000.0
        self.resp, self.lidas, self.msgs = cab(30, 61, 58), [], []
        jogo = {"gameCode": 195, "season": {"year": 2026}, "utcDate": f"{self.ini:%Y-%m-%dT%H:%M:%SZ}", "played": False, "local": {"club": {"name": CASA}}, "road": {"club": {"name": FORA}}}
        for m in (mock.patch.object(analista, "_euroleague_jogos", lambda: [jogo]), mock.patch.object(analista, "_get", self.ler), mock.patch.object(sem_preco, "ARQ", Path(tmp.name) / "sp.json"),
                  mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 20.0), mock.patch.object(linha_pre, "forca", lambda c, f: 6.0), mock.patch.object(e.time, "monotonic", lambda: self.relogio),
                  mock.patch.object(bot, "enviar", lambda c, l, push=None: self.msgs.append("\n".join(x for x, _ in l)))):
            m.start()
            self.addCleanup(m.stop)

    def ler(self, url, *a):
        self.lidas.append(url)
        if isinstance(self.resp, Exception):
            raise self.resp
        return json.dumps(self.resp).encode()

    def volta(self, minuto=None, a=61, b=58, depois=30, **mais):
        if minuto is not None:
            self.resp = cab(minuto, a, b, **mais)
        self.assertEqual(aovivo_nba.checar(CFG, [], {}, "euroleague"), [])
        self.relogio += depois

    def test_varias_odds_nao_vao_ao_telegram(self):
        self.assertIs(json.loads((apoio.RAIZ / "config.json").read_text(encoding="utf-8"))["sem_odd_varias"], False)      # usuário, 31/12/2026: "não precisa várias odds"
        with mock.patch.dict(CFG, {"sem_odd_varias": False}):
            self.volta(30)
            self.volta(30)
        self.assertEqual((self.msgs, len(sem_preco.ler())), ([], 4))           # só anotado, para medir

    def test_fim_do_terceiro_quarto(self):
        self.volta(30)
        self.volta(30)
        self.assertEqual(len(self.msgs), 1)
        m = self.msgs[0]
        for x in ("SEM PREÇO", "fim do 3º quarto", "Handicap", "Pontos de um time", f"{CASA} 61x58 {FORA}", "não entre"):
            self.assertIn(x, m)
        regs = sem_preco.ler()
        self.assertEqual([r["mercado"] for r in regs], ["spreads", "spreads", "pontos_time", "pontos_time"])
        for r in regs:
            self.assertAlmostEqual(r["odd_minima"], 1.10 / r["prob"], delta=.02)
            self.assertTrue(1.6 <= r["odd_minima"] <= 2.2, r)
        self.assertAlmostEqual(regs[2]["projecao"], 81, delta=2)     # 61 + 20

    def test_linhas_na_ordem_e_com_minima_crescente(self):
        for itens in e.contas(CFG, CASA, FORA, 30, 61, 58).values():
            for _, ls, *_ in itens:
                self.assertGreaterEqual(len(ls), 3)
                self.assertEqual([x[1] for x in ls], sorted(x[1] for x in ls))

    def test_duas_mensagens_no_maximo(self):
        for q in (29.5, 30, 31, 32.5, 33.2, 34, 36.5, 37.5, 39):
            self.volta(q, depois=120)
        self.assertEqual(len(self.msgs), 2)
        n = len(self.lidas)
        self.volta(39.5)
        self.assertEqual(len(self.lidas), n)                          # depois dos 37' não consulta mais

    def test_espera_o_relogio_do_jogo(self):
        """Aos 20' faltam pelo menos 10 min de verdade para os 30': nenhuma consulta até lá."""
        self.volta(20, depois=300)
        self.volta(depois=310)
        self.assertEqual(len(self.lidas), 1)
        self.volta(30)
        self.assertEqual((len(self.lidas), len(self.msgs)), (2, 1))

    def test_nao_alerta(self):
        self.volta(30, 80, 55)                                        # jogo decidido
        e._FEITAS.clear(); e._VOLTA.clear()
        self.volta(30, RemainingPartialTime="04:00")                  # os dois relógios não combinam
        e._FEITAS.clear(); e._VOLTA.clear()
        self.volta(30, GameTime="")
        with mock.patch.object(linha_pre, "forca", lambda c, f: None):
            e._FEITAS.clear(); e._VOLTA.clear()
            self.volta(30)
        self.assertEqual(self.msgs, [])

    def test_recusa_para_de_consultar(self):
        self.resp = urllib.error.HTTPError("u", 403, "não", {}, None)
        for _ in range(5):
            self.volta(depois=100)
        self.assertEqual(len(self.lidas), 1)

    def test_jogo_que_nao_comecou_nao_e_lido(self):
        self.ini = datetime.now(timezone.utc)
        e._AGENDA.update(t=self.relogio, jogos=[(195, 2026, datetime.now(timezone.utc) - timedelta(minutes=20), CASA, FORA)])
        self.volta(30)
        self.assertEqual(self.lidas, [])

    def test_relogio_em_minutos_cheios(self):
        """Respostas reais de 29/12/2026: GameTime só traz o minuto cheio."""
        r = lambda jogo, resta: e.placar({"GameTime": jogo, "RemainingPartialTime": resta, "ScoreA": "87", "ScoreB": "101"})
        for jogo, resta, seg in (("36:00", "03:01", 2219), ("37:00", "02:47", 2233), ("23:00", "06:22", 1418), ("27:00", "02:15", 1665), ("30:00", "10:00", 1800),
                                 ("30:00", "00:00", 1800), ("40:00", "00:00", 2400), ("36:00", "02:58", 2222), ("00:00", "10:00", 0)):
            self.assertAlmostEqual(r(jogo, resta)[0] * 60, seg, msg=(jogo, resta))
        for jogo, resta in (("30:00", "04:00"), ("40:00", "05:00"), ("41:00", "03:30"), ("", "00:00"), ("35:00", "11:00")):   # não combinam, prorrogação ou vazio
            self.assertIsNone(r(jogo, resta), (jogo, resta))

    def test_resultado(self):
        self.volta(30)
        g = {"played": True, "utcDate": f"{self.ini:%Y-%m-%dT%H:%M:%SZ}", "date": "", "local": {"club": {"name": CASA}, "score": 90, "partials": {}}, "road": {"club": {"name": FORA}, "score": 70, "partials": {}}}
        with mock.patch.object(analista, "_euroleague_jogos", lambda *a: [g]):
            self.assertEqual(sem_preco.liquidar(datetime.now(timezone.utc) + timedelta(hours=3)), 4)
        self.assertEqual([r["resultado"] for r in sem_preco.ler()], ["ganhou", "perdeu", "ganhou", "perdeu"])


class Resto(unittest.TestCase):
    def test_tenis_em_pausa_so_no_modelo_novo(self):
        novo, velho = {"fontes_diretas": False, "tenis_ativo": True}, {"fontes_diretas": True, "tenis_ativo": True}
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        fontes.ligar(novo)
        fontes.ligar(velho)
        self.assertEqual((novo["tenis_ativo"], velho["tenis_ativo"]), (False, True))

    def test_teto_do_futebol(self):
        agora = datetime.now(timezone.utc)
        ap = lambda i, ev, reg: {"esporte": "Futebol", "evento_id": i, "mercado": "totals", "selecao": "Over 2.5", "inicio": (agora + timedelta(hours=1)).isoformat(), "resultado": "pendente", "ev": ev,
                                 "registrada": reg, "jogo": f"{i} x b", "casa_time": str(i), "fora_time": "b"}
        plan = [ap(i, .02, "antes") for i in range(5)] + [ap(10 + i, .03 + i / 100, agora.isoformat()) for i in range(4)]
        with mock.patch.object(bot, "anotar_cortadas", lambda ps, m: None):
            self.assertEqual(bot.mais_fortes_futebol(plan, {"futebol_max_dia": 7}, agora), (plan, set()))   # radar de hoje: nada muda
            self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
            fontes.LIGADO[0] = True
            fica, fora = bot.mais_fortes_futebol(plan, {"futebol_max_dia": 7}, agora)
        self.assertEqual([p["evento_id"] for p in fica], [0, 1, 2, 3, 4, 12, 13])
        self.assertEqual({k[0] for k in fora}, {10, 11})


    def test_fim_de_semana_por_periodo(self):
        """5 de manhã, 5 à tarde e 3 à noite no sábado e no domingo; a vaga que sobra fica vazia (usuário, 01/01/2027)."""
        agora, cfg = datetime.now(timezone.utc), {"futebol_max_dia": 7, "futebol_fim_semana": {"manha": 5, "tarde": 5, "noite": 3}, "futebol_meio_semana": {"tarde": 5, "noite": 3, "noite_desde": 17, "jogos_min": 8}}
        horas = {"manha": "12:00", "tarde": "17:00", "noite": "23:00"}

        def roda(dia, **n):
            plan = [{"esporte": "Futebol", "evento_id": f"{k}{i}", "mercado": "totals", "selecao": "Over 2.5", "inicio": f"2027-01-{dia}T{h}:00Z", "resultado": "pendente", "ev": (50 - i) / 1000 + b,
                     "registrada": agora.isoformat()} for k, h, b in (("manha", horas["manha"], 0), ("tarde", horas["tarde"], .1), ("noite", horas["noite"], 0)) for i in range(n.get(k, 0))]
            fica, _ = bot.mais_fortes_futebol(plan, cfg, agora)
            return [sum(p["evento_id"].startswith(k) for p in fica) for k in ("manha", "tarde", "noite")], sum(bool(p.get("alem_das_7")) for p in fica)
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        fontes.LIGADO[0] = True
        cheia = [True]
        with mock.patch.object(bot, "anotar_cortadas", lambda ps, m: None), mock.patch.object(bot, "jogos_futebol_dia", lambda d: 9 if cheia[0] else 4):
            self.assertEqual(roda("02", manha=8, tarde=26, noite=6), ([5, 5, 3], 6))      # a tarde, com valor maior, não toma as vagas das outras
            self.assertEqual(roda("02", manha=2, tarde=26), ([2, 5, 0], 0))               # sem jogo à noite, as 3 não passam para a tarde
            self.assertEqual(roda("03", manha=1, tarde=3), ([1, 3, 0], 0))                # não completa com nada
            self.assertEqual(roda("04", tarde=10), ([0, 7, 0], 0))                        # segunda: as 7 de sempre
            horas.update(tarde="17:45", noite="20:00")                                    # Champions: 14h45 e 17h de Brasília
            self.assertEqual([roda(d, tarde=9, noite=9)[0] for d in ("19", "20", "21")], [[0, 5, 3], [0, 5, 3], [0, 7, 0]])     # terça, quarta e quinta
            self.assertEqual(roda("19", manha=4, tarde=3)[0], [2, 3, 0])                  # a manhã conta na tarde
            cheia[0] = False
            self.assertEqual(roda("19", tarde=9, noite=9)[0], [0, 7, 0])                  # terça comum: as 7 de sempre


    def test_arabia_tem_3_vagas_proprias(self):
        """Até 3 por dia, sem usar as vagas das outras ligas (usuário, 01/01/2027). A que já está no site conta e fica."""
        agora, sa = datetime.now(timezone.utc), "soccer_saudi_arabia_pro_league"
        ap = lambda i, ev, sk, reg=None: {"esporte": "Futebol", "sport_key": sk, "evento_id": i, "mercado": "totals", "selecao": "Over 2.5", "inicio": "2027-01-04T13:00:00Z", "resultado": "pendente", "ev": ev,
                                          "registrada": reg or agora.isoformat()}
        plan = [ap(i, .03, "soccer_epl") for i in range(8)] + [ap("sa1", .05, sa), ap("sa2", .02, sa), ap("sa3", .04, sa), ap("antes", .02, sa, "antes")]
        self.addCleanup(fontes.LIGADO.__setitem__, 0, False)
        fontes.LIGADO[0] = True
        with mock.patch.object(bot, "anotar_cortadas", lambda ps, m: None):
            fica, fora = bot.mais_fortes_futebol(plan, {"futebol_max_dia": 7, "futebol_vagas_liga": {sa: 3}}, agora)
        self.assertEqual([p["evento_id"] for p in fica], [*range(7), "sa1", "sa3", "antes"])
        self.assertEqual({k[0] for k in fora}, {7, "sa2"})
        self.assertFalse(any(p.get("alem_das_7") for p in fica))


class Minimo(unittest.TestCase):
    def test_sobe_dos_34_em_diante(self):
        cfg = {"el_gatilho_ev": .03, "el_gatilho_ev_fim": .05}
        self.assertEqual([e._minimo(cfg, d) for d in (30, 33.9, 34, 37)], [.03, .03, .05, .05])
        self.assertEqual(e._minimo({}, 36), .03)


if __name__ == "__main__":
    unittest.main()
