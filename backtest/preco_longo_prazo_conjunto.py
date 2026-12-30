"""Regra de hoje x regra ajustada, no mesmo jogo, com sorteio de jogos para a margem de erro. Uso: python backtest/preco_longo_prazo_conjunto.py <pasta com nba.pkl e el.pkl de preco_longo_prazo.py preparar>"""
import pickle
import random
import sys

import preco_longo_prazo as P

sys.stdout.reconfigure(encoding='utf-8')
S=sys.argv[1]
def carrega(a):
    el,N,X=pickle.load(open(a,'rb')); X.sort(key=lambda x:(x[0],x[1])); return N,X
def soma(aps,N,col=2):
    d=[0.]*N; q=0
    for ap in aps:
        for x in ap:
            if x[col] is not None: d[x[0]]+=x[col]; q+=1
    return d,q
def dif(nome,a,b,N):
    for col,rot in((2,'30 s depois'),(1,'na hora')):
        (x,qa),(y,qb)=soma(a,N,col),soma(b,N,col); z=[j-i for i,j in zip(x,y)]; r=random.Random(2)
        bt=sorted(sum(r.choices(z,k=N)) for _ in range(600)); f=[sum(z[int(N*k/4):int(N*(k+1)/4)]) for k in range(4)]
        print(f"{nome:58} {rot:12} hoje {qa} ap {sum(x):+.1f} -> {qb} ap {sum(y):+.1f} | dif {sum(z):+.1f} (provável {bt[15]:+.0f} a {bt[584]:+.0f}; melhora em {sum(v>0 for v in bt)/6:.0f}%) fases {' '.join(f'{v:+.0f}' for v in f)}")
N,X=carrega(S+'/nba.pkl'); A=lambda *a,**k:P.apostas(X,*a,**k)
T=A('p','unibet',.05); H=A('s','unibet',.04); O=A('pt','unibet',.04)
for n,a in(('NBA total+handicap',[T,H]),('NBA total+handicap+over de um time',[T,H,O])):
    for c,r in((2,'30 s'),(1,'na hora')):
        d,q=soma(a,N,c); rr=random.Random(3); bt=sorted(sum(rr.choices(d,k=N)) for _ in range(600)); print(f"{n} {r}: {q} ap {sum(d):+.1f} un ({sum(d)/q:+.1%}) provável {bt[15]:+.0f} a {bt[584]:+.0f}; chance de lucro {sum(v>0 for v in bt)/6:.0f}%")
dif('total 24-35 só com 8%+ (36-44 segue 5%)',[T],[sorted(A('p','unibet',.08,faixa=(24,35))+[y for y in A('p','unibet',.05,faixa=(36,44)) if y[0] not in {z[0] for z in A('p','unibet',.08,faixa=(24,35))}])],N)
dif('total só dos 36 aos 44',[T],[A('p','unibet',.05,faixa=(36,44))],N)
dif('total com valor visto também 1 min antes',[T],[A('p','unibet',.05,firme=True)],N)
dif('total peso nosso 35%',[T],[A('p','unibet',.05,.35)],N)
dif('over de um time: 3% em vez de 4%',[O],[A('pt','unibet',.03)],N)
dif('over de um time: peso nosso 65%',[O],[A('pt','unibet',.04,.65)],N)
dif('handicap 3%',[H],[A('s','unibet',.03)],N); dif('handicap peso nosso 65%',[H],[A('s','unibet',.04,.65)],N)
N,X=carrega(S+'/el.pkl')
for c in('unibet','bet365'):
    h=A('s',c,.03); dif(f'EL handicap {c}: só 30-33',[h],[A('s',c,.03,faixa=(30,33))],N); dif(f'EL handicap {c}: peso nosso 35%',[h],[A('s',c,.03,.35)],N); dif(f'EL handicap {c}: 5%',[h],[A('s',c,.05)],N)
