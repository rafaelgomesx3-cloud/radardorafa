"""Relógio do radar: o monitor ao vivo pede as buscas, as revisões e a varredura na hora certa, porque o agendamento do
GitHub atrasa ~45 min e pula horários (medido em 25/12/2026). O cron continua como reserva: quando chega atrasado, confere
pelo título das rodadas se a vez dele já foi feita e, se foi, não repete.
Uso nos workflows (rodada do cron): python3 relogio.py <workflow> "<cron>" >> $GITHUB_OUTPUT  ->  ligado=true/false"""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# workflow: (minutos em que a vez ainda vale a pena, {cron: (horas UTC, minutos)}); os crons são iguais aos dos .yml
AGENDA = {
    "bot.yml": (60, {"0 9 * * *": ((9,), (0,)), "0 15 * * *": ((15,), (0,)), "15 */2 * * *": (tuple(range(0, 24, 2)), (15,))}),
    "varredura.yml": (20, {"7,37 11-23 * * *": (tuple(range(11, 24)), (7, 37))}),
}
NA_FILA = ("pending", "queued", "waiting", "requested")
_RESOLVIDAS = set()  # vezes já pedidas ou já feitas neste turno do monitor


def pulada(cfg, cron, vez):
    """Revisão da madrugada (1h, 3h e 5h em Brasília): dispensada, a busca das 6h lê tudo de novo (pedido do usuário, 27/12/2026)."""
    return cron == "15 */2 * * *" and vez.hour in cfg.get("revisao_pular_utc", [])


def ultima_vez(cron, workflow, agora):
    """Último horário marcado deste cron até agora."""
    horas, minutos = AGENDA[workflow][1][cron]
    base = agora.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return max(t for d in (0, 1) for h in horas for m in minutos
               if (t := (base - timedelta(days=d)).replace(hour=h, minute=m)) <= agora)


def chave(vez):
    return f"{vez:%Y-%m-%dT%H:%MZ}"


def _sh(*a):
    return subprocess.run(a, cwd=Path(__file__).parent, capture_output=True, text=True, timeout=60)


def rodadas(workflow, sh=_sh):
    """Últimas rodadas do workflow, ou None se a consulta falhar."""
    r = sh("gh", "run", "list", "--workflow", workflow, "-L", "40", "--json", "displayTitle,status,conclusion,event,createdAt")
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None


def feita(lista, cron, vez, cron_conta=True):
    """A vez já rodou (ou está rodando)? Rodada que falhou ou foi cancelada não conta: a reserva refaz."""
    for x in lista:
        if x["status"] == "completed" and x["conclusion"] != "success":
            continue
        if chave(vez) in x["displayTitle"]:
            return True
        if (cron_conta and x["event"] == "schedule" and f"[{cron}]" in x["displayTitle"]
                and datetime.fromisoformat(x["createdAt"].replace("Z", "+00:00")) >= vez):
            return True
    return False


def bater(cfg, agora=None, sh=None):
    """Chamado a cada volta do monitor: pede as rodadas cuja hora chegou. Só fala com o GitHub quando há vez em aberto."""
    if not cfg.get("relogio", True) or (sh is None and not os.environ.get("GITHUB_ACTIONS")):
        return []
    sh, agora, pedidas = sh or _sh, agora or datetime.now(timezone.utc), []
    for wf, (validade, crons) in AGENDA.items():
        abertas = [(c, v) for c in crons if (v := ultima_vez(c, wf, agora)) and agora - v <= timedelta(minutes=validade)
                   and (wf, c, v) not in _RESOLVIDAS and not pulada(cfg, c, v)]
        if not abertas:
            continue
        lista = rodadas(wf, sh)
        if lista is None:
            continue  # tenta na próxima volta; se não voltar, o cron cobre
        cron, vez = max(abertas, key=lambda x: x[1])
        if not feita(lista, cron, vez):
            if any(x["status"] in NA_FILA for x in lista):
                continue  # o GitHub guarda 1 rodada na fila: pedir outra cancelaria a que espera
            r = sh("gh", "workflow", "run", wf, "-f", f"horario={cron}", "-f", f"vez={chave(vez)}")
            print(f"relógio: {wf} das {chave(vez)}", "pedida" if r.returncode == 0 else r.stderr.strip()[:200], flush=True)
            if r.returncode:
                continue
            pedidas.append((wf, cron, vez))
        _RESOLVIDAS.update((wf, c, v) for c, v in abertas)  # a mais recente dispensa as anteriores que ficaram para trás
    return pedidas


def main():
    wf, cron = sys.argv[1], sys.argv[2]
    ligado = True
    if cron in AGENDA.get(wf, (0, {}))[1]:
        vez = ultima_vez(cron, wf, datetime.now(timezone.utc))
        try:
            cfg = json.loads((Path(__file__).parent / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
        if wf == "bot.yml" and pulada(cfg, cron, vez):
            print(f"vez das {chave(vez)}: revisão da madrugada dispensada", file=sys.stderr)
            print("ligado=false")
            return
        lista = rodadas(wf)
        # só conta a rodada pedida pelo relógio (o título traz a vez); a própria rodada do cron também está na lista
        if lista is not None and feita(lista, cron, vez, cron_conta=False):
            ligado = False
        print(f"vez das {chave(vez)}:", "já feita pelo relógio, não repete" if not ligado else "ainda não feita, roda", file=sys.stderr)
    print("ligado=" + ("true" if ligado else "false"))


if __name__ == "__main__":
    main()
