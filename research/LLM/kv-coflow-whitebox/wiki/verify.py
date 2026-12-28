"""Read-only validation of paths, symbols, line numbers and selected excerpts. Python 3.10+."""
from pathlib import Path
import argparse,json,zipfile,tarfile,hashlib,io
def digest(b):return hashlib.sha256(b).hexdigest()
def check(ok,detail):
    if not ok:raise ValueError(detail)
def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('archive',type=Path)
    file=cli.parse_args().archive
    root=Path(__file__).resolve().parent
    data=json.loads((root/'evidence.json').read_bytes())
    rows=data['rows']
    check(len(rows)==108,'row count')
    check(digest(file.read_bytes())==data['source_bundle_sha256'],'bundle digest')
    snippets={x['row']:x for x in data['excerpts']}
    check(len(snippets)==22 and set(snippets)<=set(rows),'excerpt count')
    checked=set()
    methods=next(p for p in (root/'KV-Wiki.md',root/'README.md') if p.is_file()).read_text('utf8')
    if (root/'KV-Wiki.md').is_file():
        import base64,re
        imgs=re.findall(r'^\[png([1-4])\]: data:image/png;base64,(.+)$',methods,re.M)
        check(len(imgs)==4,'image count')
        for (i,b),f in zip(imgs,['KV-01-paths.png', 'KV-02-batch.png', 'KV-03-wait.png', 'KV-sequence.png']):
            check(base64.b64decode(b,validate=True)==(root/f).read_bytes() and ('][png'+i+']') in methods,'embedded image '+i)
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
                        if code in snippets:
                            section=methods.split('### '+code+'　',1)[1].split('\n##',1)[0]
                            for number,h in snippets[code]['lines'].items():
                                line=lines[int(number)-1]
                                check(digest(line.encode())==h and f'{int(number):>4}  '+line.rstrip() in section,(code,number))
                        checked.add(code)
    check(set(rows)==checked,'missing rows')
    print('OK',len(checked),'fixed-source references and',len(snippets),'excerpts')
if __name__=='__main__':main()

