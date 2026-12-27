"""Read-only verification of the 180 source references. Uses Python 3.10+."""
from pathlib import Path
import argparse,json,zipfile,tarfile,hashlib,io
def digest(b):return hashlib.sha256(b).hexdigest()
def check(ok,detail):
    if not ok:raise ValueError(detail)
def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('archive',type=Path)
    file=cli.parse_args().archive
    data=json.loads(Path(__file__).with_name('evidence.json').read_bytes())
    rows=data['rows']
    check(len(rows)==180,'row count')
    check(digest(file.read_bytes())==data['source_bundle_sha256'],'bundle digest')
    checked=set()
    with zipfile.ZipFile(file) as src:
        for spec in json.loads(src.read('source-review-r1/sources.lock.json')):
            wanted={}
            for code,row in rows.items():
                if row['repo']==spec['repo']:
                    check(row['commit']==spec['commit'],code)
                    wanted.setdefault(row['path'],[]).append((code,row))
            if not wanted:continue
            raw=src.read('source-review-r1/'+spec['archive'])
            check(digest(raw)==spec['sha256'],spec['repo'])
            with tarfile.open(fileobj=io.BytesIO(raw),mode='r|gz',bufsize=262144) as tar:
                for member in tar:
                    p=member.name.partition('/')[2]
                    if p not in wanted or not member.isfile():continue
                    body=tar.extractfile(member).read()
                    sig=digest(body);lines=body.decode('utf-8','replace').splitlines()
                    for code,row in wanted[p]:
                        n=row['line']
                        check(sig==row['sha256'] and 1<=n<=len(lines) and row['symbol'] in lines[n-1],code)
                        check(row['url']=='https://github.com/'+spec['repo']+'/blob/'+spec['commit']+'/'+p+'#L'+str(n),code)
                        checked.add(code)
    check(set(rows)==checked,'missing rows')
    print('OK',len(checked),'fixed-source references')
if __name__=='__main__':main()

