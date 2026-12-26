"""Mede o que explica gol depois dos 45' e dos 60': confronto (ataques x defesas até a véspera), liga, placar. Ajusta na 1ª parte, testa na 2ª."""
import json, collections, math, sys
import numpy as np
D=json.load(open('dados/futebol_perfil.json',encoding='utf8'))
R=[]
for lg,x in D.items():
    J=sorted(x['jogos']); t=collections.defaultdict(lambda:[0,0,0]); tot=[0,0]; tar=0
    for d,c,f,gc,gf,_,mc,mf in J:
        if len(mc)!=gc or len(mf)!=gf: continue
        if min(t[c][0],t[f][0])>=5:
            med=tot[1]/tot[0]/2
            K=4 # encolhe para a média da liga
            a=lambda n:(t[n][1]+K*med)/(t[n][0]+K)/med
            b=lambda n:(t[n][2]+K*med)/(t[n][0]+K)/med
            conf=(a(c)*b(f)+a(f)*b(c))/2
            for M in (45,60):
                hc,hf=sum(m<=M for m in mc),sum(m<=M for m in mf)
                R.append((d,M,lg,conf,2*med,hc,hf,gc+gf-hc-hf))
        for n,p,s in ((c,gc,gf),(f,gf,gc)): t[n][0]+=1;t[n][1]+=p;t[n][2]+=s
        tot[0]+=1;tot[1]+=gc+gf
print(len(R)//2,'jogos')
def fit(X,y,l2=1.0,it=60):
    w=np.zeros(X.shape[1]); w[0]=math.log(y.mean())
    for _ in range(it):
        mu=np.exp(X@w); P=np.eye(len(w))*l2; P[0,0]=0
        w+=np.linalg.solve((X.T*mu)@X+P, X.T@(y-mu)-P@w)
    mu=np.exp(X@w); se=np.sqrt(np.diag(np.linalg.inv((X.T*mu)@X+P)))
    return w,se
po=lambda mu,k:1-sum(math.exp(-mu)*mu**i/math.factorial(i) for i in range(k))
for M in (45,60):
    q=sorted(r for r in R if r[1]==M); n=len(q); cut=n*6//10
    F=lambda r:[1,math.log(r[3]),math.log(r[4]/2.7),float(r[5]==r[6]),float(abs(r[5]-r[6])>=2),min(r[5]+r[6],4)]
    X=np.array([F(r) for r in q]);y=np.array([r[7] for r in q],float)
    w,se=fit(X,y); print(f"\n{M}': {n} jogos, gols depois {y.mean():.2f}, sai +1 gol em {np.mean(y>0):.0%}")
    for nome,a,b in zip(('base','confronto','liga','empate','dif2+','gols ja'),w,se): print(f"  {nome:10}{a:+.2f} ±{b:.2f}")
    w,_=fit(X[:cut],y[:cut]); mu=np.exp(X[cut:]@w); yt=y[cut:]
    ll=lambda m:np.mean(yt*np.log(m)-m)
    p=np.array([po(m,1) for m in mu]); z=yt>0
    print("  teste: ganho sobre a média",round((ll(mu)-ll(np.full(len(yt),y[:cut].mean())))*1000,1),"mil-nats; por faixa prevista:")
    o=np.argsort(p)
    for g in np.array_split(o,3): print(f"    previsto {p[g].mean():.0%} real {z[g].mean():.0%} ({len(g)})")
    c=np.array([r[3] for r in q])
    for nome,s in (("confronto <0.9",c<.9),("0.9-1.1",(c>=.9)&(c<1.1)),(">=1.1",c>=1.1)): print(f"    {nome}: +1 gol {np.mean(y[s]>0):.0%}, +2 {np.mean(y[s]>1):.0%} ({s.sum()})")
