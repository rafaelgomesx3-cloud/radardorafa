"""varredura.py: o que anota, quanto gasta e o resultado das odds."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone
import varredura as v, oddspapi as o, coletor
cfg=json.load(open('config.json',encoding='utf-8')); v.ARQ=Path(tempfile.mkdtemp())/'v.json'; v.time.sleep=lambda s:None
MK=json.load(open('oddspapi_mercados.json',encoding='utf-8')); A=datetime(2026,12,26,11,7,tzinfo=timezone.utc)
def merc(campo,ch,l,**pr):
    i=next(i for i,m in MK.items() if m[0]==campo and m[1]==ch and m[2]==l and set(m[3].values())==set(pr)); return i,{"marketActive":True,"outcomes":{k:{"players":{"0":{"active":True,"price":pr[x]}}} for k,x in MK[i][3].items()}}
FX=[("f1","Arsenal FC","Chelsea FC",A+timedelta(hours=1),17,10),("f2","Los Angeles Lakers","Philadelphia 76ers",A+timedelta(hours=9),132,11)]
ch=[]; RESTA=[215]
def get(c,**p):
    ch.append(c)
    if c=="account": return {"subscriptions":[{"is_active":True,"request_limit":250,"request_count":250-RESTA[0]}]}
    RESTA[0]-=1
    if c=="fixtures": return [{"fixtureId":f,"participant1Name":a,"participant2Name":b,"startTime":v.z(i),"tournamentId":t} for f,a,b,i,t,s in FX if s==p["sportId"]]
    ids=p["tournamentIds"].split(","); assert len(ids)<=5
    M={17:[merc("h2h",None,0.0,home=2.0,draw=3.6,away=3.9),merc("totals",None,2.5,over=1.95,under=1.97),merc("spreads",None,-0.5,home=2.0,away=1.9)],132:[merc("spreads",None,-4.0,home=1.95,away=1.95),merc("parciais",[3,"home"],28.5,over=1.9,under=1.95)]}
    return [{"fixtureId":f,"tournamentId":t,"bookmakerOdds":{"pinnacle":{"bookmakerFixtureId":"9","bookmakerIsActive":True,"markets":dict(M[t])}}} for f,a,b,i,t,s in FX if str(t) in ids]
o._get=get
coletor.kambi_eventos=lambda k:{"football/england/premier_league":[{"id":1,"homeName":"Arsenal","awayName":"Chelsea","start":v.z(FX[0][3])}],"basketball/nba":[{"id":2,"homeName":"Los Angeles Lakers","awayName":"Philadelphia 76ers","start":v.z(FX[1][3])}]}[k]
B=lambda **k:{**{c:{} for c in("h2h","h2h_1t","totals","escanteios","spreads","spreads_1t","parciais")},**k}
U=[2.2]
coletor.kambi_ofertas=lambda e:B(h2h={"Arsenal":U[0],"Draw":3.3,"Chelsea":3.5},totals={2.5:{"Over":1.8,"Under":2.12}},spreads={-0.5:{"home":2.2,"away":1.7}}) if e["id"]==1 else B(spreads={-4.0:{"home":2.05,"away":1.8}},parciais={(3,"home"):{28.5:{"Over":2.1,"Under":1.7}}})
print(v.varrer(cfg,[{"evento_id":"k1","mercado":"h2h","selecao":"Arsenal"}],A,lambda:0.99)); D=v.ler()["odds"]
for x in D: print("  ",x["jogo"],x["mercado"],x["selecao"],x["odd"],x["ev"],"na planilha" if x["na_planilha"] else "")
assert {(x["mercado"],x["selecao"],x["na_planilha"]) for x in D}=={("h2h","Arsenal",True),("totals","Under 2.5",False),("spreads","Los Angeles Lakers -4",False),("pontos_q1_time","Los Angeles Lakers Over 28.5",False)}
U[0]=1.9; n=len(ch); print(v.varrer(cfg,[],A+timedelta(minutes=30),lambda:0.99)); assert ch[n:]==["account","odds-by-tournaments"] and len(v.ler()["odds"])==4 and v.ler()["odds"][0]["vezes"]==2 and v.ler()["odds"][0]["odd_ultima"]==1.9
# gasto: simula o resto de dezembro e janeiro, com poucas ligas no dia 25 (máx. 1 por vez) e mais depois
import random; random.seed(3)
def mes(t,resta,cap,falha=0.0):
    ini=t.month; dia={}
    while t.month==ini:
        if (t.hour in v.HORAS_UTC) and random.random()>=falha:
            g=min(v.parte(resta,t),cap(t)); resta-=g; dia[t.day]=dia.get(t.day,0)+g
        t+=timedelta(minutes=30)
    return resta,dia
for f in (0,.3,.5): print("dezembro, falha de cron",f,mes(datetime(2026,12,25,11,7,tzinfo=timezone.utc),205,lambda t:1 if t.day==25 else 3,f))
r,dd=mes(datetime(2027,1,1,11,7,tzinfo=timezone.utc),250,lambda t:3); print("janeiro sobra",r,"por dia",min(dd.values()),"a",max(dd.values()))
assert v.parte(0,A)==0
import analista; analista.resultado_espn=lambda p:("2 x 1","ganhou"); assert v.liquidar([{"evento_id":"k1","mercado":"totals","selecao":"Under 2.5"}],A+timedelta(days=1))==5
[print(l[0]) for l in v.resumo()]; print("TUDO OK")
# valor que sumiu e voltou pode pedir outra revisão; valor que continua, não
def marca(ev):
    d=v.ler(); x=next(x for x in d["odds"] if x["mercado"]=="totals"); x.update(revisao="x",ev_ultima=ev); v._gravar(d); RESTA[0]=215
    v.varrer(cfg,[],A+timedelta(minutes=40),lambda:0.99); return "revisao" in next(x for x in v.ler()["odds"] if x["mercado"]=="totals")
assert marca(0.04) and not marca(-0.01); print("VOLTOU OK")
