"""Over de pontos de um time (NBA): a odd ainda paga a minima depois? com e sem relogio parado. Odd da casa 32 s velha, placar 20 s velho."""
import sys,bisect,json
from pathlib import Path
R = str(Path(__file__).resolve().parents[1])
sys.path[:0]=[R,R+"/backtest"]
import placar_atrasado as pa
from placar_atrasado import em
import odd_propria as op, projecao
N=(0,1,2,3)
def jogo(el,pf,vant,p,ini,odds):
    walls,fim=[x[0]-ini for x in p],p[-1][2:]
    a,z=(next((x[0]-ini for x in p if x[1]>=l*60),None) for l in (24,44))
    if a is None or z is None or not 0<z-a<3*3600: return None
    out={}
    for casa in ("unibet","pinnacle"):
        G={"p":{},"s":{}}
        for q,s in (odds.get(casa) or {}).items():
            m,l,lado=q.split("|")
            if m in G: G[m].setdefault(float(l),{})[lado]=s
        def princ(m,T):
            best,mud=None,-1e9
            for l,d in G[m].items():
                A,B=d.get("over") or d.get("home"),d.get("under") or d.get("away")
                if A and B:
                    (x,hx),(y,hy)=em(A,T),em(B,T); mud=max(mud,hx,hy)
                    if x and y and (best is None or abs(x-y)<best[0]): best=(abs(x-y),l)
            return best[1] if best and T-mud<=60 else None
        def visto(T):
            i=bisect.bisect_right(walls,T)-1
            return (p[i][1]/60,p[i][2],p[i][3]) if i>=0 else None
        def time(T):
            t,h=princ("p",T),princ("s",T)
            return None if t is None or h is None else ((t-h)/2,(t+h)/2)
        Ts=[a+16*k for k in range(int((z-a)/16)+1)]
        V=[visto(T-20) for T in Ts]; ap={}
        for k,T in enumerate(Ts):
            v,c=V[k],time(T-32)
            if not v or not c or not 23.98<=v[0]<=44: continue
            t=v[0]; f=[max(0,min(12,12*j+12-t))/12 for j in range(4)]
            nv=projecao.nova({},v[1],v[2],48-t,48,*(sum(u*w for u,w in zip(r,f)) for r in pf))
            best=None
            for s in (0,1):
                L=c[s]//1+.5; u=op.chance_basquete("time",c[s],L,t/12)
                q=op.mista(op.chance_basquete("time",nv[s],L,t/12),1/u,1/(1-u)); m=1.10/q
                if m<=1.87 and nv[s]>L and (best is None or m<best[0]): best=(m,s,L)
            if not best: continue
            m,s,L=max(1.5,best[0]),best[1],best[2]
            par=0
            while par<4 and k-par>0 and V[k-par-1]==v: par+=1
            pg=[]
            for d in (0,16,32,48,75):
                w,r=time(T+d),visto(T+d)
                pg.append(round(.935/op.chance_basquete("time",w[s],L,r[0]/12),3) if w and r else None)
            real=visto(T)
            rec=[round(t,1),L,round(m,3),pg,1 if fim[s]>L else 0,par,real==v]
            for n in N:
                if par>=n: ap.setdefault(str(n),rec)
            if len(ap)==4: break
        if any(G["p"]) and any(G["s"]): out[casa]=ap
    return out or None
pa.jogo=jogo
pa.main()
