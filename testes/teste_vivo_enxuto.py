"""Ao vivo: só os mercados usados e até 3 jogos por consulta, sem mudar o que o monitor enxerga."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import coletor
import sincronia

pedidos, FALTA, MUITAS = [], set(), [0]
coletor._ESPORTE.update({str(i): "basquete" for i in range(1, 8)} | {"50": "futebol", "60": "cs2"})


def js(u, *a, **k):
    pedidos.append(u)
    ids = u.split("/event/")[1].split(".json")[0].split(",")
    coletor.QUANDO[u] = 123.0
    return {"betOffers": [{"eventId": int(i), "id": f"o{i}"} for i in ids if i not in FALTA] + [{"eventId": 1}] * MUITAS[0]}


coletor._json = js
U = lambda *n: [sincronia.url_jogo(i) for i in n]


def limpa():
    pedidos.clear()
    coletor.LIDAS.clear()
    coletor.QUANDO.clear()


assert U(1) == [f"{coletor.KAMBI}/betoffer/event/1.json?lang=en_GB&market=GB"], "desligado: tudo como antes"
sincronia.adiantar(U(1, 2, 3, 4))
assert len(pedidos) == 4, "desligado: um jogo por consulta"
coletor.SO_MERCADOS[0] = ("basquete",)
limpa()
assert U("k1") == U(1) and U(1)[0].endswith("&type=1,2,6") and "type" not in U(50)[0] and "type" not in U(60)[0]
assert sincronia.adiantar(U(1, 2, 3, 4, 5, 6, 7) + U(50)) == 8
assert sorted(p.split("/event/")[1].split(".json")[0] for p in pedidos) == ["1,2,3", "4,5,6", "50", "7"], pedidos
assert all(coletor.LIDAS[U(i)[0]]["betOffers"][0]["id"] == f"o{i}" and sincronia.lida(U(i)[0]) == 123.0 for i in range(1, 7))
limpa()
FALTA.add("2")
assert sincronia.adiantar(U(1, 2, 3)) == 2 and U(2)[0] not in coletor.LIDAS, "jogo que não veio: fica para a leitura normal"
limpa()
FALTA.clear()
MUITAS[0] = 2000
assert sincronia.adiantar(U(1, 2, 3)) == 0 and not coletor.LIDAS, "resposta cortada não vale"
# leitura do futebol: divide a consulta com quem foi lido na volta anterior
MUITAS[0] = 0
coletor.SO_MERCADOS[0] = ("basquete", "futebol")
coletor._ESPORTE.update({str(i): "futebol" for i in range(50, 60)})
_guarda = coletor._json
coletor._json = lambda u, *a, **k: coletor.LIDAS[u] if u in coletor.LIDAS else _guarda(u)
import aovivo  # noqa: E402
import aovivo_nba  # noqa: E402
lista = lambda *n: {"events": [{"event": {"id": i}} for i in n]}
limpa()
aovivo._virar_vizinhos(lista(50, 51, 52, 53, 54))
for i in (50, 51, 52, 53):
    aovivo._kambi_totais_ao_vivo(i)
assert len(pedidos) == 4, "1ª volta: ainda não se sabe quem será lido"
limpa()
aovivo._virar_vizinhos(lista(50, 51, 53, 54))  # o 52 saiu do ar; o 54 é novo
for i in (50, 51, 53, 54):
    aovivo._kambi_totais_ao_vivo(i)
assert [p.split("/event/")[1].split(".json")[0] for p in pedidos] == ["50,51,53", "54"], pedidos


class Recusa(Exception):
    code = 429


def nega(u, *a, **k):
    pedidos.append(u)
    raise Recusa


limpa()
certo, coletor._json = coletor._json, nega
try:
    sincronia.ler_junto(U(50)[0], U(51))
    raise SystemExit("devia recusar")
except Recusa:
    assert len(pedidos) == 1, "recusa: não insiste"
coletor._json = certo
# lista única: cada monitor recebe só o que é dele; liga que não veio é lida do jeito de sempre
limpa()
ev = lambda i, esp, *p: {"event": {"id": i, "sport": esp, "path": [{"termKey": x} for x in p]}}
coletor._json = lambda u, *a, **k: {"events": [ev(1, "BASKETBALL", "basketball", "nba"), ev(50, "FOOTBALL", "football", "portugal"), ev(60, "TENNIS", "tennis", "atp"), ev(70, "BASKETBALL", "basketball", "g_league")]}
E = aovivo_nba.LIGAS_AV
assert not sincronia.lista_unica(aovivo.KAMBI_LIVE, {l: E[l][1] for l in E})
assert [e["event"]["id"] for e in coletor.LIDAS[aovivo.KAMBI_LIVE]["events"]] == [50] and [e["event"]["id"] for e in coletor.LIDAS[E["nba"][1]]["events"]] == [1]
assert E["euroleague"][1] not in coletor.LIDAS
coletor._ESPORTE.clear()
assert coletor.tipo_consulta(sincronia.UNICA, coletor._json("")) == "lista ao vivo única" and coletor._ESPORTE["1"] == "basquete" and coletor._ESPORTE["50"] == "futebol"
print("ao vivo enxuto: ok")
