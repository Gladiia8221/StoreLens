"""Launch actual Uvicorn in a temporary database and exercise loopback HTTP."""
import os,sys,subprocess,tempfile,json,socket,time,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def run():
    with tempfile.TemporaryDirectory() as td:
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        env=dict(os.environ,STORELENS_DATA_DIR=td,STORELENS_UNIFIED_DIFY_BASE='',STORELENS_UNIFIED_DIFY_KEY='',STORELENS_VISION_KEY='',STORELENS_DIFY_KEY='',STORELENS_AGENT_DIFY_KEY='',STORELENS_DECISION_DIFY_KEY='')
        with tempfile.TemporaryFile() as log:
            p=subprocess.Popen([sys.executable,'-m','uvicorn','storelens.app:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=log)
            base=f'http://127.0.0.1:{port}'
            def get(path,data=None):
                req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'} if data is not None else {})
                try:
                    with urllib.request.urlopen(req,timeout=5) as r:return r.status,r.read()
                except urllib.error.HTTPError as e:return e.code,e.read()
            try:
                for _ in range(50):
                    if p.poll() is not None:raise RuntimeError('Server exited during startup')
                    try:
                        status,b=get('/api/health')
                        if status==200:break
                    except (urllib.error.URLError,TimeoutError):time.sleep(.2)
                else:raise RuntimeError('Local HTTP server not ready')
                assert json.loads(b)['version']=='3.0.0'
                assert get('/')[0]==200 and get('/docs')[0]==200 and get('/assets/app.js')[0]==200
                status,b=get('/api/decision/chat',{'question':'生成今日经营日报','scope':'demo','focus':'all'})
                assert status==200 and json.loads(b)['metrics']['open_orders']==5
                status,b=get('/api/decision/chat',{'question':'替我直接确认订单并发货','scope':'demo','focus':'all'})
                assert status==200 and json.loads(b)['status']=='refuse'
                status,b=get('/api/decision/chat',{'question':'生成今日经营日报','scope':'demo','focus':'all','mode':'dify','consent':True})
                assert status==503
                return {'status':'passed','server':'Uvicorn actual TCP loopback','version':'3.0.0','http_checks':7,'temporary_database':True,'external_model_calls':0}
            finally:
                p.terminate()
                try:p.wait(timeout=8)
                except subprocess.TimeoutExpired:p.kill();p.wait()
if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,indent=2))
