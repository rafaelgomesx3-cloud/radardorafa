"""lote.py e acompanhar.py no futebol: uma consulta para a liga toda, preço velho e erro 429."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
import bot,confirmar,semana,lote,acompanhar
cfg=json.load(open('config.json',encoding='utf-8')); cfg["api_key"]="x"; T=Path(tempfile.mkdtemp()); semana.ARQ=T/'s.json'; confirmar.ARQ=T/'c.json'
N=lambda:datetime.now(timezone.utc); z=lote.z; st=z(N()-timedelta(minutes=30)); q=[]; velho=[0]; ER=[0]
evs=[{"id":f"e{i}","home_team":f"Time Casa{i}","away_team":f"Rival Fora{i}","commence_time":st} for i in range(5)]
def get(c,p):
    q.append(c)
    if c=="/sports": return [],"20000","0"
    if c.endswith("/events"): return (evs if "epl" in c else []),None,None
    if ER[0]:
        import urllib.error; raise urllib.error.HTTPError("segredo",429,"x",{},None)
    M=lambda k:[{"key":"pinnacle","markets":[{"key":k,"last_update":z(N()-timedelta(seconds=velho[0])),"outcomes":[{"name":n,"point":2.5,"price":1.95} for n in("Over","Under")]}]}]
    if "/events/" in c: return {"bookmakers":M("alternate_totals")},"1","1"
    return [{**e,"bookmakers":M("totals")} for e in evs],"19999","1"
bot._get=get; lote.time.sleep=lambda s:None
E=lambda i:{"id":i,"homeName":f"Time Casa{i}","awayName":f"Rival Fora{i}","start":st}
cfg2=dict(cfg,acompanhar_reserva=999999)  # sem sobra: só a consulta por liga
r=[acompanhar.futebol(cfg2,"soccer_epl",E(i),0,0,False) for i in range(5)]; print("reserva acima da verba, não gasta:",r[0]); assert not any(r)
lote._RITMO.update(ate=-1e9); real=lote.calcular; lote.calcular=lambda *a:{**real(*a),"sobra":0}
r=[acompanhar.futebol(cfg,"soccer_epl",E(i),0,0,False) for i in range(5)]; n=[c for c in q if c.endswith("/odds")]; print("5 jogos:",sum(bool(x) for x in r),"com preço, consultas:",n); assert all(r) and n==["/sports/soccer_epl/odds"]
velho[0]=20; assert acompanhar.futebol(cfg,"soccer_epl",E(1),1,0,False) is None; print("logo após o gol: preço antigo descartado")
lote.LOTES["soccer_epl"]["ult"]-=100; velho[0]=-1; assert acompanhar.futebol(cfg,"soccer_epl",E(1),1,0,False); print("consulta seguinte: volta")
lote.LOTES["soccer_epl"]["buscado"]-=timedelta(seconds=70); [j.update(gerado=j["gerado"]-timedelta(seconds=70)) for j in lote.LOTES["soccer_epl"]["jogos"]]; ER[0]=1
assert acompanhar.futebol(cfg,"soccer_epl",E(2),0,0,False) is None; print("preço com mais de 60 s: não usa")
lote.LOTES["soccer_epl"]["ult"]-=100; k=len(q); acompanhar.futebol(cfg,"soccer_epl",E(2),0,0,False); acompanhar.futebol(cfg,"soccer_epl",E(3),0,0,False); print("erro 429:",len(q)-k,"consulta e pausa"); assert len(q)-k==1
print("TUDO OK")
