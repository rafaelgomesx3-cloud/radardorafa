"""Quem está perdendo se abre? Gols do 2º tempo x o que as odds de antes do jogo previam (total 2,5 e 1x2), por placar do intervalo e força
de quem perde. football-data.co.uk. Uso: python backtest/quem_perde_se_abre.py <pasta com temporada_divisao.csv>"""
import csv, glob, io, math, sys
from pathlib import Path
import numpy as np
def num(r,ks):
    for k in ks:
        try:
            v=[float(r[x]) for x in k]
            if min(v)>1: return v
        except (KeyError,ValueError,TypeError): pass
L=[]
for f in glob.glob(sys.argv[1]+'/*.csv'):
    for r in csv.DictReader(io.StringIO(Path(f).read_bytes().decode('utf-8-sig','replace'))):
        o=num(r,(('PSH','PSD','PSA'),('AvgH','AvgD','AvgA'),('BbAvH','BbAvD','BbAvA'),('B365H','B365D','B365A'))); t=num(r,(('P>2.5','P<2.5'),('Avg>2.5','Avg<2.5'),('BbAv>2.5','BbAv<2.5'),('B365>2.5','B365<2.5')))
        try: g=[int(r[k]) for k in ('HTHG','HTAG','FTHG','FTAG')]
        except (KeyError,ValueError,TypeError): continue
        if o and t: L.append((*o,*t,*g))
A=np.array(L,float); s=1/A[:,0]+1/A[:,1]+1/A[:,2]; pc,pf=1/A[:,0]/s,1/A[:,2]/s
po=(1/A[:,3])/(1/A[:,3]+1/A[:,4]); lg=np.log(po/(1-po)); dif=np.log(pc/pf)
hc,hf=A[:,5],A[:,6]; gc,gf=A[:,7]-hc,A[:,8]-hf; d=hc-hf
def poisson(X,y):
    w=np.zeros(X.shape[1]); w[0]=math.log(y.mean())
    for _ in range(25): m=np.exp(X@w); w+=np.linalg.solve((X.T*m)@X,X.T@(y-m))
    return np.exp(X@w)
um=np.ones(len(A)); ec=poisson(np.c_[um,lg,lg**2,dif,dif**2],gc); ef=poisson(np.c_[um,lg,lg**2,dif,dif**2],gf)
print(len(A),'jogos; esperado = só odds de antes do jogo, sem olhar o placar')
def raz(y,e): return f"{y.sum()/e.sum()-1:+.0%}±{math.sqrt(y.sum())/e.sum():.0%}"
def lin(n,m,casa):
    y,e=gc+gf,ec+ef
    if casa is None: return print(f"  {n:34}{m.sum():6} | gols {raz(y[m],e[m])} (média {y[m].mean():.2f}) | +1 gol {(y[m]>=1).mean():.0%}")
    a,ea=np.where(casa,gc,gf),np.where(casa,ec,ef); b,eb=y-a,e-ea
    print(f"  {n:34}{m.sum():6} | gols {raz(y[m],e[m])} (média {y[m].mean():.2f}) | +1 gol {(y[m]>=1).mean():.0%} | quem perde marca {raz(a[m],ea[m])} | quem ganha marca {raz(b[m],eb[m])}")
lin('0 x 0',(d==0)&(hc==0),None); lin('empate com gols',(d==0)&(hc>0),None)
casa=d<0; odd=np.where(casa,A[:,0],A[:,2])
for k in (1,2,3):
    print(f"Perdendo por {k}"); q=abs(d)==k
    for n,a,b in (('todos',0,99),('super favorito (até 1.40)',0,1.4),('favorito (1.41-1.80)',1.4,1.8),('parelho (1.81-2.60)',1.8,2.6),('azarão leve (2.61-4.00)',2.6,4),('azarão (4.01-7.00)',4,7),('grande azarão (7.01+)',7,99)):
        m=q&(odd>a)&(odd<=b)
        if m.sum()>20: lin(n,m,casa)
    lin('azarão (4.01+) em casa',q&(odd>4)&casa,casa); lin('azarão (4.01+) fora',q&(odd>4)&~casa,casa)
