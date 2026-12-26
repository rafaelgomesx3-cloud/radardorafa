"""Busca do pré-jogo inteira com jogos inventados: acha o valor certo, respeita os limites e troca o preço da cópia pelo de agora."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import copy
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import coletor
import nomes
import oddspapi

CFG = json.load(open("config.json", encoding="utf-8"))
coletor.AGENDA_LIGAS = Path(tempfile.mkdtemp()) / "a.json"
MAPA = json.loads(oddspapi.MERCADOS.read_text(encoding="utf-8"))
AGORA = datetime.now(timezone.utc)
INICIO = (AGORA + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
LIGAS = {"Premier League": ("football/england/premier_league", 1980), "La Liga": ("football/spain/la_liga", 2196)}
VAZIO = ("h2h", "totals", "escanteios", "escanteios_1t", "spreads", "parciais", "btts", "h2h_1t", "spreads_1t")


def pinnacle(liga):
    n = {1980: "Ingles", 2196: "Espanhol"}[liga]
    return {liga * 10: {**{c: {} for c in VAZIO}, "casa": f"{n} Mandante", "fora": f"{n} Visitante", "inicio": INICIO,
                        "h2h": {"home": 2.0, "draw": 3.6, "away": 3.9}, "totals": {2.5: {"over": 1.95, "under": 1.95}}, "spreads": {-0.5: {"home": 2.0, "away": 1.9}}}}


def kambi(caminho):
    for i, (n, (k, _)) in enumerate(LIGAS.items()):
        if k == caminho:
            pre = {"Premier League": "Ingles", "La Liga": "Espanhol"}[n]
            return [{"id": i + 1, "homeName": f"{pre} Mandante", "awayName": f"{pre} Visitante", "start": INICIO, "name": n}]
    return []


def unibet(e):
    of = {c: {} for c in (*VAZIO, "chutes_gol", "finalizacoes", "chutes_gol_time", "finalizacoes_time", "escanteios_time")}
    return {**of, "h2h": {e["homeName"]: 1.9, "Draw": 3.4, e["awayName"]: 3.45}, "totals": {2.5: {"Over": 2.1, "Under": 1.75}}}


class Busca(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        troca = [(oddspapi, "ARQ", Path(self.pasta.name) / "c.json"), (oddspapi, "_get", self.api), (oddspapi.time, "sleep", lambda s: None),
                 (coletor, "pinnacle", self.pin), (coletor, "kambi_eventos", kambi), (coletor, "kambi_ofertas", unibet), (nomes, "aprender", lambda *a: None),
                 (coletor, "historico", lambda fd: None), (coletor, "modelo_chutes", lambda *a: None)]
        for m, k, v in troca:
            self.addCleanup(setattr, m, k, getattr(m, k))
            setattr(m, k, v)
        os.environ["ODDSPAPI_KEY"] = "teste"
        self.addCleanup(os.environ.pop, "ODDSPAPI_KEY", None)
        self.over, self.erro, self.pagas, self.pedidos = 1.95, False, [], []

    def pin(self, liga):
        self.pedidos.append(liga)
        return pinnacle(liga)

    def api(self, caminho, **p):
        """OddsPapi de mentira: os mesmos preços da Pinnacle, menos o Over 2.5, que vale self.over."""
        if caminho == "account":
            return {"subscriptions": [{"is_active": True, "request_limit": 250, "request_count": 0}]}
        self.pagas.append(p["tournamentIds"])
        if self.erro:
            return None
        out = []
        for sk, liga in (("soccer_epl", 1980), ("soccer_spain_la_liga", 2196)):
            if str(oddspapi.IDS[sk]) not in p["tournamentIds"].split(","):
                continue
            for pid, g in pinnacle(liga).items():
                g, m = copy.deepcopy(g), {}
                g["totals"][2.5]["over"] = self.over
                for mid, (campo, ch, linha, lados) in MAPA.items():
                    x = {} if campo == "parciais" else g[campo] if campo in ("h2h", "h2h_1t", "btts") else g[campo].get(linha) or {}
                    if ch is None and set(x) == set(lados.values()):
                        m[mid] = {"marketActive": True, "outcomes": {o: {"players": {"0": {"active": True, "price": x[lado]}}} for o, lado in lados.items()}}
                out.append({"tournamentId": oddspapi.IDS[sk], "bookmakerOdds": {"pinnacle": {"bookmakerFixtureId": str(pid), "bookmakerIsActive": True, "markets": m}}})
        return out

    def buscar(self, fresco=False):
        f = oddspapi.Fresco(CFG, True, AGORA) if fresco else None
        a, n, erros = coletor.buscar_gratis(CFG, so_hoje=False, so_ligas=set(LIGAS), fresco=f)
        self.assertEqual((n, erros), (2, []))
        return a, f

    def test_acha_o_valor_certo_e_respeita_os_limites(self):
        a, _ = self.buscar()
        self.assertEqual([(x["mercado"], x["selecao"], x["odd"]) for x in a], [("totals", "Over 2.5", 2.1)] * 2)
        for x in a:
            self.assertAlmostEqual(x["ev"], 0.05, places=4)  # 50% x 2,10 - 1
            self.assertAlmostEqual(x["stake"], CFG["banca"] * min(0.05 / 1.1 * CFG["fracao_kelly"], CFG["aposta_maxima_pct"]), delta=0.02)
            self.assertEqual(x["preco_pin"], "copia")
        self.assertEqual(sorted(self.pedidos), [1980, 2196])  # uma consulta à Pinnacle por liga

    def test_preco_igual_da_a_mesma_busca(self):
        a, _ = self.buscar()
        antes, self.pedidos = self.pedidos, []
        b, f = self.buscar(True)
        self.assertEqual([(x["evento_id"], x["selecao"], x["ev"], x["stake"]) for x in a], [(x["evento_id"], x["selecao"], x["ev"], x["stake"]) for x in b])
        self.assertEqual({x["preco_pin"] for x in b}, {"agora"})
        self.assertEqual((antes, len(self.pagas), f.mudaram), (self.pedidos, 1, 0))  # nada a mais na Pinnacle e 1 consulta para as 2 ligas

    def test_valor_que_ja_sumiu_nao_vira_aposta(self):
        self.over = 2.2
        a, f = self.buscar(True)
        self.assertEqual(a, [])
        f.fechar()
        self.assertEqual([t["tipo"] for t in oddspapi.ler()["trocas"]], ["sumiu", "sumiu"])

    def test_cada_consulta_leva_ate_5_ligas(self):
        f, ligas = oddspapi.Fresco(CFG, True, AGORA), list(oddspapi.IDS)[:7]
        for i, sk in enumerate(ligas):
            f.liga(sk, iter(ligas[i + 1:]))
        self.assertEqual([len(x.split(",")) for x in self.pagas], [5, 2])

    def test_erro_na_consulta_vale_a_copia(self):
        self.erro = True
        a, _ = self.buscar(True)
        self.assertEqual((len(a), len(self.pagas), {x["preco_pin"] for x in a}), (2, 1, {"copia"}))

    def test_nome_de_time_diferente_nao_casa(self):
        coletor.pinnacle = lambda liga: {k: {**v, "casa": "Outro Clube", "fora": "Nada a Ver"} for k, v in pinnacle(liga).items()}
        self.assertEqual(self.buscar()[0], [])


if __name__ == "__main__":
    unittest.main()
