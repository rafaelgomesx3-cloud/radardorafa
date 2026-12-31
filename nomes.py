"""Nomes de times diferentes entre Unibet (Kambi) e Pinnacle: o robô aprende o par sozinho e guarda em dados/nomes.json.

Só aprende com prova de que é o mesmo jogo: mesma liga, mesmo horário (até 15 min), um dos times reconhecido com folga na
mesma posição, só um candidato dos dois lados, mesma categoria (feminino, sub-21...) e chance do mandante parecida nas
duas casas. Sem prova, o jogo fica em "pendentes" para o Claude conferir (aparece em relatorio.py)."""
import json
from datetime import datetime
from pathlib import Path

ARQ = Path(__file__).resolve().parent / "dados" / "nomes.json"
MINUTOS, DIF_CHANCE = 15, 0.08
# Unibet -> ESPN: nomes que nenhuma regra de semelhança casa, conferidos com a agenda das ligas em 26/12/2026 (sem eles o time ficava sem
# perfil, sem tabela e fora dos escanteios do time)
FIXOS = (("Athletic Bilbao", "Athletic Club"), ("1. FC Köln", "FC Cologne"), ("Rennes", "Stade Rennais"), ("Nacional Madeira", "C.D. Nacional"),
         ("KRC Genk", "Racing Genk"), ("SK Beveren", "Waasland-Beveren"), ("Sporting de Charleroi", "Royal Charleroi SC"),
         ("Hearts", "Heart of Midlothian"), ("Olympiakos Piraeus", "Olympiacos"))  # 27/12/2026
# Liga Saudita (31/12/2026): quase todo clube começa com "Al" e a semelhança confunde (a Unibet escreve "Al Feiha" e casava com Al Fateh; "Al-Nassr Riyadh" virava
# Al Riyadh). Aqui vale só a palavra própria do clube, com as grafias da Unibet, bet365, Pinnacle, ESPN e API-Football. Cidade fica por último: há Nassr, Hilal e Shabab de Riyadh
SAUDITAS = {"hilal": "hilal", "nassr": "nassr", "nasr": "nassr", "ittihad": "ittihad", "ahli": "ahli", "ettifaq": "ettifaq", "ittifaq": "ettifaq", "etifaq": "ettifaq", "fateh": "fateh",
            "fath": "fateh", "fayha": "fayha", "feiha": "fayha", "faiha": "fayha", "taawoun": "taawoun", "taawon": "taawoun", "taawun": "taawoun", "taawn": "taawoun", "shabab": "shabab",
            "khaleej": "khaleej", "khalij": "khaleej", "qadsiah": "qadsiah", "qadisiya": "qadsiah", "qadisiyah": "qadsiah", "qadsiya": "qadsiah", "qadisiyyah": "qadsiah", "qadisiyya": "qadsiah",
            "hazem": "hazem", "hazm": "hazem", "kholood": "kholood", "khulood": "kholood", "kholoud": "kholood", "faisaly": "faisaly", "diriyah": "diriyah", "draih": "diriyah",
            "deriyah": "diriyah", "diraiyah": "diriyah", "diriyya": "diriyah", "neom": "neom", "abha": "abha", "damac": "damac", "dhamk": "damac", "okhdood": "okhdood", "akhdoud": "okhdood",
            "ukhdood": "okhdood", "najma": "najma", "najmah": "najma", "raed": "raed", "wehda": "wehda", "wahda": "wehda", "orobah": "orobah", "orubah": "orobah", "riyadh": "riyadh"}


def _clube(nome):
    from analista import _norm
    cs = [SAUDITAS[t] for t in _norm(nome).replace("'", "").split() if t in SAUDITAS]
    return next((c for c in cs if c != "riyadh"), cs[0] if cs else None)


def saudita(nome, opcoes):
    """Clube saudita: a opção do MESMO clube, ou None se ela não está na lista (nunca o mais parecido). False = não é clube saudita: segue a regra comum."""
    c = _clube(nome)
    if not c:
        return False
    return next((o for o in opcoes if _clube(o) == c), None)


CATEGORIAS = ("(W)", "U19", "U20", "U21", "U23", "II", "Reserves", "Women")


def _ler():
    try:
        d = json.loads(ARQ.read_text(encoding="utf-8"))
        return {"pares": list(d.get("pares", [])), "pendentes": list(d.get("pendentes", []))}
    except (OSError, ValueError, AttributeError):
        return {"pares": [], "pendentes": []}


DADOS = _ler()
PARES = set()  # {frozenset(nome normalizado, nome normalizado)}


def _montar():
    from analista import _norm
    PARES.clear()
    PARES.update(frozenset((_norm(p["unibet"]), _norm(p["pinnacle"]))) for p in DADOS["pares"])
    PARES.update(frozenset((_norm(a), _norm(b))) for a, b in FIXOS)


def par(a, b):
    """a e b (já normalizados) são o mesmo time segundo o que foi aprendido?"""
    if not PARES:
        _montar()
    return frozenset((a, b)) in PARES


def _hora(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _cat(n):
    return {t for t in CATEGORIAS if t in n.split()}


def chance_unibet(betoffers):
    """Chance do mandante pelas odds de vencedor da listagem da Unibet (sem consulta extra), ou None."""
    for b in betoffers or []:
        rot = (b.get("criterion") or {}).get("englishLabel") or (b.get("criterion") or {}).get("label") or ""
        if rot == "Full Time" or rot.startswith("Moneyline"):
            o = {x.get("type"): x["odds"] / 1000 for x in b.get("outcomes", []) if x.get("odds")}
            if "OT_ONE" in o and "OT_TWO" in o:
                return (1 / o["OT_ONE"]) / sum(1 / v for v in o.values())
    return None


def chance_pinnacle(h2h):
    if not h2h or not h2h.get("home") or not h2h.get("away"):
        return None
    return (1 / h2h["home"]) / sum(1 / v for v in h2h.values() if v)


def aprender(liga, kev, pin, gravar=True):
    """Compara os jogos da liga nas duas casas e guarda os pares novos. Devolve quantos aprendeu."""
    from analista import casar, _norm
    kev, pin = [e for e in kev if e.get("homeName") and e.get("awayName")], [j for j in pin if j.get("inicio")]
    if not kev or not pin:
        return 0
    perto = lambda e, j, m: abs((_hora(e["start"]) - _hora(j["inicio"])).total_seconds()) <= m * 60
    igual = lambda e, j: bool(casar(e["homeName"], [j["casa"]], 0.6) and casar(e["awayName"], [j["fora"]], 0.6))
    achou = lambda e, j: perto(e, j, 180) and igual(e, j)
    sk = [e for e in kev if not any(achou(e, j) for j in pin)]
    sp = [j for j in pin if not any(achou(e, j) for e in kev)]

    def um_lado(e, j):
        if not perto(e, j, MINUTOS) or _cat(e["homeName"]) != _cat(j["casa"]) or _cat(e["awayName"]) != _cat(j["fora"]):
            return None
        c, f = casar(e["homeName"], [j["casa"]], 0.8), casar(e["awayName"], [j["fora"]], 0.8)
        return None if bool(c) == bool(f) else ((e["awayName"], j["fora"]) if c else (e["homeName"], j["casa"]))
    novos, pend = [], []
    for e in sk:
        cands = [j for j in sp if um_lado(e, j)]
        motivo = ""
        if len(cands) == 1 and sum(bool(um_lado(x, cands[0])) for x in sk) == 1:
            j = cands[0]
            a, b = chance_unibet(e.get("_ofertas")), chance_pinnacle(j.get("h2h"))
            if a is None or b is None:
                motivo = "sem odds para confirmar"
            elif abs(a - b) > DIF_CHANCE:
                motivo = f"chance do mandante diferente ({a:.0%} x {b:.0%})"
            else:
                u, p = um_lado(e, j)
                novos.append({"unibet": u, "pinnacle": p, "liga": liga, "jogo": f"{e['homeName']} x {e['awayName']}",
                              "inicio": e["start"], "chances": [round(a, 3), round(b, 3)]})
                continue
        else:
            cands = [j for j in sp if perto(e, j, MINUTOS)]
            motivo = "nenhum time reconhecido com segurança"
        if cands:  # sem jogo no mesmo horário = a Pinnacle não abriu o jogo: não é problema de nome
            pend.append({"liga": liga, "jogo": f"{e['homeName']} x {e['awayName']}", "inicio": e["start"], "motivo": motivo,
                         "pinnacle": [f"{j['casa']} x {j['fora']}" for j in cands[:4]]})
    qtd = 0
    for n in novos:
        if not par(_norm(n["unibet"]), _norm(n["pinnacle"])):
            DADOS["pares"].append(n)
            PARES.add(frozenset((_norm(n["unibet"]), _norm(n["pinnacle"]))))
            qtd += 1
            print(f"nomes: aprendido {n['unibet']} = {n['pinnacle']} ({liga})", flush=True)
    for p in pend:
        print(f"nomes: CONFERIR {p['jogo']} ({liga}): {p['motivo']}", flush=True)
    antes = DADOS["pendentes"]
    DADOS["pendentes"] = [p for p in antes if p["liga"] != liga] + pend
    if gravar and (qtd or DADOS["pendentes"] != antes):
        ARQ.write_text(json.dumps(DADOS, ensure_ascii=False, indent=1), encoding="utf-8")
    return qtd


def resumo():
    """Linhas para o relatorio.py rodado no PC."""
    l = [("", False), ("NOMES DE TIMES (Unibet x Pinnacle):", True),
         (f"  {len(DADOS['pares'])} par(es) aprendido(s) sozinho; {len(DADOS['pendentes'])} jogo(s) para conferir", False)]
    return l + [(f"  CONFERIR {p['liga']}: {p['jogo']} ({p['motivo']}); na Pinnacle: {', '.join(p['pinnacle'])}", False)
                for p in DADOS["pendentes"]]
