"""Odd de "mais um gol" dos 70 aos 80 minutos, com o motivo de não ter saído alerta (pedido do usuário, 31/12/2026: "pode gravar a odd de gol dos 70 aos 80").
Desde 02/01/2027 também a de mais 2 gols dos 46 aos 65' (over à frente, pasta gols_46_65).
SÓ ANOTA: roda depois das regras, não cria nem corta alerta. Vai para o repositório PRIVADO (LINHAS_PASTA/gols_70_80/AAAA-MM-DD/<rodada>.jsonl); sem a pasta
(bot, PC, testes) nada é lido nem gravado. A odd vem da resposta que o monitor já guarda (uma consulta serve a todos os jogos); só pede outra se ela tiver mais de 60 s."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

VALE = 60          # segundos: idade máxima da resposta aproveitada
_ULT = {}          # jogo -> último registro, sem a hora: repetição não entra


def ligada():
    return bool(os.environ.get("LINHAS_PASTA"))


def motivo(alertou, dif, mom, over25, pressao, favorito, odd, minima, folga, piso=1.5, teto=3.5, fixa=None):
    """O primeiro filtro da regra (aovivo._janela_limite) que segura o alerta, na mesma ordem dela."""
    if alertou:
        return "já alertou"
    if dif > 2:
        return "diferença de 3 ou mais gols"
    if not mom:
        return "sem estatística dos últimos minutos"
    if mom["verm_c"] or mom["verm_f"]:
        return "expulsão"
    if not over25:
        return "sem odd de antes do jogo"
    if not pressao and not favorito:
        return "pressão"
    if not odd:
        return "sem odd na fonte"
    if odd < (fixa or max(piso, minima * (1 - folga))):
        return "odd baixa"
    if odd > min(teto, minima * (1 + folga)):
        return "odd alta demais"
    return "outro: valor alto demais, aposta aberta no jogo ou limite de 4 abertos"


def motivo_frente(alertou, gc, gf, mom, over25, pressao, odd, valor, valor_sem_liga, minimo, maximo, piso, teto):
    """O primeiro filtro do over à frente (mais 2 gols, 46 a 65'; aovivo._sem_pinnacle) que segura o alerta."""
    if alertou:
        return "já alertou neste placar"
    if abs(gc - gf) > 2:
        return "diferença de 3 ou mais gols"
    if not gc + gf:
        return "0 x 0"
    if not mom:
        return "sem estatística dos últimos minutos"
    if mom["verm_c"] or mom["verm_f"]:
        return "expulsão"
    if not over25:
        return "sem odd de antes do jogo"
    if not pressao:
        return "pressão"
    if not odd:
        return "sem odd na fonte"
    if not piso <= odd <= teto:
        return "odd fora da faixa"
    return "valor abaixo do mínimo" if valor < minimo else "valor alto demais" if min(valor, valor_sem_liga) > maximo else "outro: aposta aberta no jogo ou outra regra"


def gravar(reg, agora=None, pasta="gols_70_80"):
    """Uma linha por jogo sempre que minuto, placar, odd ou motivo muda."""
    if not ligada() or _ULT.get((pasta, reg["id"])) == reg:
        return 0
    agora = agora or datetime.now(timezone.utc)
    arq = Path(os.environ["LINHAS_PASTA"]) / pasta / f"{agora - timedelta(hours=3):%Y-%m-%d}" / f"{os.environ.get('GITHUB_RUN_ID') or 'local'}.jsonl"
    arq.parent.mkdir(parents=True, exist_ok=True)
    with arq.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"t": f"{agora:%Y-%m-%dT%H:%M:%SZ}", **reg}, ensure_ascii=False, separators=(",", ":")) + "\n")
    _ULT[pasta, reg["id"]] = dict(reg)
    return 1
