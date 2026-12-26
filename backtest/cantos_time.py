"""Escanteios que QUEM PERDE por 1 ou 2 ainda bate até o fim: a conta da regra nova, testada em jogos que ela não viu. Narração da ESPN.
Uso: python backtest/cantos_time.py <pasta de narrações> <pasta futebol/jogos>"""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
A={}
for f in glob.glob(sys.argv[2]+'/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')): A[x['id']]=(Path(f).stem[:-5],x)
G=collections.defaultdict(list); C=collections.defaultdict(list); S=collections.defaultdict(list); L=collections.defaultdict(list)
for lg,x in A.values():
    if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None: continue
    for a,b in (('c','f'),('f','c')):
        k=(lg,x[a]['time']); G[k].append((x['id'],x[a]['gols']-x[b]['gols'])); C[k].append((x['id'],x[a]['escanteios'])); S[k].append((x['id'],x[b]['escanteios'])); L[lg].append(x[a]['escanteios'])
geral=np.mean([v for l in L.values() for v in l]); mliga={l:(sum(v)+40*geral)/(len(v)+40) for l,v in L.items()}
med=lambda D,k,i,base,p:(sum(v for j,v in D[k] if j!=i)+p*base)/(sum(j!=i for j,_ in D[k])+p)
R=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    i=Path(f).stem; lg,n=json.loads(Path(f).read_text(encoding='utf-8')); x=A[i][1]; nm=(x['c']['time'],x['f']['time']); co=[]; red=[]; sh=[]
    if x['c'].get('escanteios') is None or x['f'].get('escanteios') is None: continue
    for t,p,tp,tx in n:
        m=re.match(r'(\d+)',t)
        if not m or p not in (1,2): continue
        m=int(m.group(1)); u=tx.lower()
        if 'red card' in (tp+' '+u).lower(): red.append(m)
        if u.startswith('corner,'): co.append((p,m,0 if tx[8:].startswith(nm[0]) else 1 if tx[8:].startswith(nm[1]) else -1))
        elif u.startswith(('attempt','goal!')): sh.append((m,0 if f'({nm[0]})' in tx else 1))
    if not co or abs(sum(c[2]==0 for c in co)-x['c']['escanteios'])+abs(sum(c[2]==1 for c in co)-x['f']['escanteios'])>1: continue
    g=(x['c']['min_gols'],x['f']['min_gols'])
    for T in range(20,81,5):
        d=sum(m<=T for m in g[0])-sum(m<=T for m in g[1])
        if not 1<=abs(d)<=2 or any(r<=T for r in red): continue
        at=0 if d<0 else 1; a,b=(lg,nm[at]),(lg,nm[1-at]); ml=mliga[lg]; seg=lambda c:c[0]==2 and (c[1]>T or T==45) or c[0]==1 and c[1]>T
        R.append(dict(i=i,ini=x['inicio'],T=T,y=sum(c[2]==at and seg(c) for c in co),forca=med(G,a,i,0,5)-med(G,b,i,0,5),casa=at==0,d2=abs(d)==2,
            perfil=math.log((med(C,a,i,ml,10)/ml)*(med(S,b,i,ml,10)/ml)),liga=math.log(ml/geral),ja=sum(c[2]==at and not seg(c) for c in co)/T*45,ch=sum(s[1]==at and T-10<s[0]<=T for s in sh)))
R.sort(key=lambda r:r['ini']); y=np.array([r['y'] for r in R],float); print(len({r['i'] for r in R}),'jogos,',len(R),'momentos')
def X(rs,cols): return np.array([[1,math.log(97-r['T'])]+[float(r[c]) for c in cols] for r in rs],float)
def fit(X,y):
    w=np.zeros(X.shape[1]); w[1]=1; w[0]=math.log(y.sum()/np.exp(X[:,1]).sum())
    for _ in range(40): m=np.exp(X@w); w+=np.linalg.solve((X.T*m)@X+np.eye(len(w))*.01,X.T@(y-m))
    return w
corte=R[int(len(R)*.6)]['ini']; tr=np.array([r['ini']<corte for r in R]); ids={r['i']:k for k,r in enumerate(R)}
P0=[]; 
for nome,cols in (('só o tempo',[]),('+força',['forca']),('+força e mando',['forca','casa']),('+perfil de cantos',['forca','casa','perfil','liga']),('+2 gols',['forca','casa','perfil','liga','d2']),('+cantos já batidos',['forca','casa','perfil','liga','ja']),('+chutes 10 min',['forca','casa','perfil','liga','ch'])):
    A_=X(R,cols); w=fit(A_[tr],y[tr]); m=np.exp(A_[~tr]@w); ll=float(np.mean(y[~tr]*np.log(m)-m)); P0.append(ll); print(f"  {nome:22} ganho em jogos não vistos {1000*(ll-P0[0]):+.1f} |",' '.join(f"{c} {v:+.3f}" for c,v in zip(['base','tempo']+cols,w)))
cols=sys.argv[3].split(',') if len(sys.argv)>3 else ['forca','casa']; A_=X(R,cols); w=fit(A_[tr],y[tr]); m=np.exp(A_@w); disp=np.mean(((y-m)**2)[tr])/np.mean(m[tr]); r_=np.sum(m[tr]**2)/max(1e-9,np.sum(((y-m)**2-m)[tr])); print(f"dispersão {disp:.2f}; r da binomial negativa {r_:.1f}")
def sup(mu,k,r): 
    p=r/(r+mu); t=p**r; s=t
    for j in range(1,k): t*=(r+j-1)/j*(1-p); s+=t
    return 1-s
print('Acerto da conta em jogos não vistos: chance prevista -> o que aconteceu')
for n,c in (('todos',lambda r:True),('mais forte perdendo',lambda r:r['forca']>.6),('mais fraco perdendo',lambda r:r['forca']<-.6),('2º tempo',lambda r:r['T']>=45)):
    q=[k for k in np.where(~tr)[0] if c(R[k])]; z=[(sup(m[k],j,r_),y[k]>=j) for k in q for j in range(1,9)]; o=[]
    for a in (.25,.35,.45,.55,.65): v=[t for t in z if a<=t[0]<a+.1]; o.append(f"{np.mean([t[0] for t in v]):.0%} -> {np.mean([t[1] for t in v]):.0%} ({len(v)})" if v else '-')
    print(f"  {n:20}",' | '.join(o))
w=fit(A_,y); print('coeficientes com tudo:',dict(zip(['base','tempo']+cols,w.round(4)))); print('liga geral por time',round(geral,3))
