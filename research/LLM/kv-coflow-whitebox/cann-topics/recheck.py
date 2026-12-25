"""Read-only offline check. Python 3.10+. No external packages required."""
import argparse, base64, csv, hashlib, io, itertools, json, re, sys, tarfile, textwrap, zipfile
from pathlib import Path

def require(ok, why):
    if not ok:
        raise ValueError(why)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def check_batch(raw, csvdata):
    require(digest(raw)=='e10b394bff0e0702ed61f0def9b9c5cfe5c2eb8cff6ecf8ed5650341753e8b4b','unexpected function source')
    # The verified standalone static method, without its decorator or project imports.
    method=textwrap.dedent('\n'.join(raw.decode('utf-8').splitlines()[736:799]))
    builtins={'len':len,'list':list,'int':int,'tuple':tuple,'min':min,'max':max,'range':range,'ValueError':ValueError,'zip':zip,'str':str}
    env={'__builtins__':builtins}
    exec(compile(method,'kv_transfer.py (L737-L799)','exec'),env)
    split=env['_range_transfer_batches']
    rows=[]
    for n,s,r,cap in itertools.product([1,4,9,12],[16,48,128,256],[0,1,3,7,12],[0,16,64,128]):
        keys=['k'+str(j) for j in range(n)]
        size=s*1024
        begin=[(i+1)*1024*1024 for i in range(n)]
        res=split(keys,[[b] for b in begin],[[size] for i in keys],[[0] for i in keys],r,cap*1024)
        count=0
        require([key for ks,_,_,_ in res for key in ks]==keys,'key order')
        for ks,bs,ss,ofs in res:
            require(len(ks)<= (r or n),'key limit')
            for key,buffers,lengths,offsets in zip(ks,bs,ss,ofs,strict=True):
                total=0
                for buf,length,off in zip(buffers,lengths,offsets,strict=True):
                    require(off==total and buf==begin[keys.index(key)]+off,'gap or duplicate')
                    require(0<length<=(cap*1024 or size),'fragment length')
                    total+=length
                    count+=1
                require(total==size,'sum')
        rows.append([n,s,r,cap,len(res),count,max(sum(map(sum,batch[2])) for batch in res)//1024,n*s])
    multi=split(['x'],[[10,100]],[[9,6]],[[1,20]],1,4)
    require(multi==[(['x'],[[10,14,18,100,104]],[[4,4,1,4,2]],[[1,5,9,20,24]])],'multi-buffer')
    for case in [(['x'],[],[],[],0,0),(['x'],[[1]],[[-1]],[[0]],0,0),(['x'],[[1]],[[3]],[[]],1,2)]:
        try:split(*case)
        except ValueError:continue
        raise ValueError('expected ValueError')
    if csvdata is not None:
        require(rows==[list(map(int,t)) for t in list(csv.reader(io.StringIO(csvdata)))[1:]],'CSV mismatch')
    return rows

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=Path)
    parser.add_argument('--batch-test',action='store_true',help='run only the digest-checked, dependency-free batching function')
    args=parser.parse_args()
    folder=Path(__file__).resolve().parent
    raw=folder.joinpath('index.html').read_text('utf8')
    data=json.loads(raw.split('<script id="model" type="application/json">',1)[1].split('</script>',1)[0])
    entries=data['refs']
    require(len(entries)==317,'reference count')
    seen=set()
    kv=None
    with zipfile.ZipFile(args.bundle) as bundle:
        prefix='source-review-r1/'
        for repo in json.loads(bundle.read(prefix+'sources.lock.json')):
            buf=bundle.read(prefix+repo['archive'])
            require(digest(buf)==repo['sha256'],'archive digest')
            refs=[(i,t) for i,t in entries.items() if t['repo']==repo['id']]
            wanted={t['path'] for i,t in refs}
            with tarfile.open(fileobj=io.BytesIO(buf),mode='r|gz',bufsize=262144) as files:
                for item in files:
                    path=item.name.partition('/')[2]
                    if not item.isfile() or path not in wanted: continue
                    body=files.extractfile(item).read()
                    if path.endswith('ascend_store/kv_transfer.py'):kv=body
                    for i,t in refs:
                        if path!=t['path']:continue
                        a,b=t['lines']
                        text=b'\n'.join(body.split(b'\n')[a-1:b])
                        require(digest(text)==t['sha256'],i+' range')
                        require(a<=t['focus']<=b and t['marker'].encode() in text.split(b'\n')[t['focus']-a],i+' focus')
                        require('/'+repo['commit']+'/'+path+'#L'+str(a)+'-L'+str(b) in t['url'],i+' link')
                        for row,s in zip(t['src'],[s.rstrip('\r') for s in text.decode('utf8','replace').split('\n')],strict=True):
                            require(row==s or row=='…',i+' text')
                        seen.add(i)
    require(seen==set(entries),'missing source')
    print('PASS',len(seen),'anchors')
    if args.batch_test:
        results=check_batch(kv,(folder/'batch-cases.csv').read_text('utf8'))
        print('PASS',len(results),'cases and 4 checks')
if __name__=='__main__':
    main()
