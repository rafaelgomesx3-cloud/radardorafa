"""Pasta dos dados de estudo do futebol ao vivo (fotos dos cantos e placa de acréscimos): repositório PRIVADO radar-stats, pasta ao_vivo
(pedido do usuário, 26/12/2026). VIVO_PASTA diz onde está a cópia: aovivo.yml traz no começo do turno e envia no fim; bot.yml só lê.
Sem ela: no PC, a pasta radar-stats ao lado desta; senão dados/, que fora destes nomes o git ignora.

python vivo.py juntar <origem> <destino>: junta sem perder nada de nenhum lado (na mesma aposta ou jogo, vale a origem)."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_PC = Path(__file__).resolve().parent.parent / "radar-stats" / "ao_vivo"
PASTA = Path(os.environ.get("VIVO_PASTA") or (_PC if _PC.is_dir() else Path(__file__).resolve().parent / "dados"))


def _ler(arq, padrao):
    if not arq.exists():
        return padrao
    d = json.loads(arq.read_text(encoding="utf-8"))
    if type(d) is not type(padrao):
        raise ValueError(f"{arq.name}: formato inesperado")
    return d


def _novo(p, agora):
    """placares.json só guarda jogo de até 4 dias (fotos_cantos.salvar_placares)."""
    try:
        return agora - datetime.fromisoformat(p["inicio"].replace("Z", "+00:00")) < timedelta(days=4)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def juntar(origem, destino, agora=None):
    origem, destino, agora = Path(origem), Path(destino), agora or datetime.now(timezone.utc)
    n = 0
    for arq in sorted((origem / "cantos").glob("*/*.jsonl")):
        alvo = destino / "cantos" / arq.parent.name / arq.name
        linhas = lambda a: [x for x in a.read_text(encoding="utf-8").splitlines() if x] if a.exists() else []
        velhas = linhas(alvo)
        tem = set(velhas)
        novas = [x for x in linhas(arq) if x not in tem]
        if novas:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text("\n".join(velhas + novas) + "\n", encoding="utf-8", newline="\n")
            n += len(novas)
    if (origem / "cantos" / "placares.json").exists():
        d = {**_ler(destino / "cantos" / "placares.json", {}), **_ler(origem / "cantos" / "placares.json", {})}
        (destino / "cantos").mkdir(parents=True, exist_ok=True)
        (destino / "cantos" / "placares.json").write_text(json.dumps({i: p for i, p in d.items() if _novo(p, agora)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if (origem / "placa.json").exists():
        chave = lambda p: (p["evento_id"], p["tempo"])
        d = {chave(p): p for p in _ler(destino / "placa.json", []) + _ler(origem / "placa.json", [])}
        destino.mkdir(parents=True, exist_ok=True)
        (destino / "placa.json").write_text(json.dumps(list(d.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    return n


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "juntar":
        sys.exit("uso: python vivo.py juntar <origem> <destino>")
    print(f"cantos e placa: {juntar(*sys.argv[2:])} linha(s) nova(s)")
