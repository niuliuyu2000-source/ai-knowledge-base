"""离线验证。只执行摘要一致的固定 R1 包中所列函数，替换 I/O、地址与实际传输。需要 Python 3.10+。"""
from pathlib import Path
from types import SimpleNamespace as NS
import ast, zipfile, tarfile,io,json,hashlib,builtins,time
import sys
if len(sys.argv)!=2:raise SystemExit('python 复核合批.py source-review-r1.zip')
arc=Path(sys.argv[1])
sha=lambda x:hashlib.sha256(x).hexdigest()
assert sha(arc.read_bytes())=='0bba5575c609e9699a872aa04ea69b33b3441e1524cef7e41fccc6a9ff03806a'
with zipfile.ZipFile(arc) as z:
 src=next(i for i in json.loads(z.read('source-review-r1/sources.lock.json')) if i['id']=='a')
 raw=z.read('source-review-r1/'+src['archive'])
 assert sha(raw)==src['sha256']
 with tarfile.open(fileobj=io.BytesIO(raw),mode='r:gz') as tf:
  files={}
  for e in tf:
   if e.name.endswith(('/kv_p2p/mooncake_layerwise_connector.py','/kv_pool/ascend_store/kv_transfer.py')):
    files[e.name.split('/')[-1]]=tf.extractfile(e).read().decode()
def pick(file,name,lineno):
 obj=next(o for o in ast.walk(ast.parse(files[file]))if isinstance(o,ast.FunctionDef)and o.name==name and o.lineno==lineno)
 obj.decorator_list=[]
 return obj
source='mooncake_layerwise_connector.py'
mod=ast.Module(body=[pick(source,'_transfer_kv_cache',500),pick(source,'_handle_request',287),pick('kv_transfer.py','_range_transfer_batches',737)],type_ignores=[])
class Logger:
 def debug(self,*a):pass
 def error(self,*a):pass
ctx=dict(time=time,logger=Logger(),SendTask=NS,TransferMeta=NS,__builtins__={name:getattr(builtins,name) for name in 'dict int list tuple bool str max min zip len sum enumerate range Exception ValueError'.split()})
exec(compile(mod,'pinned R1','exec'),ctx)
class Driver:
 _handle_request=ctx['_handle_request']
 _transfer_kv_cache=ctx['_transfer_kv_cache']
 def __init__(self):
  self.total_layers=2;self.failed_reqs=set();self.pd_head_ratio=1
  self.layer_metadata={'L':NS(tensor_group_idx=[0])}
  self.engine=self;self.reuse_completion_callback=None
  self.send_queue=NS(task_done=lambda:None)
  self.calls=[];self.events=[]
 def callback_func(self,rid,meta,g,trans_flag):
  self.events.append(('notify' if trans_flag else 'fail')+' '+rid)
 def get_transfer_meta(self,task,rid,req,layer,idx):
  a=100 if rid=='A' else 200
  return [a,a+1],[a+1000,a+1001],[1024,1024]
 def batch_transfer_sync_write(self,session,src,dst,length):
  assert len(src)==len(dst)==len(length)
  self.calls.append(len(src))
  self.events.append('return '+''.join(dict.fromkeys('A' if i<200 else 'B' for i in src)))
  return -1 if self.forced_failure else 0
 def feed(self,names,different=False,layer=1,chunks='AB',fail=False):
  self.forced_failure=fail
  data={r:NS(remote_host='peer',remote_te_rpc_port=(2 if different and r=='B' else 1),chunk_finish=r in chunks)for r in names}
  self._handle_request(NS(layer_idx=layer,send_request=data,failed_requests={},layer_name='L',layer_names=[],k_cache=None,v_cache=None,k_quant_cache=None,v_quant_cache=None,wait_event=NS(synchronize=lambda:None)))
result=[]
def check(case,tasks,calls,events):
 obj=Driver()
 for task in tasks:obj.feed(**task)
 assert obj.calls==calls and obj.events==events,(case,obj.calls,obj.events)
 result.append(dict(case=case,calls=calls,order=events))
check('single-A',[dict(names='A')],[2],['return A','notify A'])
check('same-task-same-peer',[dict(names='AB')],[4],['return AB','notify A','notify B'])
check('same-task-different-peer',[dict(names='AB',different=True)],[2,2],['return A','return B','notify A','notify B'])
check('same-task-B-first',[dict(names='BA',different=True)],[2,2],['return B','return A','notify B','notify A'])
check('two-tasks',[dict(names='A'),dict(names='B')],[2,2],['return A','notify A','return B','notify B'])
check('early-layer',[dict(names='AB',layer=0)],[4],['return AB'])
check('partial-chunk',[dict(names='AB',chunks='B')],[4],['return AB','notify B'])
check('one-session-failed',[dict(names='AB',fail=True)],[4],['return AB','fail A','fail B'])
keys=['K'+str(i)for i in range(8)]
m=1024*1024
out=[]
for nb,bs,batch,parts in [(0,0,1,8),(2,0,4,8),(0,m//4,1,32),(2,m//4,4,32)]:
 a=ctx['_range_transfer_batches'](keys,[[m*(i+1)] for i in range(8)],[[m] for _ in keys],[[0]for _ in keys],nb,bs)
 assert len(a)==batch and [k for ks,*_ in a for k in ks]==keys and sum(len(z)for _,_,sz,_ in a for z in sz)==parts and sum(sum(z) for _,_,sz,_ in a for z in sz)==8*m
 out.append([nb,bs,batch,parts])
report={'reference':src['commit'],'cases':result,'range_cases':out}
print('Verified',json.dumps(report))
