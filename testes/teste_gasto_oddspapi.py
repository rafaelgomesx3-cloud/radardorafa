"""A cota do OddsPapi acaba no fim do mês, mesmo com rodadas puladas."""
import apoio  # noqa: F401 (isolamento: vem antes de tudo)
import random
import varredura as v; from datetime import datetime,timedelta,timezone
def mes(t,resta,pre,falha):
    ini,di=t.month,{}
    while t.month==ini:
        d=di.setdefault(t.day,[0,0])
        dias=v.faltam(t)[1]+1
        if t.hour%2==1 and t.minute==0:
            g=min(random.choice(pre),max(0,min(resta,(resta+d[0])//dias-d[0]))); resta-=g; d[0]+=g
        if t.hour in v.HORAS_UTC and random.random()>=falha:
            g=min(v.parte(resta,t),3); resta-=g; d[1]+=g
        t+=timedelta(minutes=30)
    return resta,di
for nome,t,q in (("dezembro",datetime(2026,12,25,11,0,tzinfo=timezone.utc),211),("janeiro",datetime(2027,1,1,0,0,tzinfo=timezone.utc),250)):
    for falha in (0,.3,.5):
        random.seed(1); L=[mes(t,q,[0,1,1,2],falha) for _ in range(40)]; r,d=L[0]
        assert sum(x[0] for x in L)/40<=(1 if falha<.5 else 8) and min(x[0] for x in L)>=0,(nome,falha)
        print(nome,"cron pulado",falha,"sobra média",round(sum(x[0] for x in L)/40,1),"| busca/dia",[x[0] for x in d.values()][:8],"varredura/dia",[x[1] for x in d.values()][-8:])
print("TUDO OK")
