import json, csv,math,zipfile,re,collections,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
def read(name):
 with (root/name).open(encoding='utf8')as f:return list(csv.DictReader(f))
cases={c['name']:c for c in json.loads((root/'scenarios.json').read_bytes())}
timings=read('timings.csv');rates=read('rates.csv')
assert len(cases)==13 and len(timings)==93 and len(rates)==132
for name,c in cases.items():
 for policy in ['fifo','fair','weighted']:
  ts={t['job']:t for t in timings if t['case']==name and t['policy']==policy}
  spans=[(r['job'],float(r['start_ms']),float(r['end_ms']),float(r['MB_per_ms'])) for r in rates if r['case']==name and r['policy']==policy]
  edges=sorted({x for n,s,e,v in spans for x in (s,e)})
  jobs={j['id']:j for j in c['jobs']};assert set(ts)==set(jobs)
  for k,j in jobs.items():
   active=[(s,e,v)for n,s,e,v in spans if n==k]
   assert abs(sum((e-s)*v for s,e,v in active)-j['mb'])<1e-6
   release=max([j.get('ready',0)]+[float(ts[p]['end_ms']) for p in j.get('after',[])])+j.get('delay',0)
   assert abs(release-float(ts[k]['release_ms']))<1e-6
   assert min(s for s,e,v in active)>=release-1e-6
   assert abs(max(e for s,e,v in active)-float(ts[k]['end_ms']))<1e-6
  for a,b in zip(edges,edges[1:]):
   use=collections.Counter();gate=set()
   for n,s,e,v in spans:
    if s<=(a+b)/2<e:
     for r in jobs[n]['path']:use[r]+=v
     if g:=jobs[n].get('gate'):
      assert g not in gate;gate.add(g)
   for r,x in use.items():assert x<=c['capacity'][r]+1e-6
print('PASS: saved intervals, capacities, gates, releases and bytes')

