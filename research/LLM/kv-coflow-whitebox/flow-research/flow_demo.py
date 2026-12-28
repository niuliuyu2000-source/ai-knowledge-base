"""Illustrative flow-level simulation. Units: MB (decimal), ms, MB/ms.
Python 3.10+, no packages, no network. Local synthetic load only.
"""
from pathlib import Path
import csv,math,json,sys
EPS=1e-9

def allocate(active,cap,policy):
    """Progressive weighted max-min allocation. Every byte uses every listed resource."""
    speed={t['id']:0.0 for t in active}
    if policy=='fifo':
        busy=set()
        # A granted whole-path reservation runs to completion. Among waiting
        # tasks take the oldest compatible one; disjoint paths may backfill.
        for t in sorted(active,key=lambda x:'start' not in x):
            if not busy.intersection(t['path']):
                speed[t['id']]=min(cap[r] for r in t['path'])
                busy.update(t['path'])
        return speed
    assert policy in ('fair','weighted')
    weight={t['id']:3 if policy=='weighted' and t['kind']=='F1' else 1 for t in active}
    free=active[:]
    while free:
        choices={}
        for r,v in cap.items():
            w=sum(weight[t['id']] for t in free if r in t['path'])
            if w:
                used=sum(speed[t['id']] for t in active if r in t['path'])
                choices[r]=max(0,v-used)/w
        step=min(choices.values())
        full={r for r,q in choices.items() if abs(q-step)<EPS}
        for t in free:speed[t['id']]+=weight[t['id']]*step
        free=[t for t in free if not full.intersection(t['path'])]
    for r,v in cap.items():assert sum(speed[t['id']] for t in active if r in t['path'])<=v+EPS
    return speed

def run(case,policy):
    cap=case['capacity'];ts=[dict(t,left=t['mb'],seq=i) for i,t in enumerate(case['jobs'])]
    ids={t['id']:t for t in ts}
    assert len(ids)==len(ts) and all(v>0 for v in cap.values())
    for t in ts:
        assert t['mb']>0 and t['path'] and set(t['path'])<=cap.keys() and t.get('ready',0)>=0
        assert set(t.get('after',[]))<=ids.keys() and t.get('delay',0)>=0
    now=0.0;intervals=[]
    while any('end' not in t for t in ts):
        todo=[t for t in ts if 'end' not in t]
        for t in todo:
            pre=[ids[i] for i in t.get('after',[])]
            if all('end'in b for b in pre):
                t['release']=max([t.get('ready',0)]+[b['end'] for b in pre])+t.get('delay',0)
        ready=sorted([t for t in todo if t.get('release',math.inf)<=now+EPS],key=lambda t:(t['release'],t['seq']))
        future=[t['release']-now for t in todo if 'release'in t and t['release']>now+EPS]
        # A named gate represents one synchronous caller or one shared serialized resource.
        active=[];held=set()
        for t in ready:
            g=t.get('gate')
            if g and g in held:continue
            if g:held.add(g)
            active.append(t)
        rates=allocate(active,cap,policy)
        dt=min(future+[t['left']/rates[t['id']] for t in active if rates[t['id']]>0],default=math.inf)
        if not math.isfinite(dt) or dt<=0:raise ValueError('Blocked dependency or invalid rate')
        for t in active:
            v=rates[t['id']]
            if v<=0:continue
            t.setdefault('start',now)
            intervals.append([case['name'],policy,t['id'],now,now+dt,v])
            t['left']-=v*dt
            if t['left']<EPS:t['end']=now+dt
        now+=dt
    rows=[]
    for t in ts:
        assert abs(sum((end-start)*rate for _,_,i,start,end,rate in intervals if i==t['id'])-t['mb'])<EPS
        rows.append([case['name'],policy,t['id'],t['kind'],t['mb'],t['release'],t['start'],t['end'],t['start']-t['release'],t['end']-t['release']])
    return rows,intervals

def examples():
    def job(name,kind,mb,path,**kw):return dict(id=name,kind=kind,mb=mb,path=path.split(),**kw)
    def make(name,jobs,**cap):return dict(name=name,jobs=jobs,capacity=cap)
    f1=job('direct','F1',80,'p_out d_in')
    f2=job('put','F2',40,'p_out d_in dram')
    f3=job('get','F3',20,'d_out p_in dram')
    f4=job('return','F4',20,'d_local dram')
    ports=dict(p_out=10,d_in=10,d_out=10,p_in=10,d_local=20,dram=40)
    return [
        make('isolated',[f1],**ports),
        make('serial',[dict(f1,gate='one'),dict(f2,gate='one')],**ports),
        make('same_direction',[f1,f2],**ports),
        make('reverse',[f1,f3],**ports),
        make('local_write',[f2,f4],**ports),
        make('shared_dram',[f2,f4],**dict(ports,dram=10)),
        make('four_independent',[f1,f2,f3,f4],**ports),
        make('dependency',[f3,dict(f1,after=['get'],delay=3),dict(f2,after=['get'],delay=3),dict(f4,after=['direct'],delay=2)],**ports),
        make('two_P_one_D',[f1,job('P2','F1',80,'p2_out d_in')],**ports,p2_out=10),
        make('one_P_two_D',[f1,job('D2','F1',80,'p_out d2_in')],**ports,d2_in=10),
        make('external_store',[f1,job('put','F2',40,'p_out s_in'),job('return','F4',20,'d_out s_in')],**ports,s_in=10),
        make('by_layer',[dict(f1,id='direct1',mb=40),dict(f1,id='direct2',mb=40,ready=3,after=['direct1']),f2],**ports),
        make('staggered',[f1,dict(f2,ready=4)],**ports)]
def test():
    check={'name':'nonpreempt','capacity':{'x':1,'y':1},'jobs':[
        {'id':'1','kind':'F1','mb':1,'path':['x']},
        {'id':'2','kind':'F2','mb':1,'path':['x','y']},
        {'id':'3','kind':'F3','mb':3,'path':['y']}]}
    assert [r[7] for r in run(check,'fifo')[0]]==[1,4,3]
    expected={'isolated':[8],'serial':[8,12],'same_direction':[12,8],'reverse':[8,2],'local_write':[4,1],'shared_dram':[6,4],'four_independent':[12,8,2,1],'dependency':[2,17,13,20],'two_P_one_D':[16,16],'one_P_two_D':[16,16],'staggered':[12,12]}
    for case in examples():
        if case['name']in expected:
            assert [r[7] for r in run(case,'fair')[0]]==expected[case['name']],case['name']
    assert [round(t[7],6) for t in run(examples()[2],'weighted')[0]]==[10.666667,12]
    assert [t[7] for t in run(examples()[2],'fifo')[0]]==[8,12]
if __name__=='__main__':
    test()
    here=Path(__file__).parent
    cases=json.loads(Path(sys.argv[1]).read_bytes()) if len(sys.argv)>1 else examples()
    if len(sys.argv)==1:(here/'scenarios.json').write_text(json.dumps(cases,indent=2)+'\n',encoding='utf8')
    timings=[];rates=[]
    for case in cases:
        for policy in ['fifo','fair','weighted']:
            rows,spans=run(case,policy);timings.extend(rows);rates.extend(spans)
    for name,labels,rows in [('timings','case policy job kind MB release_ms start_ms end_ms queue_ms elapsed_ms',timings),
                             ('rates','case policy job start_ms end_ms MB_per_ms',rates)]:
        with (here/(name+'.csv')).open('w',encoding='utf8',newline='') as f:
            w=csv.writer(f);w.writerow(labels.split())
            for row in rows:w.writerow([round(x,8) if type(x)is float else x for x in row])
    print('OK',len(cases),'cases x 3 policies;',len(timings),'jobs;',len(rates),'interval records')

