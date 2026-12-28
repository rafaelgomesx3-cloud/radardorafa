"""EuroLeague: a vantagem esperada antes do jogo (Pinnacle guardada ou força dos times) e o alerta de handicap que sai dela."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import acompanhar
import analista
import aovivo_nba as n
import coletor
import linha_pre
import nba_perfil
import nomes
import projecao
import sincronia

CFG = json.load(open("config.json", encoding="utf-8"))
AGORA = datetime.now(timezone.utc)
CASA, FORA = "Real Madrid", "Olympiacos"
TIMES = {CASA: 6, FORA: -2, "Paris": 0, "Milano": -4}


def temporada(voltas=4):
    """Todos contra todos, ida e volta: a diferença é exatamente mando 4 + força."""
    return [["2026-11-01", c, f, [20, 20, 20, 20 + 4 + TIMES[c] - TIMES[f]], [20, 20, 20, 20]] for _ in range(voltas) for c in TIMES for f in TIMES if c != f]


class LinhaPre(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.jogos = temporada()
        for alvo, nome, v in ((linha_pre, "ARQ", Path(t.name) / "l.json"), (nba_perfil, "_jogos", lambda liga="nba": self.jogos), (nba_perfil, "_time", lambda nome, liga="nba": (None, nome)), (linha_pre, "_forca", {})):
            p = mock.patch.object(alvo, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def test_guarda_a_linha(self):
        g, ini = linha_pre.guardar, AGORA + timedelta(hours=5)
        g(7, ini, {-6.5: {"home": 1.9, "away": 1.92}, -9.5: {"home": 2.4, "away": 1.6}})
        self.assertEqual(linha_pre.euroleague(7, CASA, FORA), (6.5, linha_pre.PINNACLE))
        g(7, ini, {-7.5: {"home": 1.9, "away": 1.92}})  # a última antes do jogo é a que vale
        g(8, AGORA - timedelta(minutes=5), {3.5: {"home": 1.9, "away": 1.92}})  # já começou: não é mais linha pré-jogo
        g(9, ini, {})
        g(10, ini, {3.5: {"home": 1.9}})
        self.assertEqual(list(linha_pre._ler()), ["7"])
        self.assertEqual(linha_pre.euroleague(7, CASA, FORA)[0], 7.5)
        d = linha_pre._ler()
        d["1"] = {"linha": 2, "inicio": (AGORA - timedelta(days=3)).isoformat()}
        linha_pre.ARQ.write_text(json.dumps(d), encoding="utf-8")
        g(11, ini, {3.5: {"home": 1.9, "away": 1.92}})
        self.assertEqual(sorted(linha_pre._ler()), ["11", "7"])  # antigos saem
        linha_pre.ARQ.write_text("{estragado", encoding="utf-8")
        self.assertEqual(linha_pre.euroleague(7, CASA, FORA)[1], linha_pre.FORCA)

    def test_forca(self):
        mando, r = linha_pre.calcular(temporada(200))
        self.assertAlmostEqual(mando, 4)
        self.assertAlmostEqual(r[CASA][0] - r[FORA][0], 8, delta=0.1)
        poucos = linha_pre.forca(CASA, FORA)
        self.assertTrue(4 < poucos < 12)  # puxada para o mando
        self.assertAlmostEqual(linha_pre.forca(FORA, CASA), 8 - poucos)  # invertido: mando 4 dos dois lados
        self.assertEqual(linha_pre.euroleague(1, "Time Novo", FORA), (None, None))
        self.jogos = temporada(2)
        self.assertEqual(linha_pre.euroleague(1, CASA, FORA), (None, None))  # começo da temporada

    def test_conta_em_40_minutos(self):
        d = projecao.diferenca
        for r48, r40 in ((24, 20), (36, 30), (4.8, 4)):
            self.assertAlmostEqual(d(9, -4, r48), d(9, -4, r40, 40))

    def rodar(self, cfg=CFG):
        """Mandante favorito por 6,5 perde de 30 x 40 no intervalo; Unibet dá +8,5. Antiga: perde de 15 (barra); nova: de 4 (aposta)."""
        ev = {"event": {"id": 7, "homeName": CASA, "awayName": FORA, "start": AGORA.strftime("%Y-%m-%dT%H:%M:%SZ")},
              "liveData": {"matchClock": {"minute": 20, "second": 0, "running": False, "periodId": "Q2"}, "score": {"home": "30", "away": "40"}}}
        pin = {(CASA, FORA): {"totals": {}, "spreads": {8.5: {"home": 1.85, "away": 1.97}}, "h2h": {}, "times": {"home": {}, "away": {}}}}
        quase = []
        with mock.patch.object(coletor, "_json", lambda *a, **k: {"events": [ev]}), mock.patch.object(sincronia, "lista_vazia", lambda u: False), mock.patch.object(n, "pinnacle_nba", lambda *a: pin), \
                mock.patch.dict(n.IDADE_PIN, {"s": 10, "placar": 10}), mock.patch.object(sincronia, "diferenca", lambda *a: 10), mock.patch.object(sincronia, "adiantar", lambda *a: None), \
                mock.patch.object(coletor, "kambi_ofertas", lambda x, url=None: {"h2h": {}, "totals": {}, "spreads": {8.5: {"home": 2.02, "away": 1.8}}, "parciais": {}}), mock.patch.object(acompanhar, "basquete", lambda *a: None), \
                mock.patch.object(n, "quase", lambda av, ch, l, f: quase.append(dict(l, filtro=f))), mock.patch.object(analista, "_get", mock.Mock(side_effect=OSError)), \
                mock.patch.object(n.contexto, "necessidade_euroleague", lambda t: None), mock.patch.object(nba_perfil, "esperado_time", lambda *a, **k: 20.0), mock.patch.object(nba_perfil, "q4_info", lambda *a: None):
            al = n.checar(cfg, [], {}, "euroleague")
        return {p["selecao"]: p for p, _ in al}, {p["selecao"]: p for p in quase}

    def test_alerta(self):
        sel = f"{CASA} +8.5"
        al, _ = self.rodar()  # sem linha guardada: força dos times
        self.assertEqual((al[sel]["linha_pre_fonte"], al[sel]["regra_proj"], al[sel]["aceita_antiga"]), (linha_pre.FORCA, "nova", False))
        self.assertIn("(placar + força dos times)", al[sel]["momento"])
        linha_pre.guardar(7, AGORA + timedelta(hours=5), {-6.5: {"home": 1.9, "away": 1.92}})
        al, _ = self.rodar()
        self.assertEqual((al[sel]["linha_pre"], al[sel]["linha_pre_fonte"]), (6.5, linha_pre.PINNACLE))
        self.assertAlmostEqual(al[sel]["folga_placar"], projecao.diferenca(-10, 6.5, 20, 40) + 8.5, delta=0.06)
        al, qu = self.rodar(dict(CFG, projecao_nova_resultado_el=False))
        self.assertFalse(al)
        self.assertEqual(qu[sel]["regra_proj"], "antiga")
        linha_pre.ARQ.unlink()
        self.jogos = []
        self.assertFalse(self.rodar()[0])  # sem linha e sem força: antiga

    def test_busca_guarda(self):
        """A busca do pré-jogo guarda a linha do jogo da EuroLeague, com o número do evento da Unibet, sem consulta nova."""
        ini = (AGORA + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        campos = ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")
        pin = {1: {**{c: {} for c in campos}, "casa": CASA, "fora": FORA, "inicio": ini, "spreads": {-6.5: {"home": 1.9, "away": 1.92}}}}
        lidas = []
        with mock.patch.object(coletor, "AGENDA_LIGAS", linha_pre.ARQ.with_name("a.json")), mock.patch.object(coletor, "pinnacle", lambda i: lidas.append(i) or pin), mock.patch.object(nomes, "aprender", lambda *a: None), \
                mock.patch.object(coletor, "kambi_eventos", lambda k: [{"id": 55, "homeName": CASA, "awayName": FORA, "start": ini, "name": "x"}]), \
                mock.patch.object(coletor, "kambi_ofertas", lambda e: {c: {} for c in (*campos, "chutes_gol", "finalizacoes", "chutes_gol_time", "finalizacoes_time", "escanteios_time")}):
            coletor.buscar_gratis(CFG, so_hoje=False, so_ligas={"EuroLeague"})
        self.assertEqual(linha_pre.euroleague(55, "a", "b"), (6.5, linha_pre.PINNACLE))
        self.assertEqual(len(lidas), 1)


if __name__ == "__main__":
    unittest.main()
