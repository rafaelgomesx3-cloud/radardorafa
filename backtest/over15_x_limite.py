"""Over 1.5 no intervalo x over limite mais tarde, por campeonato. Uso: python backtest/over15_x_limite.py <pasta futebol/jogos da base privada>
Previsão sempre só com jogos anteriores (times e liga encolhidos para a média)."""
import collections, glob, json, math, sys
from pathlib import Path
import numpy as np
J=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    d=json.loads(Path(f).read_text(encoding='utf-8')); d=d if isinstance(d,list) else d.get('jogos',d); d=d.values() if isinstance(d,dict) else d
    for x in d:
        c,v=x['c'],x['f']
        if x.get('prorrogacao') or len(c['min_gols'])!=c['gols'] or len(v['min_gols'])!=v['gols']: continue
        J.append((x.get('data') or x.get('inicio'),Path(f).stem[:-5],c['time'],v['time'],sorted(c['min_gols']),sorted(v['min_gols'])))
J.sort(key=lambda j:str(j[0])); print(len(J),'jogos,',len({j[1] for j in J}),'campeonatos,',J[0][0],'a',J[-1][0])
T=collections.defaultdict(lambda:[0,0,0]); L=collections.defaultdict(lambda:[0,0,0,0]); G=[0,0,0,0]
R=[]
for d,lg,c,f,mc,mf in J:
    a=mc+mf; n2=sum(m>45 for m in a); n60=sum(m>60 for m in a)
    if G[0]>=300:
        gm=G[1]/G[0]; K=20
        lt=(L[lg][1]+K*gm)/(L[lg][0]+K); l2=(L[lg][2]+K*G[2]/G[0])/(L[lg][0]+K)
        s=lambda t,i:(T[lg,t][i]+5*lt/2)/(T[lg,t][0]+5)/(lt/2)
        conf=(s(c,1)*s(f,2)+s(f,1)*s(c,2))/2
        R.append(dict(d=d,lg=lg,conf=conf,l2=l2,g2=G[2]/G[0],lt=lt,mc=mc,mf=mf,ok=min(T[lg,c][0],T[lg,f][0])>=5,nl=L[lg][0]))
    for t,p,q in ((c,len(mc),len(mf)),(f,len(mf),len(mc))): T[lg,t][0]+=1;T[lg,t][1]+=p;T[lg,t][2]+=q
    for z in (L[lg],G): z[0]+=1;z[1]+=len(a);z[2]+=n2;z[3]+=n60
pl=lambda r,M:(sum(m<=M for m in r['mc']),sum(m<=M for m in r['mf']))
dep=lambda r,M:sum(m>M for m in r['mc']+r['mf'])
po=lambda mu,k:1-sum(math.exp(-mu)*mu**i/math.factorial(i) for i in range(k))
W=lambda k,n:f"{k/n:.0%}±{math.sqrt(k/n*(1-k/n)/n):.0%}" if n else '-'
print('\n1) No intervalo'); 
for nome,q in (('0x0',[r for r in R if sum(pl(r,45))==0]),('1x0/0x1',[r for r in R if sum(pl(r,45))==1])):
    fal=2 if nome=='0x0' else 1; print(' ',nome,len(q),'jogos; Over 1.5 bate',W(sum(dep(r,45)>=fal for r in q),len(q)),'odd justa',round(len(q)/sum(dep(r,45)>=fal for r in q),2))
print('\n2) Gols no 2º tempo por campeonato, e Over 1.5 a partir de 0x0')
for lg in sorted({r['lg'] for r in R},key=lambda l:-L[l][2]/L[l][0]):
    q=[r for r in R if r['lg']==lg and sum(pl(r,45))==0]; q7=[r for r in R if r['lg']==lg and abs(pl(r,70)[0]-pl(r,70)[1])<=1]
    print(f"  {lg:26}{L[lg][0]:4} jogos  2ºT {L[lg][2]/L[lg][0]:.2f} gols | 0x0->Over1.5 {W(sum(dep(r,45)>=2 for r in q),len(q)):>9} ({len(q)}) | +1 gol após 70' {W(sum(dep(r,70)>=1 for r in q7),len(q7)):>9} ({len(q7)})")
print('\n3) Peso do campeonato e do confronto (gols depois do minuto M; Poisson; treino = 1ª metade, teste = 2ª)')
def fit(X,y):
    w=np.zeros(X.shape[1]);w[0]=math.log(y.mean())
    for _ in range(50):
        mu=np.exp(X@w);P=np.eye(len(w));P[0,0]=0;w+=np.linalg.solve((X.T*mu)@X+P,X.T@(y-mu)-P@w)
    return w,np.sqrt(np.diag(np.linalg.inv((X.T*np.exp(X@w))@X+P)))
q=[r for r in R if r['ok']]
for M in (45,60,70):
    y=np.array([dep(r,M) for r in q],float); C=np.log([r['conf'] for r in q]);LL=np.log([r['l2']/r['g2'] for r in q]);o=np.ones(len(q));h=len(q)//2
    w,se=fit(np.c_[o,C,LL],y); print(f"  {M}': n={len(q)} por minuto {y.mean()/(94-M):.4f} | confronto {w[1]:+.2f}±{se[1]:.2f} | campeonato {w[2]:+.2f}±{se[2]:.2f}")
    ll=lambda m:float(np.mean(y[h:]*np.log(m)-m))*1000
    b=ll(np.full(len(y)-h,y[:h].mean())); out=[]
    for n,X in (('confronto',np.c_[o,C]),('campeonato',np.c_[o,LL]),('os dois',np.c_[o,C,LL])):
        ww,_=fit(X[:h],y[:h]); out.append(f"{n} {ll(np.exp(X[h:]@ww))-b:+.1f}")
    print('     ganho no teste:',', '.join(out))
print("\n4) Over 1.5 no intervalo com 0x0, por chance prevista (pesos da 1ª metade, só jogos da 2ª)")
h=len(q)//2; X=lambda s:np.c_[np.ones(len(s)),np.log([r['conf'] for r in s]),np.log([r['l2']/r['g2'] for r in s])]
w,_=fit(X(q[:h]),np.array([dep(r,45) for r in q[:h]],float)); z=[r for r in q[h:] if sum(pl(r,45))==0]; mu=np.exp(X(z)@w)
p=np.array([po(m,2) for m in mu]); k=np.array([dep(r,45)>=2 for r in z])
for a,b in ((0,.48),(.48,.52),(.52,.56),(.56,1)):
    s=(p>=a)&(p<b); print(f"  previsto {a:.0%}-{b:.0%}: {s.sum()} jogos, bateu {W(k[s].sum(),s.sum())}")
print("\n5) O mesmo jogo 0x0 no intervalo: quem espera")
z=[r for r in R if sum(pl(r,45))==0]
for M in (60,65,70,75):
    s=[r for r in z if abs(pl(r,M)[0]-pl(r,M)[1])<=1]; zz=[r for r in z if sum(pl(r,M))==0]
    print(f"  aos {M}': ainda 0x0 em {W(len(zz),len(z))}; nesses Over 1.5 ainda bate {W(sum(dep(r,M)>=2 for r in zz),len(zz))}, over limite {W(sum(dep(r,M)>=1 for r in zz),len(zz))} | todos com até 1 gol de diferença: over limite {W(sum(dep(r,M)>=1 for r in s),len(s))} ({len(s)})")
print('\n6) Peso usando a média TOTAL de gols da liga (é o que o monitor tem na tabela)')
gm=np.mean([r['lt'] for r in q]); print('  média de gols por jogo',round(float(gm),2))
for M in (45,60,70):
    s=[r for r in q if abs(pl(r,M)[0]-pl(r,M)[1])<=2]; y=np.array([dep(r,M) for r in s],float); X=np.c_[np.ones(len(s)),np.log([r['conf'] for r in s]),np.log([r['lt']/gm for r in s])]
    w,se=fit(X,y); print(f"  {M}': base/min {math.exp(w[0])/(94-M):.4f} | confronto {w[1]:+.2f}±{se[1]:.2f} | campeonato {w[2]:+.2f}±{se[2]:.2f}")
print("  over limite: conta (0,035/min, confronto^0,35, liga^0,6) x real, por faixa prevista")
for M in (65,70,75,80):
    s=[r for r in q if abs(pl(r,M)[0]-pl(r,M)[1])<=1]; p=np.array([po(.035*(94-M)*r['conf']**.35*(r['lt']/gm)**.6,1) for r in s]); k=np.array([dep(r,M)>0 for r in s]); o=np.argsort(p)
    print(f"  {M}':",' | '.join(f"{p[g].mean():.0%} -> {W(k[g].sum(),len(g))}" for g in np.array_split(o,3)))
