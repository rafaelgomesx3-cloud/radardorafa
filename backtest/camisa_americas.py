"""A camisa pesa no Brasil, na Argentina e no México? Minutos dos gols da ESPN + odds de fechamento do football-data. Uso: python camisa_americas.py <pasta>"""
import collections, csv, io, json, math, sys
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
O=Path(sys.argv[1]); GR={'bra.1':"Flamengo|Corinthians|Palmeiras|São Paulo|Santos|Vasco da Gama|Fluminense|Botafogo|Grêmio|Internacional|Cruzeiro|Atlético-MG".split('|'),
 'arg.1':"Boca Juniors|River Plate|Racing Club|Independiente|San Lorenzo".split('|'),'mex.1':"América|Guadalajara|Cruz Azul|Pumas UNAM".split('|')}  # escolhidos antes do resultado
P=[];T=collections.defaultdict(list);G2=collections.defaultdict(list)
for lg,cs in (('bra.1','BRA'),('arg.1','ARG'),('mex.1','MEX')):
    E={}
    for f in O.glob(lg+'_*.json'):
        for x in json.loads(f.read_text(encoding='utf-8')):
            if len(x[5])==x[3] and len(x[6])==x[4]: E[x[0],x[1]]=x
    D=collections.defaultdict(list)
    for r in csv.DictReader(io.StringIO((O/f'{cs}.csv').read_text(encoding='utf-8-sig'))):
        o=next(((r[a],r[b]) for a,b in (('PSCH','PSCA'),('AvgCH','AvgCA')) if r[a] and r[b]),None)
        if o and r['HG']: D[datetime.strptime(r['Date'],'%d/%m/%Y').date()].append((r['Home'],r['Away'],int(r['HG']),int(r['AG']),*map(float,o)))
    cand=lambda x:[y for k in (-1,0,1) for y in D.get((datetime.fromisoformat(x[0].replace('Z','+00:00'))+timedelta(days=k)).date(),[]) if y[2]==x[3] and y[3]==x[4]]
    M=collections.defaultdict(collections.Counter)
    for x in E.values():
        for y in cand(x): M[x[1]][y[0]]+=1; M[x[2]][y[1]]+=1
    mapa={a:c.most_common(1)[0][0] for a,c in M.items() if c.most_common(1)[0][1]>=5}
    nomes={x[1] for x in E.values()}; print(lg,len(E),'jogos; grandes fora da base:',[n for n in GR[lg] if n not in nomes], end='; ')
    n=0
    for x in E.values():
        y=[y for y in cand(x) if mapa.get(x[1])==y[0] and mapa.get(x[2])==y[1]]
        if len(y)!=1: continue
        n+=1; ht=[sum(m<=45 for m in x[5]),sum(m<=45 for m in x[6])]; G2[lg].append(x[3]+x[4]-sum(ht))
        for i in (0,1):
            d=ht[i]-ht[1-i]
            if d in(-1,-2):
                p=(x[1+i],y[0][4+i],y[0][5-i],d,i==0,x[3+i]>=x[4-i],x[3+i]>ht[i],x[3]+x[4]>sum(ht),x[0],lg,x[1+i] in GR[lg],x[3]+x[4]-sum(ht)); P.append(p); T[p[0]].append(p)
    print(n,'com odds')
def logit(X,y):
    w=np.zeros(X.shape[1])
    for _ in range(30):
        p=1/(1+np.exp(-X@w)); w+=np.linalg.solve((X.T*(p*(1-p)))@X+np.eye(len(w))*.01,X.T@(y-p)-.01*w)
    p=1/(1+np.exp(-X@w)); return w,np.sqrt(np.diag(np.linalg.inv((X.T*(p*(1-p)))@X)))
def B(p): a,b=math.log(p[1]),math.log(p[2]); return [1,a,a*a,b,p[3]==-2,p[4],p[9]=='arg.1',p[9]=='mex.1']
X=np.array([B(p) for p in P],float); g=np.array([p[10] for p in P])
for n,i in (('marca',6),('sai +1 gol',7),('empata/vira',5)):
    y=np.array([p[i] for p in P],float); w0,_=logit(X,y); e=1/(1+np.exp(-X@w0))
    for r,m in (('os três',np.ones(len(P),bool)),*((l,np.array([p[9]==l for p in P])) for l in GR)):
        w,se=logit(np.c_[X[:,:6] if r!='os três' else X,g][m],y[m]); w1,_=logit(X[:,:6][m],y[m]) if r!='os três' else (w0,0); e=1/(1+np.exp(-(X[:,:6] if r!='os três' else X)[m]@w1)); c=g[m]
        print(f"  {n:12}{r:8} camisa {w[-1]:+.2f}±{se[-1]:.2f} | grandes ({c.sum()}) esperado {e[c].mean():.1%} real {y[m][c].mean():.1%}")
print('\nFavorito perdendo por 1 ou 2 no intervalo')
for l in ('os três',*GR):
    base=[x for k in GR for x in G2[k]] if l=='os três' else G2[l]
    for n,a,b in (('super até 1.40',0,1.4),('favorito 1.41-1.80',1.4,1.8)):
        q=[p for p in P if a<p[1]<=b and (l=='os três' or p[9]==l)]
        if q: print(f"  {l:8}{n:20}{len(q):4} | gols no 2ºT {np.mean([p[11] for p in q]):.2f} (média da liga {np.mean(base):.2f}) | +1 gol {np.mean([p[7] for p in q]):.0%} | marca {np.mean([p[6] for p in q]):.0%} | empata/vira {np.mean([p[5] for p in q]):.0%}")
