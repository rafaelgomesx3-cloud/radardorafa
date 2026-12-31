"""NBA na frente da fila: conferida e enviada antes das tarefas de rotina e do futebol, uma vez por volta (usuário, 31/12/2026)."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import contextlib
import io
import json
import types
import unittest
from unittest import mock

import aovivo
import bot
import nba_creditos
import teste_so_telegram as base

CFG = {**base.CFG, "nba_frente": True, "tenis_ativo": False, "aovivo_euroleague": False}
VIVO = [({"id": 1}, 25.0, 50, 50)]


class Frente(base.SoTelegram):
    """Herda o isolamento (planilhas em pasta temporária, mensagens numa lista)."""

    def volta(self, cfg=CFG, vivos=VIVO, nba=None, erro=None, futebol=()):
        """Uma volta inteira de main(), só com o que não é conta trocado por imitação. Devolve a ordem dos passos."""
        passos, feito = [], []

        def checar_nba(c, av, pj, liga="nba"):
            passos.append("nba")
            if erro and not feito:
                feito.append(1)
                raise erro
            av.append("nba|1|credito")
            return list(nba or [])

        def checar_fut(c, f, av):
            passos.append("futebol")
            return list(futebol)

        self.anotadas = []
        falso = lambda **k: types.SimpleNamespace(**k)
        nada = lambda *a, **k: None
        trocas = [(aovivo, "pausa_robos", falso(resta=lambda *a: 0, ate_inicio=lambda: 0)), (aovivo, "turno", falso(comecar=nada, falhou=lambda: passos.append("falhou"), trocar=lambda *a: True, no_limite=nada)),
                  (bot, "carregar_config", lambda: dict(cfg)), (aovivo, "checar", checar_fut), (aovivo.aovivo_nba, "checar", checar_nba), (nba_creditos, "VIVOS", list(vivos)),
                  (aovivo, "liquidar_av", lambda *a, **k: passos.append("rotina") or 0), (aovivo, "atualizar_favoritos", nada), (aovivo.coletor, "jogo_perto", nada), (aovivo, "guardar_no_github", nada),
                  (aovivo.pinnodds, "rodar", lambda c, e: self.anotadas.extend(e)), (aovivo.confirmar, "tentar", lambda *a: []), (aovivo.movi, "confirmar", lambda c, linha, linhas: linhas),
                  (aovivo.movi.movi_ws, "ligar", nada), (aovivo.movi.movi_ws, "dormir", nada), (aovivo.canto_limite, "alertas", lambda *a: []), (aovivo, "AVISADOS", self.av.with_name("avisados.json"))]
        for alvo, nomes in ((aovivo, ("tirar_cantos_regra_antiga", "liquidar_quase", "revisar_escalacao", "capturar_fechamento", "conferir_disponibilidade", "salvar_saude", "avisar_fontes", "_listas_juntas",
                                      "push_resultados", "telegram_resultados", "pausa", "salvar_movi")),
                            (aovivo.relogio, ("bater",)), (aovivo.fotos_cantos, ("gravar",)), (aovivo.placa, ("rodar", "liquidar")), (aovivo.segunda, ("anotar", "rodada")), (aovivo.movi, ("rodada",)),
                            (aovivo.caca, ("rodar",)), (aovivo.sombra_nba, ("rodar",)), (aovivo.cs2, ("em_paralelo",)), (aovivo.canto_limite, ("liquidar",)), (aovivo.canto_confere, ("conferir",)),
                            (aovivo.barradas, ("gravar",)), (aovivo.sem_preco, ("liquidar",)), (aovivo.tenis, ("liquidar",))):
            trocas += [(alvo, n, nada) for n in nomes]
        enviar = bot.enviar
        trocas.append((bot, "enviar", lambda c, m, **k: (passos.append("envio " + m[0][0]), enviar(c, m, **k))))
        self.saida = io.StringIO()
        with contextlib.ExitStack() as p, contextlib.redirect_stdout(self.saida):
            self.saida.reconfigure = nada
            for alvo, nome, v in trocas:
                p.enter_context(mock.patch.object(alvo, nome, v))
            aovivo.main(1)
        self.assertNotIn("erro:", self.saida.getvalue())
        return [x for i, x in enumerate(passos) if not i or passos[i - 1] != x]

    NBA = [(base.aposta("basketball_nba"), [("total da NBA", True)])]
    FUT = [(base.aposta("soccer_epl", "k2"), [("gol", True)])]

    def test_sai_antes_da_rotina_e_do_futebol(self):
        self.assertEqual(self.volta(nba=self.NBA, futebol=self.FUT), ["nba", "envio total da NBA", "rotina", "futebol", "envio gol"])
        self.assertEqual([p["evento_id"] for p in self.anotadas], ["k1", "k2"])                        # as duas seguem para as anotações do fim da volta
        self.assertEqual(([p["evento_id"] for p in self.ler(self.av)], [p["evento_id"] for p in self.ler(self.so)]), (["k2"], ["k1"]))

    def test_desligada_ou_sem_jogo_fica_como_antes(self):
        for k in ({"cfg": {**CFG, "nba_frente": False}}, {"vivos": []}):
            self.so.unlink(missing_ok=True)
            self.av.unlink(missing_ok=True)
            passos = self.volta(nba=self.NBA, futebol=self.FUT, **k)
            self.assertEqual((passos[:3], passos.count("nba")), (["rotina", "futebol", "nba"], 1))
            self.assertEqual({x for x in passos if x.startswith("envio")}, {"envio total da NBA", "envio gol"})

    def test_erro_na_frente_confere_no_lugar_de_sempre(self):
        passos = self.volta(nba=self.NBA, erro=OSError("fora"))
        self.assertEqual(passos, ["nba", "rotina", "futebol", "nba", "envio total da NBA"])

    def test_nao_repete_na_mesma_volta_nem_na_seguinte(self):
        self.volta(nba=self.NBA)
        self.assertEqual(len(self.msgs), 1)
        self.volta(nba=self.NBA)                      # a mesma aposta de novo: as travas de sempre seguem valendo
        self.assertEqual((len(self.msgs), len(json.loads(self.so.read_text(encoding="utf-8")))), (1, 1))

    def test_mede_o_ganho(self):
        aovivo._FRENTE.update(n=4, nba=2.0, fila=0.0, maior=0.0, log=-1e9)
        with contextlib.redirect_stdout(io.StringIO()) as s:
            with mock.patch.object(aovivo.coletor, "_SAUDE", {}) as saude:
                aovivo._ganho_frente(12)
                self.assertEqual(saude["Unibet (Kambi)"]["nba_frente"], {"até 12 s": 1})
                arq = self.av.with_name("saude.json")
                aovivo.coletor.guardar_saude(arq)         # em 31/12/2026 este campo derrubava a gravação do arquivo inteiro
                aovivo._ganho_frente(12)
                aovivo.coletor.guardar_saude(arq)
        (dia,), = [json.loads(arq.read_text(encoding="utf-8")).values()]
        self.assertEqual(dia["Unibet (Kambi)"]["nba_frente"], {"até 12 s": 2})
        self.assertIn("4 voltas, conta em 0.5 s; a fila de antes custaria 3.0 s a mais (maior 12 s)", s.getvalue())


if __name__ == "__main__":
    unittest.main()
