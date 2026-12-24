"""Pausa programada dos robôs (config "pausa": {"inicio", "fim"} em horário de Brasília). O site continua no ar.
Uso nos workflows: python3 pausa.py [margem_min] [espera_min] >> $GITHUB_OUTPUT  ->  ligado=true/false
margem: não começa turno que cairia na pausa em seguida. espera: se a pausa acaba em até N min, aguarda e liga."""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


def periodo():
    try:
        p = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8")).get("pausa") or {}
        return datetime.fromisoformat(p["inicio"]), datetime.fromisoformat(p["fim"])
    except Exception:
        return None  # sem pausa (ou mal escrita): tudo ligado


def resta(margem=0, agora=None):
    """Segundos até o fim da pausa em vigor; 0 = robôs ligados."""
    p, agora = periodo(), agora or datetime.now(timezone.utc)
    return (p[1] - agora).total_seconds() if p and p[0] - timedelta(minutes=margem) <= agora < p[1] else 0


def ate_inicio(agora=None):
    """Segundos até a próxima pausa começar (None = nenhuma marcada)."""
    p, agora = periodo(), agora or datetime.now(timezone.utc)
    return (p[0] - agora).total_seconds() if p and p[0] > agora else None


if __name__ == "__main__":
    margem, espera = (float(x) for x in (sys.argv[1:] + ["0", "0"])[:2])
    falta = resta(margem)
    if falta and falta <= espera * 60:
        print(f"pausa termina em {falta / 60:.0f} min: aguardando", file=sys.stderr, flush=True)
        time.sleep(falta + 5)
        falta = 0
    print("robôs em pausa" if falta else "robôs ligados", file=sys.stderr)
    print("ligado=" + ("false" if falta else "true"))
