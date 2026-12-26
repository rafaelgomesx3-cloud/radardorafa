"""0 x 0 no intervalo: os lances do 1º tempo (narração da ESPN) ajudam a prever 2 gols ou mais no 2º? Uso: python stats_1t.py <pasta ht> <pasta futebol/jogos>"""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
A={}
for f in glob.glob(sys.argv[2]+'/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')): A[x['id']]=(Path(f).stem[:-5],x)
L=collections.defaultdict(lambda:[0,0])
for lg,x in A.values(): L[lg][0]+=1;L[lg][1]+=x['c']['gols']+x['f']['gols']
G=sum(v[1] for v in L.values())/sum(v[0] for v in L.values())
R=[];tipos=collections.Counter();lidas=0
for f in glob.glob(sys.argv[1]+'/*.json'):
    lidas+=1; lg,n=json.loads(Path(f).read_text(encoding='utf-8')); x=A[Path(f).stem][1]
    mn=lambda t:int(re.match(r'\d+',t).group()) if re.match(r'\d+',t) else None
    p1=[l for l in n if mn(l[0]) is not None and mn(l[0])<=45]
    if len(p1)<15: continue
    s=dict(ch=0,sg=0,ca=0,fa=0)
    for t,_,tp,tx in p1:
        u=tx.lower(); tipos[tp]+=1
        if u.startswith('attempt') or 'hits the' in u and 'post' in u: s['ch']+=1; s['sg']+=u.startswith('attempt saved')
        elif u.startswith('corner'): s['ca']+=1
        elif u.startswith('foul'): s['fa']+=1
    if s['ch']+s['ca']==0: continue
    a=x['c']['min_gols']+x['f']['min_gols']; R.append((x['inicio'],lg,s,len(a),(L[lg][1]+20*G)/(L[lg][0]+20)/G))
R.sort(key=lambda r:r[0]); y=np.array([r[3] for r in R],float); n=len(R); print(lidas,'lidos,',n,'com narração; Over 1.5:',f"{np.mean(y>=2):.0%}")
V={k:np.array([r[2][k] for r in R],float) for k in ('ch','sg','ca','fa')}; lig=np.log([r[4] for r in R])
W=lambda m:f"{np.mean(y[m]>=2):.0%}±{math.sqrt(np.mean(y[m]>=2)*(1-np.mean(y[m]>=2))/m.sum()):.0%} ({m.sum()})" if m.sum() else '-'
for k,c in (('ch',(8,11,14)),('sg',(2,4,5)),('ca',(3,5,7)),('fa',(9,12,15))):
    b=(-1,)+c+(999,); print(f"  {k}: média {V[k].mean():.1f} |",' | '.join(f"{b[i] if i else 0}-{b[i+1]-1 if i<3 else '+'}: {W((V[k]>=b[i])&(V[k]<b[i+1]))}" for i in range(4)))
m=(V['ch']>=10)&(V['sg']>=4); print('  regra de hoje (10+ chutes e 4+ no gol):',W(m),'| resto',W(~m))
def fit(X,y):
    w=np.zeros(X.shape[1]);w[0]=math.log(y.mean())
    for _ in range(50):
        mu=np.exp(X@w);P=np.eye(len(w))*4;P[0,0]=0;w+=np.linalg.solve((X.T*mu)@X+P,X.T@(y-mu)-P@w)
    return w,np.sqrt(np.diag(np.linalg.inv((X.T*np.exp(X@w))@X+P)))
z=lambda v:(v-v.mean())/v.std()
X=np.c_[np.ones(n),lig,z(V['ch']),z(V['sg']),z(V['ca']),z(V['fa'])]; w,se=fit(X,y)
for a,b,c in zip(('base','liga','chutes','no gol','escanteios','faltas'),w,se): print(f"  {a:10}{b:+.3f} ±{c:.3f}")
h=n//2; ll=lambda m:float(np.mean(y[h:]*np.log(m)-m))*1000; b=ll(np.full(n-h,y[:h].mean()))
for nome,c in (('liga',[0,1]),('liga+no gol',[0,1,3]),('liga+chutes',[0,1,2]),('tudo',range(6))):
    ww,_=fit(X[:h][:,list(c)],y[:h]); mu=np.exp(X[h:][:,list(c)]@ww); p=1-np.exp(-mu)*(1+mu); o=np.argsort(p); k=y[h:]>=2
    print(f"  teste {nome}: ganho {ll(mu)-b:+.1f} |",' | '.join(f"{p[g].mean():.0%} -> {k[g].mean():.0%} ({len(g)})" for g in np.array_split(o,3)))
