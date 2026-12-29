"""Pausa programada dos robôs (config "pausa": {"inicio", "fim"} em horário de Brasília). O site continua no ar.
Uso nos workflows: python3 pausa.py [margem_min] [espera_min] >> $GITHUB_OUTPUT  ->  ligado=true/false
margem: não começa turno que cairia na pausa em seguida. espera: se a pausa acaba em até N min, aguarda e liga."""
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


RAIZ = Path(__file__).parent
VOLTA = RAIZ / "dados" / "volta.json"   # resultado da conferência de volta.py


def _config():
    try:
        return json.loads((RAIZ / "config.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def liberada(inicio, buscar=False):
    """A conferência da volta (volta.py) passou nesta pausa? Só é exigida no modelo de 30/12 ("fontes_diretas": false) com "conferir": true na pausa.
    buscar: olha também o resultado mais novo no GitHub, porque este programa pode estar esperando desde antes dele."""
    c = _config()
    if c.get("fontes_diretas", True) is not False or not (c.get("pausa") or {}).get("conferir"):
        return True
    textos = []
    if buscar:
        try:
            subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", "main"], cwd=RAIZ, timeout=60, check=True, capture_output=True)
            textos.append(subprocess.run(["git", "show", "FETCH_HEAD:dados/volta.json"], cwd=RAIZ, timeout=60, check=True, capture_output=True).stdout.decode("utf-8"))
        except Exception:
            pass
    try:
        textos.append(VOLTA.read_text(encoding="utf-8"))
    except OSError:
        pass
    for t in textos:
        try:
            d = json.loads(t)
            if d.get("ok") is True and datetime.fromisoformat(d["em"]) >= inicio:
                return True
        except (ValueError, KeyError, TypeError):
            continue
    return False


def periodo():
    try:
        p = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8")).get("pausa") or {}
        return datetime.fromisoformat(p["inicio"]), datetime.fromisoformat(p["fim"])
    except Exception:
        return None  # sem pausa (ou mal escrita): tudo ligado


def resta(margem=0, agora=None, buscar=False):
    """Segundos até o fim da pausa em vigor; 0 = robôs ligados. Passou do fim sem a conferência aprovada: segue em pausa, 5 min de cada vez."""
    p, agora = periodo(), agora or datetime.now(timezone.utc)
    if not p or agora < p[0] - timedelta(minutes=margem):
        return 0
    return (p[1] - agora).total_seconds() if agora < p[1] else 0 if liberada(p[0], buscar) else 300


def ate_inicio(agora=None):
    """Segundos até a próxima pausa começar (None = nenhuma marcada)."""
    p, agora = periodo(), agora or datetime.now(timezone.utc)
    return (p[0] - agora).total_seconds() if p and p[0] > agora else None


if __name__ == "__main__":
    margem, espera = (float(x) for x in (sys.argv[1:] + ["0", "0"])[:2])
    falta, ate = resta(margem, buscar=True), time.monotonic() + espera * 60
    while falta and time.monotonic() + falta <= ate:
        print(f"pausa: aguardando {falta / 60:.0f} min", file=sys.stderr, flush=True)
        time.sleep(falta + 5)
        falta = resta(0, buscar=True)
    print("robôs em pausa" if falta else "robôs ligados", file=sys.stderr)
    print("ligado=" + ("false" if falta else "true"))
