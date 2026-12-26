"""Trocação com alguém perdendo por 1 ou 2: sai mais gol? Lances da narração da ESPN, com a mesma regra do robô (aovivo.trocacao_ok, últimos 10 min).
Uso: python backtest/trocacao_perdendo.py <pasta de narrações> <pasta futebol/jogos>"""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
A={}
for f in glob.glob(sys.argv[2]+'/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')): A[x['id']]=(Path(f).stem[:-5],x)
L=collections.defaultdict(list); F=collections.defaultdict(list)
for lg,x in A.values():
    a,b=x['c']['gols'],x['f']['gols']; L[lg].append(a+b); F[lg,x['c']['time']].append(a-b); F[lg,x['f']['time']].append(b-a)
R=[]; lidos=0
for f in glob.glob(sys.argv[1]+'/*.json'):
    lg,n=json.loads(Path(f).read_text(encoding='utf-8')); x=A[Path(f).stem][1]; nm=(x['c']['time'],x['f']['time']); sh=[[],[]]; red=[]; perd=0
    for t,p,tp,tx in n:
        m=re.match(r'(\d+)',t)
        if not m or p not in (1,2): continue
        m=int(m.group(1))+(0.5 if '+' in t else 0); u=tx.lower()
        if 'red card' in (tp+u).lower(): red.append(m)
        gol=tp.lower().startswith(('goal','penalty - scored')) or u.startswith("goal!")
        if not (u.startswith('attempt') or tp.lower().startswith('shot') or gol): continue
        lado=[k for k in (0,1) if (f'({nm[k]})' in tx or f'({nm[k]}'[:14] in tx)]
        if len(lado)!=1: perd+=1; continue
        sh[lado[0]].append((m,gol or u.startswith('attempt saved') or tp=='Shot On Target'))
    if len(sh[0])+len(sh[1])<6 or perd>3: continue
    lidos+=1; gc,gf=x['c']['min_gols'],x['f']['min_gols']; liga=(sum(L[lg])+20*2.8)/(len(L[lg])+20)/2.8
    md=lambda k,g:(sum(F[lg,nm[k]])-g)/(len(F[lg,nm[k]])+4)
    d0=x['c']['gols']-x['f']['gols']; forca=md(0,d0)-md(1,-d0)
    for T in (30,55,60,65,70,75):
        c,v=sum(m<=T for m in gc),sum(m<=T for m in gf); d=c-v
        if not 1<=abs(d)<=2 or any(r<=T for r in red): continue
        at=0 if d<0 else 1; w=[[s for s in sh[k] if T-10<s[0]<=T] for k in (0,1)]; ca,cg=len(w[at]),len(w[1-at]); sg=sum(s[1] for k in w for s in k); sa=sum(s[1] for s in w[at])
        R.append(dict(j=f,T=T,d=abs(d),tro=ca>=2 and cg>=2 and (ca+cg>=5 or sg>=2),abe=ca>=3 and cg>=1 and (ca+cg>=5 or sa>=1),ca=ca,cg=cg,liga=liga,
            fraco=(forca if at==0 else -forca)<0,rest=sum(m>T for m in gc+gf),gp=sum(m>T for m in (gc if at==0 else gf))))
print(lidos,'jogos com narração;',len(R),'momentos com alguém perdendo por 1 ou 2, sem expulsão')
def W(q,k=1): 
    if len(q)<5: return f'- ({len(q)})'
    p=np.mean([r['rest']>=k for r in q]); return f"{p:.0%}±{math.sqrt(p*(1-p)/len(q)):.0%} ({len(q)})"
for nome,cond in (('todos',lambda r:True),('perde por 1',lambda r:r['d']==1),('perde por 2',lambda r:r['d']==2),('quem perde é o mais fraco',lambda r:r['fraco']),('quem perde é o mais forte',lambda r:not r['fraco']),('por 2 e o mais fraco',lambda r:r['d']==2 and r['fraco'])):
    print(f"\n{nome}: chance de sair mais um gol")
    for T in (30,60,65,70,75):
        q=[r for r in R if cond(r) and r['T']==T]; print(f"  {T}' | trocação {W([r for r in q if r['tro']])} | só quem perde ataca {W([r for r in q if r['ca']>=3 and r['cg']<=1])} | jogo parado (0-2 chutes) {W([r for r in q if r['ca']+r['cg']<=2])} | todos {W(q)}")
print('\nRitmo de gols até o fim comparado ao resto, mesmos minuto, liga e diferença (Poisson; erro por jogo)')
ids={j:i for i,j in enumerate({r['j'] for r in R})}
def fit(q,cols):
    X=np.array([[r['T']==t for t in (30,55,60,65,70,75)]+[math.log(r['liga']),r['d']==2,r['fraco']]+[g(r) for _,g in cols] for r in q],float)
    y=np.array([r['rest'] for r in q],float); w=np.zeros(X.shape[1]); w[:6]=math.log(y.mean()); P=np.eye(len(w))*.01
    for _ in range(40): m=np.exp(X@w); H=(X.T*m)@X+P; w+=np.linalg.solve(H,X.T@(y-m)-P@w)
    s=X*(y-np.exp(X@w))[:,None]; g=np.zeros((len(ids),X.shape[1])); np.add.at(g,[ids[r['j']] for r in q],s); V=np.linalg.inv(H); se=np.sqrt(np.diag(V@(g.T@g)@V))
    return ' | '.join(f"{n} {math.exp(b)-1:+.0%}±{e:.0%}" for (n,_),b,e in zip(cols,w[9:],se[9:]))
T1=[('trocação',lambda r:r['tro'])]
for n,c in (('todos',lambda r:True),('60 a 75 min',lambda r:r['T']>=60),('perde por 2',lambda r:r['d']==2),('mais fraco perdendo',lambda r:r['fraco']),('mais forte perdendo',lambda r:not r['fraco'])):
    q=[r for r in R if c(r)]; print(f"  {n:22}",fit(q,T1),'|| chutes: ',fit(q,[('cada chute de quem perde',lambda r:min(r['ca'],6)),('cada chute de quem ganha',lambda r:min(r['cg'],6))]))
