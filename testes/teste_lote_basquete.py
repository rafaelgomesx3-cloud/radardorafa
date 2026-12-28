"""plano pago, ritmo dos créditos e o monitor da NBA com o preço de perto."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json,tempfile
from pathlib import Path
from datetime import datetime,timedelta,timezone,date
import bot,confirmar,semana,lote,acompanhar,coletor
cfg=json.load(open('config.json',encoding='utf-8')); cfg["api_key"]="x"; T=Path(tempfile.mkdtemp()); semana.ARQ=T/'s.json'; confirmar.ARQ=T/'c.json'
U=lambda *a:datetime(*a,tzinfo=timezone.utc)
# grátis: nada muda
assert bot.plano_pago(cfg,205,295,0,date(2026,12,24)) is None and semana.dias_acesso(date(2026,12,24)) is None
semana.observar(0,date(2026,12,30))
f=lambda c,u,h,d,ag:bot.plano_pago(cfg,c,u,h,d,ag)
for nome,a in {"30/12":(20000,0,0,date(2026,12,30),U(2026,12,30,15)),"31/12 tarde":(16000,4000,0,date(2026,12,31),U(2026,12,31,18)),
  "31/12 22h, já zerou":(19990,10,3000,date(2026,12,31),U(2027,1,1,1)),"01/01":(19700,300,0,date(2027,1,1),U(2027,1,1,15)),"01/01 se NÃO zerasse":(12000,8000,0,date(2027,1,1),U(2027,1,1,15)),
  "28/01":(1500,18500,0,date(2027,1,28),U(2027,1,28,15)),"30/01 renovou":(100,19900,0,date(2027,1,30),U(2027,1,30,15))}.items(): print(f"{nome:22}",f(*a))
v=f(19990,10,3000,date(2026,12,31),U(2027,1,1,1)); assert 3000<v["pre"]+v["vivo"]<3000+800 and v["dias"]==29
# ritmo com a verba real: noites de tamanhos diferentes
A=U(2027,1,5,12); h=lambda x:A.replace(hour=0)+timedelta(hours=x)
casos={"NBA 8 jogos":[("Basquete",[h(24),h(24),h(24.5),h(25),h(25),h(26),h(27),h(27.5)])],
 "sábado cheio":[("Futebol",[h(12.5),h(15),h(15),h(15),h(17.5)]),("Futebol",[h(13),h(15.25),h(17.5),h(20)]),("Futebol",[h(14),h(17),h(19.75)]),("Futebol",[h(14.5)]*5+[h(17.5)]),("Basquete",[h(22),h(24),h(25),h(27)])],
 "terça com 2 jogos":[("Futebol",[h(20)]),("Basquete",[h(25)])]}
confirmar._COTA["pago"]={"fim":False}  # esta parte mede a chave paga
for n,L in casos.items():
    ag={f"{e}{i}":(e,x) for i,(e,x) in enumerate(L)}
    for teto in (650,7500):
        uso={"dia":"2027-01-05","usadas":0}; ult={}; cob=tot=jg=0; t=A; segs={k:[] for k in ag}
        while t<U(2027,1,6,9):
            r=lote.calcular(cfg,uso,teto,ag,t)
            for k,(e,x) in ag.items():
                viv=sum(i<=t<i+timedelta(hours=lote.DURA[e]) for i in x)
                if not viv or k not in r["seg"]: 
                    tot+=viv; continue
                segs[k].append(r["seg"][k]); tot+=viv; cob+=viv*min(1,60/r["seg"][k])
                ult[k]=ult.get(k,0)+300/r["seg"][k]*len(lote.MERCADOS[e])
                uso["usadas"]+=300/r["seg"][k]*len(lote.MERCADOS[e])
            t+=timedelta(minutes=5)
        print(f"{n:18} verba {teto}: gasta {uso['usadas']:.0f}, jogos com preço de até 60 s em {cob/tot:.0%} do tempo; intervalos",{k:round(sum(v)/len(v)) for k,v in segs.items() if v}); assert uso["usadas"]<=teto-100+8
confirmar._COTA["pago"]=None
# leitura + integração com o monitor da NBA
import aovivo_nba,sincronia,analista
N=datetime.now(timezone.utc); st=(N-timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
q=[]; RESTA=[20000]
def get(c,p):
    q.append((c,p.get("markets"),p.get("bookmakers")))
    if c=="/sports": return [],str(RESTA[0]),str(20000-RESTA[0])
    ev={"id":"e1","home_team":"Boston Celtics","away_team":"Miami Heat","commence_time":st}
    if c.endswith("/events"): return ([ev] if "nba" in c else []),None,None
    mk=lambda k,o:{"key":k,"last_update":datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),"outcomes":o}
    if c.endswith("/events/e1/odds"): return {"bookmakers":[{"key":"pinnacle","markets":[mk("alternate_totals",[{"name":n,"point":230.5,"price":1.95} for n in("Over","Under")])]}]},"1","1"
    n=len(p["markets"].split(",")); RESTA[0]-=n
    return [{**ev,"bookmakers":[{"key":"pinnacle","markets":[mk("totals",[{"name":"Over","point":226.5,"price":1.8},{"name":"Under","point":226.5,"price":2.1}]),mk("spreads",[{"name":"Boston Celtics","point":-5.5,"price":1.8},{"name":"Miami Heat","point":5.5,"price":2.1}])]}]},dict(ev,id="e2",home_team="A",away_team="B",bookmakers=[])],str(RESTA[0]),"9"
bot._get=get
P=acompanhar.basquete(cfg,"basketball_nba",{"id":7,"homeName":"Boston Celtics","awayName":"Miami Heat","start":st}); print("preço de perto:",P)
assert P["spreads"]=={-5.5:{"home":1.8,"away":2.1}} and 226.5 in P["totals"] and P["idade"]<=60
g=[x for x in q if x[0].endswith("nba/odds")]; assert len(g)==1 and confirmar._uso()["usadas"]>=2
n=len(q); acompanhar.basquete(cfg,"basketball_nba",{"id":7,"homeName":"Boston Celtics","awayName":"Miami Heat","start":st}); assert not [x for x in q[n:] if x[0].endswith("/odds")],"não repete antes do ritmo"
# checar inteiro da NBA com preço velho da cópia: só o de perto alerta
evk={"event":{"id":7,"homeName":"Boston Celtics","awayName":"Miami Heat","start":st},"liveData":{"matchClock":{"minute":24,"second":0,"running":False,"periodId":"HALF"},"score":{"home":"58","away":"52"}}}
coletor._json=lambda u,*a,**k:{"events":[evk]}; sincronia.lista_vazia=lambda u:False
stale={"totals":{226.5:{"over":1.5,"under":2.6},228.5:{"over":1.7,"under":2.2}},"spreads":{-5.5:{"home":1.5,"away":2.6}},"h2h":{},"times":{"home":{},"away":{}}}
def pn(*a): aovivo_nba.IDADE_PIN.update(s=500,placar=500); return {("Boston Celtics","Miami Heat"):stale}
aovivo_nba.quase=lambda *a,**k:None  # não grava a planilha das barradas
analista._get=lambda *a,**k:(_ for _ in ()).throw(OSError('sem ESPN'))
aovivo_nba.pinnacle_nba=pn; aovivo_nba._espn=lambda e:None; sincronia.diferenca=lambda *a:500
coletor.kambi_ofertas=lambda e,url=None:{"h2h":{},"totals":{226.5:{"Over":2.05,"Under":1.8}},"spreads":{-5.5:{"home":2.05,"away":1.8}},"parciais":{}}
al=aovivo_nba.checar(cfg,[],{}); acompanhar.marcar(al)
for a,_ in al: print("ALERTA",a["mercado"],a["selecao"],a["odd"],"ev",a["ev"],"idade",a["idade_justa"],a.get("preco_perto"))
assert al and all(a.get("preco_perto") and a["idade_justa"]<=60 for a,_ in al)
assert acompanhar.sem_repetir(stale["totals"],P["totals"])=={228.5:stale["totals"][228.5]}
# plano grátis: nenhuma consulta de perto
confirmar._COTA.update(ate=0,pago=None); lote.LOTES.clear(); lote._RITMO.update(ate=-1e9,v=None); acompanhar.JOGOS.clear(); RESTA[0]=200; bot._get=lambda c,p:(q.append((c,)) or ([],"200","300")); n=len(q)
assert acompanhar.basquete(cfg,"basketball_nba",{"id":7,"homeName":"Boston Celtics","awayName":"Miami Heat","start":st}) is None and not [x for x in q[n:] if "odds" in x[0]]; print("grátis: não gasta"); print("TUDO OK")
