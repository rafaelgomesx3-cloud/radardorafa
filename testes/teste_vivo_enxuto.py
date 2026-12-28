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
print("ao vivo enxuto: ok")
