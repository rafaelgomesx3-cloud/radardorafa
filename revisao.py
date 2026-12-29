"""Revisão dos filtros novos (pedido do usuário, 29/12/2026: "se ficar abaixo me avise antes de deixar em modo sombra"). Com 100 alertas resolvidos e acerto
abaixo do empate (1 / odd média), manda um e-mail ao dono e os alertas SEGUEM saindo até ele decidir. De novo a cada 50. O número da revisão fica na própria
planilha (<marca>_revisto), para não repetir quando o monitor reinicia."""
FEITAS = set()


def rever(plan, marca, nome, minimo=100):
    """Devolve o número da revisão avisada agora, ou None."""
    ps = [p for p in plan if p.get(marca) and p.get("resultado") in ("ganhou", "perdeu")]
    n, k = len(ps), len(ps) // 50
    if n < minimo or (marca, k) in FEITAS or any(p.get(f"{marca}_revisto") == k for p in plan):
        return None
    acerto, empate = sum(p["resultado"] == "ganhou" for p in ps) / n, n / sum(p["odd"] for p in ps)
    if acerto >= empate:
        return None
    try:
        import aviso_dono
        aviso_dono.enviar(f"{nome}: acerto abaixo do empate", f"Em {n} alertas, o acerto está em {acerto:.0%}; para empatar nessas odds precisa de {empate:.0%}. "
                          "Os alertas continuam saindo até você decidir. Para deixar só anotando, responda ao seu consultor.")
    except Exception as ex:               # não saiu: tenta de novo no próximo alerta
        print(f"aviso da revisão ({nome}): {type(ex).__name__}", flush=True)
        return None
    FEITAS.add((marca, k))
    return k
