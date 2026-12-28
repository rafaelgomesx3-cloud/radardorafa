"""Menos consultas à Unibet e à Pinnacle, de verdade (27/12/2026): só o que não vira alerta; o botão economia_ligada volta ao ritmo antigo."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import aovivo
import aovivo_nba
import coletor
import confirmar
import economia
import fotos_cantos
import sincronia
import turno

CFG = {"economia_ligada": True, "aovivo_confirma_dia": 7, "aovivo_confirma_jogo": 4}
URL = sincronia.VIVO["Basquete"]
T = [1e6]


def ev(i, dec, corre=True):
    return {"event": {"id": i, "homeName": "A", "awayName": "B"}, "liveData": {"matchClock": {"minute": int(dec), "second": dec % 1 * 60, "running": corre, "periodId": "QUARTER2"}, "score": {"home": "30", "away": "28"}}}


class Ligada(unittest.TestCase):
    def setUp(self):
        T[0] = 1e6
        for d in (economia._VISTO, economia._VOLTA, economia._DIAS, economia._LIGA_PIN, sincronia._PIN, sincronia.USADAS, coletor.CHEIOS, aovivo_nba._ULTIMA, turno.JOGOS):
            d.clear()
        coletor.RITMO.update(jogos=0, falha=False)
        rel = SimpleNamespace(monotonic=lambda: T[0], sleep=lambda s: None)
        for alvo, nome, v in ((economia, "time", rel), (sincronia, "time", rel), (confirmar, "_PAUSA", {"ate": 0.0}), (confirmar, "_COTA", {"ate": 0, "pago": None, "gratis": 0}), (economia, "pode_confirmar", lambda *a: False)):
            m = mock.patch.object(alvo, nome, v)
            m.start()
            self.addCleanup(m.stop)

    def pin(self, idade):
        sincronia._PIN[URL] = {"d": [], "gerado": T[0] - idade, "vence": T[0] - idade + 907}

    def pulos(self, seg, passo=15):
        """Maior tempo sem ler, em `seg` segundos de voltas."""
        ult, maior, lidas = T[0], 0, 0
        for _ in range(seg // passo):
            T[0] += passo
            if not economia.pula_basquete(CFG, "nba"):
                economia.leu_basquete("nba", self.evs)
                maior, ult, lidas = max(maior, T[0] - ult), T[0], lidas + 1
        return maior, lidas

    def test_botao_desliga_tudo(self):
        real = dict(json.loads((Path(apoio.RAIZ) / "config.json").read_text(encoding="utf-8")), economia_ligada=False)
        economia.leu_basquete("nba", [ev(1, 3)])
        self.assertFalse(economia.pula_basquete(real, "nba"))
        self.assertFalse(economia.pula_foto(real, None, T[0]))
        self.assertFalse(economia.pula_liga(real, "football/x"))

    def test_basquete_valendo_le_a_cada_minuto(self):
        self.evs = [ev(1, 20)]
        self.pin(200)
        economia.leu_basquete("nba", self.evs)
        maior, lidas = self.pulos(600)
        self.assertLessEqual(maior, 60)                                   # histórico da remontada preservado
        self.assertLess(lidas, 15)                                        # sem a regra seriam 40

    def test_basquete_preco_novo_ou_confirmacao_le_sempre(self):
        self.evs = [ev(1, 20)]
        economia.leu_basquete("nba", self.evs)
        self.pin(5)
        self.assertFalse(economia.pula_basquete(CFG, "nba"))
        self.pin(300)
        self.assertTrue(economia.pula_basquete(CFG, "nba"))
        with mock.patch.object(economia, "pode_confirmar", lambda *a: True):
            self.assertFalse(economia.pula_basquete(CFG, "nba"))
        T[0] += 700                                                       # a Pinnacle renovou
        self.assertFalse(economia.pula_basquete(CFG, "nba"))

    def test_basquete_cheio_ou_no_comeco(self):
        self.pin(5)
        self.evs = [ev(1, 1)]
        economia.leu_basquete("nba", self.evs)
        self.assertTrue(economia.pula_basquete(CFG, "nba"))
        T[0] += 121
        self.assertFalse(economia.pula_basquete(CFG, "nba"))
        economia.leu_basquete("nba", [ev(1, 5.5)])
        T[0] += 15
        self.pin(5)
        self.assertFalse(economia.pula_basquete(CFG, "nba"))              # pode ter chegado aos 6 min
        coletor.CHEIOS.add("1")
        economia.leu_basquete("nba", [ev(1, 20)])
        self.assertTrue(economia.pula_basquete(CFG, "nba"))
        economia.leu_basquete("nba", [ev(1, 20), ev(2, 20)])
        self.assertFalse(economia.pula_basquete(CFG, "nba"))              # outro jogo ainda tem vaga

    def test_monitor_continua_sabendo_do_jogo(self):
        lidas = []
        self.pin(300)

        def leitura(url, *a, **k):
            lidas.append(url)
            return {"events": [ev(1, 20)]}
        with mock.patch.object(coletor, "_json", leitura), mock.patch.object(aovivo_nba, "pinnacle_nba", lambda *a: {}), \
                mock.patch.object(aovivo_nba.agenda, "pular_basquete", lambda *a: False), mock.patch.object(aovivo_nba.agenda, "anotar", lambda *a: None), \
                mock.patch.object(aovivo_nba.acompanhar, "basquete", lambda *a: None):
            for _ in range(2):
                coletor.RITMO["jogos"] = 0
                turno.JOGOS.clear()
                sincronia.USADAS.clear()
                aovivo_nba.checar(CFG, [], {})
                T[0] += 15
        self.assertEqual(len(lidas), 1)                                   # a 2ª volta não consultou
        self.assertEqual((coletor.RITMO["jogos"], list(turno.JOGOS)), (1, [1]))   # mas o ritmo e o turno sabem que há jogo
        self.assertIn(URL, sincronia.USADAS)                              # e o monitor acorda na renovação da Pinnacle

    def test_foto_dos_cantos(self):
        self.assertFalse(economia.pula_foto(CFG, None, None))             # 1ª foto
        self.assertTrue(economia.pula_foto(CFG, None, T[0] - 100))
        self.assertFalse(economia.pula_foto(CFG, None, T[0] - 151))
        self.assertFalse(economia.pula_foto(CFG, "FT", T[0] - 1))         # minutos do canto limite: nunca
        with mock.patch.object(fotos_cantos, "LIDA", [True]), mock.patch.object(fotos_cantos, "VISTOS", {}):
            fotos_cantos.gravar(dict(CFG), {}, lambda i: 1 / 0)

    def test_foto_so_consulta_na_janela_do_canto_limite(self):
        import tempfile
        from pathlib import Path
        v = {i: {"id": i, "liga": "x", "jogo": "A x B", "inicio": None, "per": "SECOND_HALF", "min": m, "placar": [0, 0], "corre": True} for i, m in ((1, 60), (2, 86))}
        for so, esperado in ((True, [2]), (False, [2, 1])):
            lidas, rodou = [], []
            with tempfile.TemporaryDirectory() as t, mock.patch.multiple(fotos_cantos, LIDA=[True], VISTOS=v, FEITA={}, COM_ODD={}, ULTIMA={}, PASTA=Path(t), salvar_placares=lambda a: None), \
                    mock.patch.object(fotos_cantos.canto_limite, "na_janela", lambda x: "FT" if x["min"] >= 85 else None), mock.patch.object(fotos_cantos.canto_limite, "rodar", lambda c, f, m: rodou.extend(f)):
                fotos_cantos.gravar(dict(CFG, cantos_foto_so_janela=so, canto_limite_leitura_curta=False), {}, lambda i: lidas.append(i) or {})
            self.assertEqual(lidas, esperado)
            self.assertIn(2, [x["id"] for x, K in rodou if K is not None])   # o canto limite segue recebendo as odds

    def test_ligas_da_pinnacle(self):
        agora = datetime.now(timezone.utc)
        ini = {"football/perto": 1.5, "football/longe": 30}
        guardado = {k: (coletor.time.monotonic(), [(agora + timedelta(hours=h)).isoformat()]) for k, h in ini.items()}
        with mock.patch.dict(coletor._COM_JOGO, guardado):
            r = {k: 0 for k in ini}
            for _ in range(24):                                           # 6 horas, de 15 em 15 min, com a agenda parada
                for k in ini:
                    r[k] += not economia.pula_liga(CFG, k)
                T[0] += 900
        self.assertEqual(r, {"football/perto": 24, "football/longe": 2})

    def test_agenda_fora_do_ar_le(self):
        with mock.patch.object(coletor, "jogo_perto", lambda k, h, na_duvida: na_duvida):
            self.assertEqual([economia.pula_liga(CFG, "football/x") for _ in range(3)], [False] * 3)

    def test_favoritos_usa_a_regra(self):
        pedidas = []
        with mock.patch.object(coletor, "jogo_perto", lambda k, horas=48, na_duvida=False: horas == 48), mock.patch.object(coletor, "liga_vazia", lambda i: False), \
                mock.patch.object(coletor, "pinnacle", lambda i: pedidas.append(i) or {}), mock.patch.object(coletor, "marcar_vazia", lambda *a: None), \
                mock.patch.object(aovivo, "FAVORITOS", mock.MagicMock()):
            aovivo.atualizar_favoritos({}, CFG)
            n = len(pedidas)
            aovivo.atualizar_favoritos({}, CFG)
            self.assertEqual((n, len(pedidas)), (len(coletor.LIGAS), n))
            aovivo.atualizar_favoritos({})
            self.assertEqual(len(pedidas), 2 * n)                         # desligada: como antes

    def test_robo_so_reserva_e_sem_repetir(self):
        pedidas = []
        with mock.patch.object(coletor, "jogo_perto", lambda k, horas=48, na_duvida=False: horas == 48 or k == coletor.LIGAS[0][2]), \
                mock.patch.object(coletor, "liga_vazia", lambda i: False), mock.patch.object(coletor, "marcar_vazia", lambda *a: None), \
                mock.patch.object(coletor, "pinnacle", lambda i: pedidas.append(i) or {}), mock.patch.object(aovivo, "FAVORITOS", mock.MagicMock()), \
                mock.patch.object(coletor, "LIDAS_PIN", {}):
            aovivo.atualizar_favoritos({}, CFG, robo=True)
            self.assertEqual(pedidas, [coletor.LIGAS[0][1]])              # só a liga com jogo perto
            ini = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            coletor.LIDAS_PIN[coletor.LIGAS[0][1]] = (T[0], {1: {"casa": "A", "fora": "B", "inicio": ini, "h2h": {"home": 2.0, "away": 3.0}, "totals": {}}})
            fav = {}
            aovivo.atualizar_favoritos(fav, CFG, robo=True)
            self.assertEqual((len(pedidas), fav["A|B"]["odd_casa"]), (1, 2.0))   # já lida nesta rodada
            aovivo.atualizar_favoritos({}, {}, robo=True)
            self.assertEqual(len(pedidas), 1 + len(coletor.LIGAS))        # desligada: como antes

    def test_tenis_sem_jogo_nao_le_a_pinnacle(self):
        import tenis
        lidas = []
        longe = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
        agora = datetime.now(timezone.utc).isoformat()
        for evs, vezes in (([], 0), ([{"start": longe, "torneio": "ATP"}], 0), ([{"start": agora, "torneio": "fora"}], 0),
                           ([{"id": 1, "start": agora, "torneio": "ATP", "homeName": "A", "awayName": "B"}], 1)):
            lidas.clear()
            with mock.patch.object(tenis, "kambi_tenis", lambda: evs), mock.patch.object(tenis, "fora_do_banco", lambda t: t == "fora"), \
                    mock.patch.object(tenis, "pinnacle_tenis", lambda: lidas.append(1) or []), mock.patch.object(tenis, "analisar", lambda *a: None), \
                    mock.patch.object(tenis, "_salvar", lambda *a: None):
                self.assertEqual(tenis.buscar_pre({}, SimpleNamespace(hist={})), [])
            self.assertEqual(len(lidas), vezes)

    def test_publicar_codigo_nao_busca_odds(self):
        yml = (Path(apoio.RAIZ) / ".github" / "workflows" / "bot.yml").read_text(encoding="utf-8")
        linha = next(x for x in yml.splitlines() if '= "push" ]; then FLAGS=' in x)
        self.assertIn('FLAGS="--sem-odds --so-publicar"', linha)


if __name__ == "__main__":
    unittest.main()
