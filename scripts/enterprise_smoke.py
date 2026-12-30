"""Actual loopback HTTP (not TestClient), temporary company tenants and generated passwords."""
import json,os,sys,secrets,tempfile,socket,subprocess,time
from pathlib import Path
from unittest.mock import patch
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from storelens import auth
def run():
 with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{"STORELENS_DATA_DIR":td,"STORELENS_ENTERPRISE":"1","STORELENS_ENTERPRISE_ALLOW_MODEL":"0"}):
  p=secrets.token_urlsafe(18)
  auth.create_account("pilot-a","owner-a","admin",p);auth.create_account("pilot-b","owner-b","admin",p);auth.create_account("pilot-a","view-a","viewer",p)
  with socket.socket() as s:s.bind(("127.0.0.1",0));port=s.getsockname()[1]
  env=dict(os.environ,STORELENS_UNIFIED_DIFY_BASE="",STORELENS_UNIFIED_DIFY_KEY="",STORELENS_VISION_KEY="",STORELENS_DIFY_KEY="",STORELENS_AGENT_DIFY_KEY="",STORELENS_DECISION_DIFY_KEY="")
  srv=subprocess.Popen([sys.executable,"-m","uvicorn","storelens.app:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   base=f"http://127.0.0.1:{port}";checks={}
   with httpx.Client(base_url=base,trust_env=False,timeout=10) as a,httpx.Client(base_url=base,trust_env=False,timeout=10) as b,httpx.Client(base_url=base,trust_env=False,timeout=10) as v:
    for _ in range(80):
     try:
      if a.get("/api/health").status_code==200:break
     except httpx.HTTPError:time.sleep(.1)
    else:raise RuntimeError("server not started")
    checks["version"]=a.get("/api/health").json()["version"]=="3.0.0"
    checks["anonymous_blocked"]=a.get("/api/bootstrap").status_code==401
    def login(c,t,u):
     r=c.post("/api/auth/login",headers={"X-StoreLens-Login":"1"},json={"tenant":t,"username":u,"password":p});r.raise_for_status();return {"X-StoreLens-CSRF":r.json()["principal"]["csrf"]}
    ha=login(a,"pilot-a","owner-a");hb=login(b,"pilot-b","owner-b");hv=login(v,"pilot-a","view-a")
    checks["admin_login"]=a.get("/api/bootstrap").status_code==200
    checks["csrf_blocked"]=a.post("/api/stores",json={"name":"no csrf"}).status_code==403
    r=a.post("/api/stores",headers=ha,json={"name":"Pilot A synthetic"});r.raise_for_status();sid=r.json()["id"]
    checks["tenant_store_isolation"]=all(x["id"]!=sid for x in b.get("/api/bootstrap").json()["stores"])
    checks["viewer_write_blocked"]=v.post("/api/stores",headers=hv,json={"name":"forbidden"}).status_code==403
    with (ROOT/"fixtures/calibrated_shelf.jpg").open("rb") as f:r=a.post("/api/inspections/upload",headers=ha,data={"mode":"manual","store_id":"demo-hz-01"},files={"file":("synthetic.jpg",f,"image/jpeg")})
    r.raise_for_status();audit=r.json()
    checks["tenant_image_isolation"]=a.get(audit["photo"]).status_code==200 and b.get(audit["photo"]).status_code==404
    checks["tenant_record_isolation"]=b.get("/api/inspections/"+audit["id"]).status_code==404
    checks["audit_log_scoped"]=any(x["path"]=="/api/stores" for x in a.get("/api/auth/events").json()["events"]) and not any(x["path"]=="/api/stores" for x in b.get("/api/auth/events").json()["events"])
    checks["external_disabled"]=a.post("/api/decision/chat",headers=ha,json={"question":"生成今日经营日报","mode":"dify","consent":True}).status_code==403
    checks["logout"]=a.post("/api/auth/logout",headers=ha).status_code==200 and a.get("/api/bootstrap").status_code==401
   return {"status":"passed" if all(checks.values()) else "failed","method":"actual Uvicorn TCP loopback; synthetic fixture and temporary isolated DBs","check_count":len(checks),"checks":checks,"model_calls":0}
  finally:
   srv.terminate()
   try:srv.wait(timeout=5)
   except subprocess.TimeoutExpired:srv.kill();srv.wait()
if __name__=="__main__":
 r=run();print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(r["status"]!="passed")
