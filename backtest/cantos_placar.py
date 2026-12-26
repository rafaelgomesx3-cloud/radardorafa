"""Escanteios que ainda saem no 1º tempo e no 2º, conforme placar, força, trocação, pressão e clube tradicional. Narração da ESPN.
Uso: python backtest/cantos_placar.py <pasta de narrações> <pasta futebol/jogos>"""
import collections, glob, json, math, re, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import futebol_perfil  # noqa: E402
SK={'eng.1':'soccer_epl','eng.2':'soccer_efl_champ','esp.1':'soccer_spain_la_liga','ger.1':'soccer_germany_bundesliga','ita.1':'soccer_italy_serie_a','fra.1':'soccer_france_ligue_one','ned.1':'soccer_netherlands_eredivisie','por.1':'soccer_portugal_primeira_liga','tur.1':'soccer_turkey_super_league','sco.1':'soccer_spl','bel.1':'soccer_belgium_first_div','bra.1':'soccer_brazil_campeonato','arg.1':'soccer_argentina_primera_division','mex.1':'soccer_mexico_ligamx'}
A={}
for f in glob.glob(sys.argv[2]+'/*.json'):
    for x in json.loads(Path(f).read_text(encoding='utf-8')): A[x['id']]=(Path(f).stem[:-5],x)
F=collections.defaultdict(list); K=collections.defaultdict(list)
for lg,x in A.values():
    a,b=x['c']['gols'],x['f']['gols']; F[lg,x['c']['time']].append(a-b); F[lg,x['f']['time']].append(b-a); K[lg].append((x['c'].get('escanteios') or 0)+(x['f'].get('escanteios') or 0))
R=[]; ok=0
for f in glob.glob(sys.argv[1]+'/*.json'):
    lg,n=json.loads(Path(f).read_text(encoding='utf-8')); x=A[Path(f).stem][1]; nm=(x['c']['time'],x['f']['time']); co=[]; sh=[]; red=[]
    for t,p,tp,tx in n:
        m=re.match(r'(\d+)',t)
        if not m or p not in (1,2): continue
        m=int(m.group(1)); u=tx.lower()
        if 'red card' in (tp+' '+u).lower(): red.append(m)
        if u.startswith('corner,'): co.append((p,m,0 if tx[8:].startswith(nm[0]) else 1 if tx[8:].startswith(nm[1]) else -1))
        elif u.startswith(('attempt','goal!')) or tp.startswith('Shot'): sh.append((p,m,u.startswith(('goal!','attempt saved')) or tp=='Shot On Target',0 if f'({nm[0]})' in tx else 1 if f'({nm[1]})' in tx else -1))
    tot=(x['c'].get('escanteios') or 0)+(x['f'].get('escanteios') or 0)
    if not co or abs(len(co)-tot)>1 or any(c[2]<0 for c in co): continue
    ok+=1; g=(x['c']['min_gols'],x['f']['min_gols']); md=lambda k,d:(sum(F[lg,nm[k]])-d)/(len(F[lg,nm[k]])+4); d0=x['c']['gols']-x['f']['gols']; fo=md(0,d0)-md(1,-d0)
    cam=[futebol_perfil.camisa(SK.get(lg,''),t) for t in nm]
    for tempo,T in ((1,15),(1,25),(1,35),(2,45),(2,55),(2,60),(2,70),(2,80)):
        if any(r<=T for r in red): continue
        d=sum(m<=T for m in g[0])-sum(m<=T for m in g[1]); at=0 if d<0 else 1; fut=[c for c in co if c[0]==tempo and (c[1]>T)]
        w=[s for s in sh if T-10<s[1]<=T and (T!=45 or s[0]==1)]; ca=[sum(s[3]==k for s in w) for k in (0,1)]; sg=sum(s[2] for s in w)
        R.append(dict(j=f,t=tempo,T=T,d=abs(d),r=len(fut),rp=sum(c[2]==at for c in fut),forte=(fo if at==0 else -fo),cam=bool(d and cam[at]),ch=len(w),chp=ca[at],tro=min(ca)>=2 and (sum(ca)>=5 or sg>=2),
          cj=sum(1 for c in co if c[1]<=T and (c[0]==1 or tempo==2)),liga=math.log((sum(K[lg])+20*9.7)/(len(K[lg])+20)/9.7),casa=at==0))
print(ok,'jogos com todos os escanteios narrados')
ids={j:i for i,j in enumerate({r['j'] for r in R})}
def fit(q,cols,alvo='r'):
    Ts=sorted({r['T'] for r in q}); X=np.array([[r['T']==t for t in Ts]+[r['liga']]+[float(g(r)) for _,g in cols] for r in q],float); y=np.array([r[alvo] for r in q],float); w=np.zeros(X.shape[1]); w[:len(Ts)]=math.log(y.mean()); P=np.eye(len(w))*.01
    for _ in range(40): m=np.exp(X@w); H=(X.T*m)@X+P; w+=np.linalg.solve(H,X.T@(y-m)-P@w)
    s=X*(y-np.exp(X@w))[:,None]; G=np.zeros((len(ids),X.shape[1])); np.add.at(G,[ids[r['j']] for r in q],s); V=np.linalg.inv(H); se=np.sqrt(np.diag(V@(G.T@G)@V)); k=len(Ts)+1
    return [f"{n} {math.exp(b)-1:+.0%}±{e:.0%}" for (n,_),b,e in zip(cols,w[k:],se[k:])]
for tempo in (1,2):
    q=[r for r in R if r['t']==tempo]; print(f"\n{tempo}º TEMPO: escanteios que ainda saem até o fim do tempo")
    print('  média:',' | '.join(f"{T}' {np.mean([r['r'] for r in q if r['T']==T]):.2f}" for T in sorted({r['T'] for r in q})))
    print('  placar (contra empate):',' | '.join(fit(q,[(f'dif {k}',lambda r,k=k:r['d']==k) for k in (1,2)]+[('dif 3+',lambda r:r['d']>=3)])))
    z=[r for r in q if 1<=r['d']<=2]; n=lambda c:sum(1 for r in z if c(r))
    print(f"  com alguém perdendo por 1 ou 2 ({len(z)} momentos): total |",' | '.join(fit(z,[('mais forte perdendo',lambda r:r['forte']>.6),('mais fraco perdendo',lambda r:r['forte']<-.6),('clube tradicional',lambda r:r['cam']),('trocação',lambda r:r['tro']),('perde por 2',lambda r:r['d']==2)])))
    print("     escanteios de QUEM PERDE |",' | '.join(fit(z,[('mais forte',lambda r:r['forte']>.6),('mais fraco',lambda r:r['forte']<-.6),('clube tradicional',lambda r:r['cam']),('trocação',lambda r:r['tro']),('em casa',lambda r:r['casa'])],'rp')))
    print('     parte de quem perde:',' | '.join(f"{n} {sum(r['rp'] for r in v)/max(1,sum(r['r'] for r in v)):.0%} ({len(v)})" for n,v in (('todos',z),('mais forte',[r for r in z if r['forte']>.6]),('mais fraco',[r for r in z if r['forte']<-.6]))))
    print('  todos os placares: ',' | '.join(fit(q,[('trocação',lambda r:r['tro']),('chutes 10 min: 4+',lambda r:r['ch']>=4),('chutes 0-1',lambda r:r['ch']<=1),('cada escanteio já batido',lambda r:r['cj'])])))
