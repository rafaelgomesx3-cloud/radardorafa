"""Só com a chave paga. Sobra de crédito da The Odds API ao longo da semana (pedido do usuário, 21/12/2026): de segunda a quinta a grade é
fraca; o que sobrar desses dias vai 50% para sábado e domingo (grade cheia) e 50% dividido pelos outros dias que faltam
da semana. Sexta a domingo: a sobra volta para a conta comum (dividida pelos dias até a cota renovar)."""
import json
from datetime import date, timedelta
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "dados" / "cota_semana.json"


def ler():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("verba", {})
    d.setdefault("bonus", {})
    d.setdefault("fechados", [])
    return d


def _salvar(d):
    ARQ.parent.mkdir(exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def observar(usada, hoje):
    """Descobre o dia em que a assinatura renova: o 1º dia em que a chave paga aparece (a assinatura começa nele) e, depois,
    todo dia em que o contador de créditos usados zera."""
    d = ler()
    ant = d.get("usada_ant")
    if not d.get("inicio_pago"):
        d["inicio_pago"] = hoje.isoformat()  # 1º dia da chave paga: a assinatura vale um mês a partir dele
        _salvar(d)
    if d.get("renova") is None or (ant is not None and usada < ant - 50):
        if d.get("renova") is not None:
            print(f"The Odds API renovou hoje: créditos usados {ant} -> {usada}", flush=True)
        d["renova"] = hoje.day
    if ant != usada:
        d["usada_ant"] = usada
        _salvar(d)
    elif "usada_ant" not in d:
        _salvar(d)


def media_uso(dias=7):
    """Média de créditos usados por dia no ao vivo nos últimos dias fechados (None sem histórico)."""
    u = ler().get("usado") or {}
    ult = [u[k] for k in sorted(u)[-dias:]]
    return sum(ult) / len(ult) if len(ult) >= 3 else None


def dias_acesso(hoje):
    """Dias até o próximo vencimento da assinatura (mesmo dia do mês em que ela começou), ou None sem chave paga."""
    import calendar
    ini = ler().get("inicio_pago")
    if not ini:
        return None
    dia, a, m = date.fromisoformat(ini).day, hoje.year, hoje.month
    while True:
        v = date(a, m, min(dia, calendar.monthrange(a, m)[1]))
        if v > hoje:
            return (v - hoje).days
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def renova_dia():
    return ler().get("renova")


def bonus(dia):
    return int(ler()["bonus"].get(dia.isoformat(), 0))


def reservado(desde):
    """Créditos já prometidos a dias de `desde` em diante: saem da conta comum para não serem gastos duas vezes."""
    return sum(int(v) for k, v in ler()["bonus"].items() if k >= desde.isoformat())


def anotar(dia, verba):
    d = ler()
    if d["verba"].get(dia) != verba:
        d["verba"][dia] = verba
        _salvar(d)


def _repartir(total, dias):
    out = {}
    for i, x in enumerate(dias):
        out[x] = total // len(dias) + (1 if i < total % len(dias) else 0)
    return out


def fechar(dia, usadas, fim=None):
    """Fim do dia `dia` (texto ISO): se foi de segunda a quinta e sobrou crédito, divide a sobra. fim = data em que a cota
    renova (crédito depois dela não existe mais); None = desconhecida."""
    d = ler()
    if dia in d["fechados"] or dia not in d["verba"]:
        return 0
    d["fechados"] = (d["fechados"] + [dia])[-60:]
    d.setdefault("usado", {})[dia] = int(usadas)
    hoje = date.fromisoformat(dia)
    sobra = max(0, int(d["verba"][dia]) - int(usadas)) if hoje.weekday() <= 3 else 0
    if sobra:
        vale = lambda x: fim is None or x < fim
        fds = [x for x in (hoje + timedelta(days=5 - hoje.weekday()), hoje + timedelta(days=6 - hoje.weekday())) if vale(x)]
        resto = [hoje + timedelta(days=i) for i in range(1, 5 - hoje.weekday()) if vale(hoje + timedelta(days=i))]
        metade = sobra // 2 if fds and resto else (sobra if fds else 0)
        for x, n in list(_repartir(metade, fds).items()) + list(_repartir(sobra - metade, resto).items() if resto else []):
            d["bonus"][x.isoformat()] = int(d["bonus"].get(x.isoformat(), 0)) + n
        print(f"sobra de {dia}: {sobra} crédito(s) -> " + ", ".join(f"{k[8:]}/{k[5:7]} +{v}" for k, v in sorted(d["bonus"].items()) if k > dia), flush=True)
    corte = (hoje - timedelta(days=40)).isoformat()
    d["verba"] = {k: v for k, v in d["verba"].items() if k >= corte}
    d["bonus"] = {k: v for k, v in d["bonus"].items() if k >= corte}
    d["usado"] = {k: v for k, v in d["usado"].items() if k >= corte}
    _salvar(d)
    return sobra
