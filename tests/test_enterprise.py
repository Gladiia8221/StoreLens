import tempfile,unittest,os,json
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens import auth,db
from storelens.app import app,FIX

# Test-only credentials generated per setup; no product default account.
class EnterpriseTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.t.name,"STORELENS_ENTERPRISE":"1","STORELENS_ENTERPRISE_ALLOW_MODEL":"0","STORELENS_UNIFIED_DIFY_BASE":"https://example.test/v1","STORELENS_UNIFIED_DIFY_KEY":"synthetic-test-only"})
  self.env.start();self.addCleanup(self.env.stop);self.addCleanup(self.t.cleanup)
  import secrets
  self.pw=secrets.token_urlsafe(18)
  # Reuse temp isolated directory per test; production PBKDF remains 310k.
  self.speed=patch.object(auth,"ITERATIONS",10000);self.speed.start();self.addCleanup(self.speed.stop)
  for t,u,r in [("team-a","admin-a","admin"),("team-b","admin-b","admin"),("team-a","view-a","viewer"),("team-a","op-a","operator")]:auth.create_account(t,u,r,self.pw)
 def login(self,c,t="team-a",u="admin-a"):
  r=c.post("/api/auth/login",headers={"X-StoreLens-Login":"1"},json={"tenant":t,"username":u,"password":self.pw});self.assertEqual(r.status_code,200,r.text[:180])
  self.assertIn("HttpOnly",r.headers["set-cookie"]);self.assertIn("SameSite=strict",r.headers["set-cookie"])
  self.assertNotIn("token",r.json()["principal"])
  return {"X-StoreLens-CSRF":r.json()["principal"]["csrf"]}
 def test_no_auth_and_no_leak(self):
  with TestClient(app) as c:
   self.assertEqual(c.get("/api/bootstrap").status_code,401)
   self.assertEqual(c.get("/api/images/abcdefghijkl.jpg").status_code,401)
   self.assertEqual(c.get("/api/evaluation").status_code,401)
   self.assertNotIn("vision",c.get("/api/health").json())
   self.assertEqual(c.get("/api/auth/status").json()["authenticated"],False)
 def test_isolation_of_storage_and_ids(self):
  with TestClient(app) as a,TestClient(app) as b:
   ha=self.login(a);self.login(b,"team-b","admin-b")
   sa=a.post("/api/stores",headers=ha,json={"name":"A-only"});self.assertEqual(sa.status_code,200);sid=sa.json()["id"]
   self.assertTrue(any(x["id"]==sid for x in a.get("/api/bootstrap").json()["stores"]))
   self.assertFalse(any(x["id"]==sid for x in b.get("/api/bootstrap").json()["stores"]))
   hb={"X-StoreLens-CSRF":b.get("/api/auth/status").json()["principal"]["csrf"]}
   self.assertEqual(b.put("/api/plans/"+sid,headers=hb,json={"name":"cross","rows":[["MINTA-330"]]}).status_code,404)
   private=a.post("/api/inspections/demo/calibration",headers=ha).json()["id"]
   self.assertEqual(b.get("/api/inspections/"+private).status_code,404)
   self.assertTrue((Path(self.t.name)/"tenants"/"team-a"/"storelens.sqlite3").exists())
   self.assertTrue((Path(self.t.name)/"tenants"/"team-b"/"storelens.sqlite3").exists())
 def test_photo_and_report_isolation(self):
  with TestClient(app) as a,TestClient(app) as b:
   ha=self.login(a);self.login(b,"team-b","admin-b")
   with open(FIX/"calibrated_shelf.jpg","rb") as f:r=a.post("/api/inspections/upload",headers=ha,data={"store_id":"demo-hz-01","mode":"manual"},files={"file":("img.jpg",f,"image/jpeg")})
   self.assertEqual(r.status_code,200,r.text[:170]);audit=r.json()
   self.assertEqual(a.get(audit["photo"]).status_code,200);self.assertEqual(b.get(audit["photo"]).status_code,404)
   self.assertEqual(b.get("/api/inspections/"+audit["id"]+"/report").status_code,404)
 def test_csrf_viewer_and_operator_policy(self):
  with TestClient(app) as admin,TestClient(app) as view,TestClient(app) as op:
   h=self.login(admin);self.assertEqual(admin.post("/api/stores",json={"name":"no csrf"}).status_code,403)
   hv=self.login(view,u="view-a");ho=self.login(op,u="op-a")
   self.assertEqual(view.get("/api/bootstrap").status_code,200)
   self.assertEqual(view.post("/api/stores",headers=hv,json={"name":"forbidden"}).status_code,403)
   self.assertEqual(view.get("/api/auth/events").status_code,403)
   self.assertEqual(op.post("/api/stores",headers=ho,json={"name":"forbidden"}).status_code,403)
   self.assertEqual(op.post("/api/inspections/demo/calibration",headers=ho).status_code,200)
 def test_events_scoped_and_no_body(self):
  with TestClient(app) as a,TestClient(app) as b:
   ha=self.login(a);self.login(b,"team-b","admin-b")
   a.post("/api/stores",headers=ha,json={"name":"PRIVATE_BODY_MARKER"})
   r=a.get("/api/auth/events");self.assertEqual(r.status_code,200)
   self.assertTrue(any(x["path"]=="/api/stores" and x["status"]==200 for x in r.json()["events"]))
   self.assertNotIn("PRIVATE_BODY_MARKER",r.text);self.assertFalse(any(x["path"]=="/api/stores" for x in b.get("/api/auth/events").json()["events"]))
 def test_logout_and_expiry(self):
  with TestClient(app) as c:
   h=self.login(c);self.assertEqual(c.post("/api/auth/logout",headers=h).status_code,200);self.assertEqual(c.get("/api/bootstrap").status_code,401)
  p=auth.login("team-a","admin-a",self.pw,now=1000);self.assertIsNotNone(p);self.assertIsNone(auth.principal(p["token"],now=1000+auth.LIFETIME))
 def test_block_model_default(self):
  with TestClient(app) as c:
   h=self.login(c);v=c.get("/api/integration/status").json();self.assertFalse(v["vision_configured"])
   self.assertEqual(c.post("/api/decision/chat",headers=h,json={"question":"生成今日经营日报","mode":"dify","consent":True}).status_code,403)
   with patch("storelens.app.vision_budget.analyze") as call:
    r=c.post("/api/inspections/upload",headers=h,data={"mode":"dify_budget","store_id":"demo-hz-01","consent":"true"},files={"file":("x.jpg",b"x","image/jpeg")})
    self.assertEqual(r.status_code,403);call.assert_not_called()
 def test_rate_limit_and_password_not_stored(self):
  for i in range(5):self.assertIsNone(auth.login("team-a","admin-a","bad",now=100))
  self.assertIsNone(auth.login("team-a","admin-a",self.pw,now=101))
  self.assertIsNotNone(auth.login("team-a","admin-a",self.pw,now=161))
  with auth.connect() as d:a=d.execute("SELECT digest,salt FROM accounts").fetchone();self.assertNotIn(self.pw,str(dict(a)))
 def test_bad_id_and_duplicate(self):
  with self.assertRaises(ValueError):auth.create_account("../bad","admin-a","admin",self.pw)
  with self.assertRaises(ValueError):auth.create_account("team-a","admin-a","admin",self.pw)
if __name__=="__main__":unittest.main()
