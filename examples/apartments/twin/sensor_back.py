"""sensor_back.py <trace.txt> - after the 10 min sensor losses of events.py: this program (N) beside the older one (O) from the moment the sensor is back, and both beside the
undisturbed plain law. judge.py gives lowest and highest over the whole event, the outage included, which hides the way back. Written after the run."""
import re,sys
def load(S):
    cur={};rows=[]
    for l in open(S,errors='replace'):
        m=re.match(r".*?AT/(\S+) (\S+)\s*$",l)
        if m:
            if m[1] in cur: rows.append(cur);cur={}
            cur[m[1]]=float(m[2])
    return rows
T='Drv/Out/Time';W=7200;rows=load(sys.argv[1])
for name,t0,v,pl,lim in (('hot water',W+9000,'Sub/DHW/TV2_Cmd','SubSim/Model/TDHW',(1,3)),('supply',W+6600,'Sub/TV1/TV1_Cmd','SubSim/Model/TS_True',(1,2)),('fan',W+6600,'Fan/Ctrl/Speed_Cmd','FanSim/Model/P',(1,2))):
    w=[(r[T]-t0,r['N/'+v]-r['O/'+v],r['N/'+pl]-r['O/'+pl],r['N/'+pl],r['O/'+pl],r['P/'+pl]) for r in rows if t0<=r[T]<=t0+900]
    a=max(w,key=lambda x:abs(x[1]));b=max(w,key=lambda x:abs(x[2]))
    print(name,'valve N-O',round(a[1],1),'at',round(a[0]),'s; plant N-O',round(b[2],1),'at',round(b[0]),'s; >1 until',round(max([x[0] for x in w if abs(x[2])>1],default=0)))
    for k,i in (('N',3),('O',4)):
        bad=[x[0] for x in w if abs(x[i]-x[5])>(2 if name!='fan' else 5)]; over=max(x[i]-x[5] for x in w)
        print('  ',k,'within 2 K (5 Pa) of undisturbed after',round(max(bad,default=0)),'s, highest over it',round(over,1))
