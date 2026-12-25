"""Os 20 mil créditos duram até o vencimento, sem dia zerado."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import json,tempfile,io,contextlib
from pathlib import Path
from datetime import datetime,timedelta,timezone,date
import bot,semana
cfg=json.load(open('config.json',encoding='utf-8'))
def mes(compra,fim_acesso,procura):
    semana.ARQ=Path(tempfile.mkdtemp())/'s.json'; cota,usada=20000,0; d=compra; out={}
    while d<fim_acesso:
        if d.day==1 and d!=compra: cota,usada=20000,0   # zerou às 21h da véspera
        gasto=0; quer=procura(d)
        semana.observar(usada,d)
        for h in range(8):  # a cota é relida várias vezes no dia
            ag=datetime(d.year,d.month,d.day,12,tzinfo=timezone.utc)+timedelta(hours=h)
            p=bot.plano_pago(cfg,cota,usada,gasto,d,ag); semana.anotar(d.isoformat(),p["vivo"])
            g=max(0,min(quer*(h+1)//8,p["vivo"]+p["pre"],cota+gasto)-gasto); gasto+=g; cota-=g; usada+=g
        semana.fechar(d.isoformat(),gasto,bot.renovacao(cfg,d,True)); out[d]=(gasto,p["vivo"]+p["pre"],cota); d+=timedelta(days=1)
    return out
cheia=lambda d:99999                                        # gastaria tudo que deixarem
real=lambda d:{5:3000,6:2600}.get(d.weekday(),700 if d.day%3 else 350)  # sábado, domingo, dia comum, dia fraco
for nome,c,f in (("compra 30/12",date(2026,12,30),date(2027,1,30)),("compra 01/01",date(2027,1,1),date(2027,2,1))):
    for pn,p in (("gasta o máximo",cheia),("grade real",real)):
        with contextlib.redirect_stdout(io.StringIO()): o=mes(c,f,p)
        jan={d:v for d,v in o.items() if d.month==1}; g=[v[0] for v in jan.values()]; u=max(jan)
        zero=[f"{d:%d/%m}" for d,v in jan.items() if v[1]<100]
        assert not zero and sum(g)<=20000 and (pn!='gasta o máximo' or jan[u][2]==0),(nome,pn,zero)
        print(f"{nome}, {pn}: janeiro gasta {sum(g)}, sobra {jan[u][2]} em {u:%d/%m}, menor teto do dia {min(v[1] for v in jan.values())}, dias sem crédito {zero}")
        print("   ",[f"{d:%d}:{v[0]}" for d,v in jan.items()])
print("TUDO OK")
