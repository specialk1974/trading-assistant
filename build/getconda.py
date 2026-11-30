import json, re, sys, os, io, zipfile, tarfile, urllib.request, zstandard
d=json.load(open('/tmp/build/main.json'))
pk={**d.get('packages',{}),**d.get('packages.conda',{})}
def ver(v): return tuple(int(x) if x.isdigit() else -1 for x in re.split(r'[._]', v))
def best(name, prefix=None):
    c=[(k,v) for k,v in pk.items() if v['name']==name and (prefix is None or v['version'].startswith(prefix))]
    c.sort(key=lambda kv:(ver(kv[1]['version']), kv[1].get('build_number',0), kv[0].endswith('.conda')))
    return c[-1]
want={'python':'3.12.','tk':'8.6.'}
todo=['python']; done={}
while todo:
    n=todo.pop()
    if n in done or n in ('ucrt','vc','__win'): continue
    try: k,v=best(n, want.get(n))
    except IndexError: print('skip',n); done[n]=None; continue
    done[n]=k
    for dep in v['depends']:
        dn=dep.split()[0]
        if dn not in done: todo.append(dn)
print(done)
prefix='/tmp/build/winenv'; os.makedirs(prefix, exist_ok=True)
for n,k in done.items():
    if not k: continue
    data=urllib.request.urlopen('https://repo.anaconda.com/pkgs/main/win-64/'+k, timeout=120).read()
    if k.endswith('.conda'):
        z=zipfile.ZipFile(io.BytesIO(data))
        for m in z.namelist():
            if m.startswith('pkg-') and m.endswith('.tar.zst'):
                raw=zstandard.ZstdDecompressor().stream_reader(io.BytesIO(z.read(m)))
                tarfile.open(fileobj=raw, mode='r|').extractall(prefix, filter='data')
    else:
        tarfile.open(fileobj=io.BytesIO(data), mode='r:bz2').extractall(prefix, filter='data')
print('ok')
