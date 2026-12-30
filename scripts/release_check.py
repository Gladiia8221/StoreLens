"""Release gate for StoreLens: local, offline, no external network or credentials."""
from pathlib import Path
import argparse, json, re, zipfile, io, os, tempfile, hashlib
from unittest.mock import patch
from html.parser import HTMLParser
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from storelens.app import app

VERSION='3.0.0'
IGNORE={'.git','.venv','__pycache__','data','.pytest_cache','release-output','dist'}
PATTERNS={
    'private_key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'model_api_key': re.compile(r'(?<![A-Za-z0-9])(?:sk-|app-)[A-Za-z0-9_-]{24,}'),
    'github_token': re.compile(r'(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9]{25,}'),
    'bearer_credential': re.compile(r'Bearer\s+[A-Za-z0-9._-]{32,}'),
}
TEXT_EXT={'.md','.txt','.json','.yaml','.yml','.py','.js','.mjs','.html','.css','.csv','.toml','.bat','.sh','.env','.example'}
# Source scan is bounded to this project; no unrelated workspace contents.
def scan(root=ROOT):
    scanned=0; findings=[]
    def check(name,b):
        nonlocal scanned
        text=b.decode('utf-8',errors='replace');scanned+=1
        for k,rx in PATTERNS.items():
            # Exclude only this scanner's pattern declarations, not arbitrary files.
            if name=='scripts/release_check.py':continue
            if rx.search(text):findings.append({'path':name,'kind':k})
    for p in sorted(root.rglob('*')):
        if not p.is_file() or any(x in IGNORE for x in p.relative_to(root).parts):continue
        rel=p.relative_to(root).as_posix()
        if p.name=='.env' or (p.name.startswith('.env.') and p.name!='.env.example') or p.suffix in {'.db','.sqlite','.sqlite3','.pem','.key'}:
            findings.append({'path':rel,'kind':'private_runtime_file'});continue
        if p.suffix in TEXT_EXT or p.name in {'Dockerfile','.gitignore','.dockerignore'}:
            check(rel,p.read_bytes())
        elif p.suffix=='.zip':
            with zipfile.ZipFile(p) as z:
                for entry in z.infolist():
                    name=Path(entry.filename)
                    if name.name=='.env' or name.suffix in {'.db','.sqlite','.sqlite3','.pem','.key'}:
                        findings.append({'path':rel+'!'+entry.filename,'kind':'private_runtime_file'})
                    elif name.suffix in TEXT_EXT and entry.file_size<=16*1024*1024:
                        check(rel+'!'+entry.filename,z.read(entry))
    return {'text_entries_scanned':scanned,'findings':findings,
            'note':'Pattern-based preflight only, not proof that every secret or private data has been removed.'}

def check(demo):
    result={}
    scan_result=scan(); result['source_scan']=scan_result
    assert not scan_result['findings'],scan_result['findings']
    assert app.version==VERSION
    result['version']=VERSION
    assert all(line.split('=',1)[1]=='' for line in (ROOT/'.env.example').read_text().splitlines() if re.match(r'^\w+_KEY=',line))
    result['example_keys_empty']=True
    with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{'STORELENS_DATA_DIR':td,'STORELENS_UNIFIED_DIFY_BASE':'','STORELENS_UNIFIED_DIFY_KEY':'','STORELENS_VISION_KEY':'','STORELENS_DIFY_KEY':'','STORELENS_AGENT_DIFY_KEY':'','STORELENS_DECISION_DIFY_KEY':''}):
        with TestClient(app) as c:
            h=c.get('/api/health')
            assert h.status_code==200 and h.json()['version']==VERSION
            assert not h.json()['vision']['configured']
            assert c.get('/').status_code==200 and c.get('/docs').status_code==200
            assert c.get('/assets/app.js').status_code==200
            assert c.get('/api/decision/options?scope=demo').status_code==200
            r=c.post('/api/decision/chat',json={'question':'生成今日经营日报','scope':'demo','focus':'all','mode':'rule'})
            assert r.status_code==200 and r.json()['metrics']['open_orders']==5
            r=c.post('/api/decision/chat',json={'question':'生成今日经营日报','scope':'demo','focus':'all','mode':'dify','consent':True})
            assert r.status_code==503
    result['http_local_checks']=7
    b=demo.read_bytes();h=b.decode()
    assert "<title>StoreLens V3.0" in h and "StoreLens V3.0</b>" in h
    assert 'storelens-v30-demo' in h
    assert "connect-src 'none'" in h and "STORELENS_OFFLINE=" in h
    assert 'src="/assets/app.js"' not in h and 'href="/assets/style.css"' not in h
    result['offline']={'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),'network_policy':"connect-src 'none'",'embedded_assets':True}
    result['notes']=['ASGI TestClient, not a live browser or container deployment','No Dify requests; missing configuration explicitly rejected','No real customer or commercial metrics']
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--demo',required=True,type=Path);p.add_argument('--output',type=Path)
    args=p.parse_args();r=check(args.demo);out=json.dumps(r,ensure_ascii=False,indent=2)
    if args.output:args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(out,encoding='utf-8')
    print(out)
