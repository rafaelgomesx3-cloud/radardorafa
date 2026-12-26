"""Chutes nos últimos 10 min x sair mais um gol, com diferença de até 1: confere em jogos novos o peso medido só nos 0 x 0 do intervalo.
Uso: python backtest/pressao_70.py <pasta de narrações> <pasta futebol/jogos>"""
import glob, json, math, re, sys
from pathlib import Path
A={x['id']:x for f in glob.glob(sys.argv[2]+'/*.json') for x in json.loads(Path(f).read_text(encoding='utf-8'))}
R=[]
for f in glob.glob(sys.argv[1]+'/*.json'):
    n=json.loads(Path(f).read_text(encoding='utf-8'))[1]; x=A[Path(f).stem]; gc,gf=x['c']['min_gols'],x['f']['min_gols']
    s=[int(m.group(1)) for t,p,tp,tx in n if (m:=re.match(r'(\d+)',t)) and (tx.lower().startswith(('attempt','goal!')) or tp.startswith(('Shot','Goal')))]
    if len(s)<6: continue
    for T in (60,65,70,75):
        if abs(sum(m<=T for m in gc)-sum(m<=T for m in gf))<=1: R.append((T,any(m<=45 for m in gc+gf),sum(T-10<m<=T for m in s),any(m>T for m in gc+gf)))
def W(q): p=sum(r[3] for r in q)/max(1,len(q)); return f"{p:.0%}±{math.sqrt(p*(1-p)/max(1,len(q))):.0%} ({len(q)})"
for novo,n in ((False,'0 x 0 no intervalo (amostra antiga)'),(True,'com gol no 1º tempo (amostra nova)'),(None,'juntas')):
    print(n)
    for T in (60,65,70,75):
        q=[r for r in R if r[0]==T and (novo is None or r[1]==novo)]; print(f"  {T}' | 0-1 chute {W([r for r in q if r[2]<=1])} | 2-3 {W([r for r in q if 2<=r[2]<=3])} | 4+ {W([r for r in q if r[2]>=4])}")
