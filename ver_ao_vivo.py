"""O que o API-Football manda AGORA dos jogos de uma liga em andamento (pedido do usuário, 31/12/2026). Só mostra: não grava, não alerta e não consulta odds.
Gasta 1 pedido (a lista) e mais 1 se houver jogo rolando. Uso (rotina ver_ao_vivo.yml): python ver_ao_vivo.py [número da liga]"""
import collections
import sys

import api_futebol
import ponte


def resumo(fx):
    """Linhas de um jogo, lidas pelo mesmo caminho do monitor."""
    casa, fora, st = fx["teams"]["home"]["name"], fx["teams"]["away"]["name"], fx["fixture"]["status"]
    out = [f"{casa} {fx['goals']['home']} x {fx['goals']['away']} {fora} | {st.get('short')} {st.get('elapsed')}'"]
    lidos = ponte.lista_futebol([fx])["events"]
    if not lidos:
        return out + ["  o monitor NÃO leria este jogo (liga, placar ou tempo sem dado)"]
    s = {k: v for k, v in lidos[0]["_stats"].items() if v is not None}
    return out + ["  estatística: " + (", ".join(f"{k}={v}" for k, v in sorted(s.items())) or "NENHUMA"),
                  "  lances: " + (", ".join(f"{k} {n}" for k, n in sorted(collections.Counter(e[0] for e in lidos[0]["_lances"]).items())) or "NENHUM")]


def main(liga):
    lista = api_futebol.pegar("fixtures", True, live="all")      # uma liga só ele recusa
    if lista is None:
        sys.exit(f"sem resposta do API-Football: {api_futebol._EST.get('motivo', 'falha ou sem chave')}")
    ids = [f["fixture"]["id"] for f in lista if f["league"]["id"] == liga and ponte.liga(f)]
    print(f"{len(lista)} jogos rolando no mundo, {len(ids)} da liga {liga}", flush=True)
    cheios = api_futebol.ao_vivo(ids) if ids else []
    if cheios is None:
        sys.exit("a lista veio, mas a ficha dos jogos não")
    for f in cheios:
        print("\n".join(resumo(f)), flush=True)
    print(f"pedidos que restam hoje: {api_futebol.COTA['resta']}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 307)
