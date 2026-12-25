"""oddspapi.conferir: gasta no máximo a cota e só anota, sem mexer na planilha."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import os,json,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
import oddspapi as o
cfg=json.load(open('config.json',encoding='utf-8')); o.ARQ=Path(tempfile.mkdtemp())/'c.json'; o.time.sleep=lambda s:None
MK=json.load(open('oddspapi_mercados.json',encoding='utf-8')); A=datetime(2026,12,25,9,15,tzinfo=timezone.utc); z=lambda d:d.strftime("%Y-%m-%dT%H:%M:%SZ")
def merc(campo,ch,l,**pr):
    i=next(i for i,m in MK.items() if m[0]==campo and m[1]==ch and m[2]==l and set(m[3].values())==set(pr)); return i,{"marketActive":True,"outcomes":{k:{"players":{"0":{"active":True,"price":pr[v]}}} for k,v in MK[i][3].items()}}
R=[{"tournamentId":17,"bookmakerOdds":{"pinnacle":{"bookmakerFixtureId":"111","bookmakerIsActive":True,"markets":dict([merc("h2h",None,0.0,home=2.0,draw=3.6,away=3.9),merc("totals",None,2.5,over=1.95,under=1.97)])}}},
   {"tournamentId":132,"bookmakerOdds":{"pinnacle":{"bookmakerFixtureId":"222","bookmakerIsActive":True,"markets":dict([merc("spreads",None,-4.0,home=1.95,away=1.95)])}}}]
ch=[]; CT=[250,34]; ERR=[0]
def get(c,**p):
    ch.append((c,p.get("tournamentIds")))
    if c=="account": return {"subscriptions":[{"is_active":True,"request_limit":CT[0],"request_count":CT[1]}]}
    return None if ERR[0] else [j for j in R if str(j["tournamentId"]) in p["tournamentIds"].split(",")]
o._get=get; os.environ["ODDSPAPI_KEY"]="x"; pg=lambda:[c for c in ch if c[0]!="account"]
def ap(i,sk,c,f,m,s,odd,**k): return {"evento_id":i,"sport_key":sk,"casa_time":c,"fora_time":f,"jogo":f"{c} x {f}","mercado":m,"selecao":s,"odd":odd,"ev":.05,"inicio":z(A+timedelta(hours=5)),"registrada":A.isoformat(),"detectada":A.isoformat(),"resultado":"pendente","stake":100,"lucro":0,**k}
P=[ap("k1","soccer_epl","Arsenal","Chelsea","h2h","Arsenal",2.2),ap("k1","soccer_epl","Arsenal","Chelsea","totals","Over 2.5",1.9),ap("k1","soccer_epl","Arsenal","Chelsea","escanteios","Over 9.5",2.0),
   ap("k2","basketball_nba","Lakers","76ers","spreads","Lakers -4",2.1,ev_pinnacle=.04),ap("k3","soccer_epl","X","Y","h2h","X",2.2),ap("k1","soccer_epl","Arsenal","Chelsea","h2h","Chelsea",4.5,registrada=(A-timedelta(hours=2)).isoformat())]
pid={"k1":111,"k2":222}; antes=json.dumps(P); print(o.conferir(cfg,P,pid,A)); D=o.ler()["apostas"]; [print("  ",k,v) for k,v in D.items()]
assert json.dumps(P)==antes and len(pg())==1 and set(pg()[0][1].split(","))=={"17","132"} and len(D)==4
assert [D[k]["durou"] for k in ("k1|h2h|Arsenal","k1|totals|Over 2.5","k1|escanteios|Over 9.5","k2|spreads|Lakers -4")]==[True,False,None,True]
ch.clear(); print(o.conferir(cfg,P,pid,A)); assert not ch
P.append(ap("k1","soccer_epl","Arsenal","Chelsea","h2h","Draw",3.9)); CT[1]=250; o.conferir(cfg,P,pid,A); assert not pg()
CT[1]=34; ERR[0]=1; print(o.conferir(cfg,P,pid,A)); ERR[0]=0; assert "k1|h2h|Draw" not in o.ler()["apostas"] and o.ler()["uso"]["usadas"]==2
assert o.livres(cfg,2,A)==min(250,(216+2)//7)-2 and o.livres(cfg,0,datetime(2027,1,1,12,tzinfo=timezone.utc))==6
CT[1]=0; assert o.livres(cfg,0,datetime(2027,1,1,12,tzinfo=timezone.utc))==8; ch.clear()
assert o.conferir({**cfg,"oddspapi_conferir":False},P,pid,A)=="desligada" and not ch
del os.environ["ODDSPAPI_KEY"]; assert o.conferir(cfg,P,pid,A)=="desligada" and not ch
for p in P: p.update(resultado="ganhou",lucro=100)
[print(l[0]) for l in o.resumo(P)]; print("TUDO OK")
