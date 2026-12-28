import json,subprocess,collections as C,re,random,sys
from datetime import datetime,timedelta
sys.stdout.reconfigure(encoding='utf-8')
g=lambda f: json.loads(subprocess.run(['git','show','origin/main:dados/'+f],capture_output=True).stdout.decode('utf-8'))
S=C.defaultdict(list)
def nome(a,x):
    if a!='quase': return a
    f=re.sub(r'\(.*?\)','',x['filtro']); f=re.sub(r'EV [\d.]+% abaixo de \d+%','EV abaixo do mínimo',f)
    return 'quase: '+f.strip()
vis=set()
for a in ('aovivo','barradas','quase'):
    for x in g(f'planilha_{a}.json'):
        r=x.get('resultado')
        k=(x['evento_id'],x['mercado'],x['selecao'],nome(a,x))
        if r not in ('ganhou','perdeu') or k in vis: continue
        vis.add(k); S[x.get('esporte'),nome(a,x)].append((x['evento_id'],x['odd'],r=='ganhou',x.get('odd_justa')))
print(C.Counter(x.get('resultado') for x in g('planilha_quase.json')))
for (e,n),v in sorted(S.items(),key=lambda t:(t[0][0] or '',-len(t[1]))):
    if len(v)<8: continue
    u=[(o-1 if w else -1) for _,o,w,_ in v]; J=C.defaultdict(list)
    for (i,*_),z in zip(v,u): J[i].append(z)
    js=list(J.values()); rnd=random.Random(1); b=[]
    for _ in range(1000):
        s=[z for q in rnd.choices(js,k=len(js)) for z in q]; b.append(sum(s)/len(s))
    b.sort(); print(f"{e} | {n[:75]:75} {len(v):4} ap {len(js):3} jogos | acerto {sum(w for _,_,w,_ in v)/len(v):.0%} odd {sum(o for _,o,_,_ in v)/len(v):.2f} | lucro {sum(u):+.1f} un ({sum(u)/len(u):+.0%}; {b[25]:+.0%} a {b[975]:+.0%})")
# espera: aposta barrada por preço velho que depois...
B=g('planilha_barradas.json'); print(C.Counter(k for x in B for k in x if k in('confirmacao','motivo','idade_justa','barrada_por')))
print(C.Counter(str(x.get('confirmacao'))[:60] for x in B).most_common(8))
q=C.defaultdict(list)
for x in B:
    if x.get('resultado') in('ganhou','perdeu') and x.get('idade_justa') is not None:
        i=x['idade_justa']; q[x['esporte'],'<3min' if i<180 else '3-8' if i<480 else '8+'].append(x['odd']-1 if x['resultado']=='ganhou' else -1)
for k,v in sorted(q.items()): print(k,len(v),f'{sum(v):+.1f} un {sum(v)/len(v):+.0%}')
