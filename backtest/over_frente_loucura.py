"""Jogo louco dos 46 aos 65': com intensidade muito forte, 3+ gols ou 2+ gols em 15 min, saem mais 1, 2 ou 3?
Uso: python backtest/over_frente_loucura.py <pasta de narrações>"""
import contextlib,io,runpy,sys
import numpy as np
sys.argv=['x',sys.argv[1]]
with contextlib.redirect_stdout(io.StringIO()): J=runpy.run_path('backtest/over15_intensidade.py')['J']
R=[]
for i,(ch,no,go,verm) in enumerate(J):
    for T in range(50,66,5):
        if verm>T:
            R.append((i,T,sum(m<=T for m in go),sum(T-10<m<=T for m in ch),sum(T-10<m<=T for m in no),sum(m>T for m in go),sum(m<=T for m in ch),sum(m<=T for m in no),sum(T-15<m<=T for m in go)))
I,T,G,C,N,Y,CT,NT,GR=np.array(R,float).T; I=I.astype(int)
W=np.random.default_rng(1).multinomial(len(J),np.ones(len(J))/len(J),400)
f=(C>=6)|(N>=3)
for k in (1,2,3):
    B=np.array([{t:(Y[T==t]>=k).mean() for t in range(50,66,5)}[t] for t in T]); V=(Y>=k).astype(float)
    print(f'mais {k} gol(s)')
    for n,q in (('todos',G>=0),('muito forte',f),('muito forte, 1 gol',f&(G==1)),('muito forte, 2 gols',f&(G==2)),('muito forte, 3+ gols',f&(G>=3)),('3+ gols, qualquer ritmo',G>=3),('2 gols, qualquer ritmo',G==2),('loucura: 3+ gols e 9+ no gol no jogo',(G>=3)&(NT>=9)),('jogo todo 18+ chutes e 8+ no gol',(CT>=18)&(NT>=8)),('2+ gols nos ultimos 15 min',GR>=2)):
        a,b,c=np.bincount(I[q],V[q],len(J)),np.bincount(I[q],B[q],len(J)),np.bincount(I[q],minlength=len(J))
        with np.errstate(all='ignore'): e=196*np.nanstd(((W@a)-(W@b))/(W@c))
        print(f'  {n:38}{len(set(I[q])):5} jogos | {V[q].mean():.0%} (média {B[q].mean():.0%}) | {100*(V[q]-B[q]).mean():+.1f} ±{e:.0f}')
