"""Favorito perdendo no intervalo: o que acontece, e o histórico de recuperação do time ajuda a prever? football-data.co.uk (odds de antes do jogo).
Uso: python backtest/favorito_perdendo.py <pasta com temporada_divisao.csv>. Histórico só com jogos anteriores."""
import collections, csv, glob, io, math, sys
from datetime import datetime
from pathlib import Path
import numpy as np
J=[]
for f in glob.glob(sys.argv[1]+'/*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig','replace'))):
        try:
            d=next(datetime.strptime(r['Date'],m) for m in ('%d/%m/%Y','%d/%m/%y') if len(r['Date'])==(10 if m.endswith('Y') else 8))
            o=next((float(r[a]),float(r[b])) for a,b in (('PSH','PSA'),('AvgH','AvgA'),('BbAvH','BbAvA'),('B365H','B365A')) if r.get(a) and r.get(b))
            J.append((d,Path(f).stem[5:],r['HomeTeam'],r['AwayTeam'],int(r['HTHG']),int(r['HTAG']),int(r['FTHG']),int(r['FTAG']),*o))
        except (StopIteration,ValueError,KeyError,TypeError): pass
J.sort(key=lambda j:j[0]); print(len(J),'jogos',J[0][0].date(),'a',J[-1][0].date())
H=collections.defaultdict(list); G=[0,0]; R=[]
for d,lg,c,f,hc,hf,fc,ff,oc,of in J:
    casa=oc<of; odd=min(oc,of); fav=c if casa else f
    pro,con=(hc,hf) if casa else (hf,hc); fp,fcg=(fc,ff) if casa else (ff,fc)
    if odd<=1.8 and pro<con and G[0]>500:
        h=[x for x in H[fav] if (d-x[0]).days<=730]; k=6; base=G[1]/G[0]
        R.append(dict(dif=con-pro,odd=odd,casa=casa,rec=(sum(x[1] for x in h)+k*base)/(len(h)+k),n=len(h),marca=fp-pro,sofre=fcg-con,tot=fp-pro+fcg-con,fim=fp-fcg))
    for t,a,b,x,y in ((c,hc,hf,fc,ff),(f,hf,hc,ff,fc)):
        if a<b: H[t].append((d,x>=y)); G[0]+=1; G[1]+=x>=y
W=lambda v:(lambda p,n:f"{p:.0%}±{math.sqrt(p*(1-p)/n):.0%}")(np.mean(v),len(v)) if len(v) else '-'
print(f"qualquer time perdendo no intervalo: não perde em {G[1]/G[0]:.0%}")
def lin(n,q): print(f"  {n:34}{len(q):5} jogos | +1 gol {W([r['tot']>=1 for r in q])} | +2 {W([r['tot']>=2 for r in q])} | favorito marca {W([r['marca']>=1 for r in q])} | empata/vira {W([r['fim']>=0 for r in q])} | vira {W([r['fim']>0 for r in q])}")
for dif in (1,2,3):
    print(f"\nFavorito perdendo por {dif} no intervalo"); q=[r for r in R if r['dif']==dif]
    lin('todos',q); lin('super favorito (até 1.40)',[r for r in q if r['odd']<=1.4]); lin('favorito (1.41 a 1.80)',[r for r in q if r['odd']>1.4])
    if dif<3:
        lin('em casa',[r for r in q if r['casa']]); lin('fora',[r for r in q if not r['casa']])
        s=sorted(q,key=lambda r:r['rec']); t=len(s)//3
        for n,x in (('histórico de reação baixo',s[:t]),('médio',s[t:2*t]),('alto',s[2*t:])): lin(f"{n} ({np.mean([r['rec'] for r in x]):.0%})",x)
print('\nPeso de cada coisa (logística; favorito perdendo por 1 ou 2)')
q=[r for r in R if r['dif']<=2]
X=np.array([[1,math.log(r['odd']/1.6),r['dif']==2,r['casa'],(r['rec']-.3)*10] for r in q],float)
def logit(X,y):
    w=np.zeros(X.shape[1])
    for _ in range(30):
        p=1/(1+np.exp(-X@w)); w+=np.linalg.solve((X.T*(p*(1-p)))@X+np.eye(len(w))*.01,X.T@(y-p)-.01*w)
    p=1/(1+np.exp(-X@w)); return w,np.sqrt(np.diag(np.linalg.inv((X.T*(p*(1-p)))@X)))
for n,g in (('empata/vira',lambda r:r['fim']>=0),('favorito marca',lambda r:r['marca']>=1),('sai +1 gol',lambda r:r['tot']>=1),('sai +2 gols',lambda r:r['tot']>=2)):
    w,se=logit(X,np.array([g(r) for r in q],float)); print(f"  {n:15}",' | '.join(f"{a} {b:+.2f}±{c:.2f}" for a,b,c in zip(('base','odd','perde por 2','em casa','histórico +10 pts'),w,se)))
print('\nComparação: gols no 2º tempo')
def g2(n,q): t=[(j[6]+j[7])-(j[4]+j[5]) for j in q]; print(f"  {n:44}{len(t):6} jogos | média {np.mean(t):.2f} | +1 {W([x>=1 for x in t])} | +2 {W([x>=2 for x in t])}")
fv=lambda j:min(j[8],j[9]); pf=lambda j:(j[4]-j[5])*(1 if j[8]<j[9] else -1)
g2('todos os jogos',J); g2('jogos com favorito até 1.80',[j for j in J if fv(j)<=1.8]); g2('jogos com super favorito até 1.40',[j for j in J if fv(j)<=1.4])
g2('favorito ganhando por 2',[j for j in J if fv(j)<=1.8 and pf(j)==2]); g2('favorito perdendo por 2',[j for j in J if fv(j)<=1.8 and pf(j)==-2]); g2('super favorito perdendo por 1 ou 2',[j for j in J if fv(j)<=1.4 and pf(j) in(-1,-2)])
g2('sem favorito, alguém perdendo por 2',[j for j in J if fv(j)>1.8 and abs(j[4]-j[5])==2])
print('\n"A camisa pesa?" Clubes tradicionais, escolhidos antes de olhar o resultado; todo jogo em que o time perde por 1 ou 2 no intervalo')
CAMISA=set("Real Madrid|Barcelona|Ath Madrid|Bayern Munich|Dortmund|Man United|Man City|Liverpool|Arsenal|Chelsea|Tottenham|Juventus|Milan|Inter|Roma|Napoli|Paris SG|Marseille|Lyon|Ajax|PSV Eindhoven|Feyenoord|Benfica|Porto|Sp Lisbon|Galatasaray|Fenerbahce|Besiktas|Celtic|Rangers|Anderlecht|Club Brugge|Olympiakos|Panathinaikos|AEK|PAOK".split('|'))
nomes={j[2] for j in J}; print('  sem jogos na base:',sorted(CAMISA-nomes))
P=[]
for j in J:
    for casa in (True,False):
        t=j[2] if casa else j[3]; o,oa=(j[8],j[9]) if casa else (j[9],j[8]); d=(j[4]-j[5])*(1 if casa else -1)
        if d in(-1,-2): fim=(j[6]-j[7])*(1 if casa else -1); m=(j[6]-j[4]) if casa else (j[7]-j[5]); P.append((t,o,oa,d,casa,fim>=0,m>=1,(j[6]+j[7]-j[4]-j[5])>=1,j[0]))
def B(p): lo,la=math.log(p[1]),math.log(p[2]); return [1,lo,lo*lo,la,p[3]==-2,(p[3]==-2)*lo,p[4]]
X0=np.array([B(p) for p in P],float); cam=np.array([p[0] in CAMISA for p in P],float); fvx=np.array([p[1]<=1.8 for p in P])
for n,i in (('empata/vira',5),('o time marca',6),('sai +1 gol',7)):
    y=np.array([p[i] for p in P],float)
    for r,m in (('todos',np.ones(len(P),bool)),('só favoritos até 1.80',fvx)):
        w,se=logit(np.c_[X0,cam][m],y[m]); w0,_=logit(X0[m],y[m]); e=1/(1+np.exp(-X0[m]@w0)); c=cam[m]==1
        print(f"  {n:13}{r:24} camisa {w[-1]:+.2f}±{se[-1]:.2f} | grandes ({c.sum()}): esperado pela odd {e[c].mean():.1%}, real {y[m][c].mean():.1%} | outros ({(~c).sum()}): {e[~c].mean():.1%} -> {y[m][~c].mean():.1%}")
y=np.array([p[5] for p in P],float); w0,_=logit(X0,y); e=1/(1+np.exp(-X0@w0)); T=collections.defaultdict(list)
for p,a,b in zip(P,y,e): T[p[0]].append((p[8],a,b))
meio=J[len(J)//2][0]; A=[];Bb=[]
for t,v in T.items():
    a=[x[1]-x[2] for x in v if x[0]<meio]; b=[x[1]-x[2] for x in v if x[0]>=meio]
    if min(len(a),len(b))>=20: A.append(np.mean(a));Bb.append(np.mean(b))
r=np.corrcoef(A,Bb)[0,1]; print(f"  o time que reagiu acima da odd na 1ª metade dos anos repete na 2ª? correlação {r:+.2f} ({len(A)} times; acaso até ±{2/math.sqrt(len(A)):.2f})")
s=sorted(((np.sum([x[1]-x[2] for x in v])/(len(v)+30),len(v),np.mean([x[1] for x in v]),np.mean([x[2] for x in v]),t) for t,v in T.items() if t in CAMISA),reverse=True)
for x in s[:8]+s[-6:]: print(f"    {x[4]:15}{x[1]:4} vezes atrás | esperado {x[3]:.0%} real {x[2]:.0%}")
z=[(np.sum([x[1]-x[2] for x in v])/math.sqrt(sum(x[2]*(1-x[2]) for x in v))) for t,v in T.items() if len(v)>=30]; print(f"  espalhamento entre times: {np.std(z):.2f} (1,00 = só acaso; {len(z)} times)")
