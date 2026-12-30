import os,tempfile,unittest,copy,datetime as dt
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens import sfa,sfa_demo,db,engine
from storelens.app import app

class SFARulesTests(unittest.TestCase):
    def setUp(self):
        self.at=sfa.parse("2026-12-30T08:00:00+08:00")
        self.day="2026-12-30"
        self.stores=[{"id":"one","name":"测试A"},{"id":"two","name":"测试B"}]
        self.p={"actor_id":"mgr-west","rep_id":"rep-chen","store_id":"one","date":self.day,"planned_time":"08:30","objective":"核对标准陈列"}
        self.v=sfa.create(self.p,self.stores,[],self.at,"v1")
    def check(self,v=None,at=None,**kw):
        v=v or self.v
        return sfa.transition(v,{"action":"checkin","actor_id":"rep-chen","revision":v["revision"],"attested":True,**kw},[v],[],at or self.at+dt.timedelta(minutes=25))
    def test_plan_date_and_schedule(self):
        for p in [{"date":"2026-12-29"},{"date":"2026-13-40"},{"date":"2027-12-30"},{"planned_time":"24:00"},{"actor_id":"mgr-east"},{"rep_id":"mgr-west"},{"store_id":"missing"}]:
            with self.subTest(p=p),self.assertRaises(ValueError):sfa.create({**self.p,**p},self.stores,[],self.at)
        with self.assertRaises(sfa.Conflict):sfa.create(self.p,self.stores,[self.v],self.at)
        with self.assertRaises(sfa.Conflict):sfa.create({**self.p,"store_id":"two"},self.stores,[self.v],self.at)
    def test_checkin_gate(self):
        for kw in [{"actor_id":"rep-lin"},{"actor_id":"mgr-west"},{"attested":False},{"revision":0},{"revision":True}]:
            with self.subTest(kw=kw),self.assertRaises(ValueError):self.check(**kw)
        with self.assertRaises(ValueError):self.check(at=self.at+dt.timedelta(days=1))
        c=self.check();self.assertEqual(c["status"],"in_progress");self.assertFalse(c["history"][-1]["details"]["location_verified"]);self.assertEqual(self.v["status"],"planned")
        with self.assertRaises(sfa.Conflict):self.check(c)
    def test_one_active_visit(self):
        c=self.check();v2=sfa.create({**self.p,"store_id":"two","planned_time":"09:00"},self.stores,[self.v],self.at,"v2")
        with self.assertRaises(sfa.Conflict):sfa.transition(v2,{"action":"checkin","actor_id":"rep-chen","revision":1,"attested":True},[c,v2],[],self.at+dt.timedelta(hours=1))
    def test_cancelled_can_replan(self):
        vc=sfa.transition(self.v,{"action":"cancel","actor_id":"mgr-west","revision":1,"reason":"门店今天临时停业"},[self.v],[],self.at+dt.timedelta(minutes=1));self.assertEqual(vc["status"],"cancelled")
        nv=sfa.create(self.p,self.stores,[vc],self.at+dt.timedelta(minutes=2));self.assertEqual(nv["status"],"planned")
        self.assertEqual(sfa.summary([vc,nv],[],self.at)["planned"],1)
    def test_cross_visit_audit_reuse(self):
        v,a,_,_=sfa_demo.context();one=next(x for x in v if x["audit_id"])
        evidence=next(x for x in a if x["id"]==one["audit_id"])
        other=copy.deepcopy(one);other["id"]="new-visit";other["audit_id"]=None;other["history"]=[]
        self.assertFalse(sfa.eligible(evidence,other,v))
    def test_demo_expected_metrics(self):
        r=sfa_demo.dataset()
        self.assertEqual(len(r["visits"]),7);m=r["summary"]
        self.assertEqual((m["planned"],m["checked_in"],m["submitted_ever"],m["approved"],m["cancelled"],m["overdue"],m["on_time"],m["open_tasks"]),(6,4,3,1,1,1,2,12))
        self.assertEqual((m["visit_rate"],m["acceptance_rate"],m["on_time_rate"],m["avg_minutes"]),(66.7,16.7,50.0,21.3))
        self.assertEqual(sum(x["checked_in"] for x in r["by_rep"]),4)
        self.assertEqual(set(x["status"] for x in r["visits"]),set(sfa.STATUS))
    def test_empty_denominator(self):
        m=sfa.summary([],[],self.at)
        self.assertIsNone(m["visit_rate"]);self.assertIsNone(m["acceptance_rate"]);self.assertIsNone(m["on_time_rate"]);self.assertIsNone(m["avg_minutes"])
    def test_recommendations_only_confirmed(self):
        v,a,t,stores=sfa_demo.context()
        x=sfa.recommend([],a,t,stores,sfa_demo.DATE,sfa_demo.AS_OF)
        self.assertGreater(x[0]["score"],2)
        self.assertTrue(x[0]["latest_confirmed_audit_id"])
        self.assertEqual({r["store_id"] for r in sfa.recommend(v,a,t,stores,sfa_demo.DATE,sfa_demo.AS_OF)},{"sfa-demo-7","sfa-demo-8","sfa-demo-9"})
class SFAApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.tmp.name});self.env.start();self.c=TestClient(app);self.c.__enter__()
        self.date=sfa.now().date().isoformat()
        self.p={"actor_id":"mgr-west","rep_id":"rep-chen","store_id":"demo-sh-01","date":self.date,"planned_time":"10:00","objective":"陈列与终端执行"}
    def tearDown(self):
        self.c.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def create(self,**kw):
        r=self.c.post("/api/sfa/visits",json={**self.p,**kw});self.assertEqual(r.status_code,200,r.text);return r.json()
    def act(self,v,action,actor_id,expected=200,**kw):
        r=self.c.post("/api/sfa/visits/"+v["id"]+"/actions",json={"action":action,"actor_id":actor_id,"revision":v["revision"],**kw})
        self.assertEqual(r.status_code,expected,r.text);return r.json()
    def confirm(self,a):
        base="/api/inspections/"+a["id"]
        self.assertEqual(self.c.post(base+"/approve-matches").status_code,200)
        for slot in a["slots"]:
            if slot["status"]=="match":continue
            r=self.c.patch(base+"/slots/"+slot["id"],json={"observation":slot["observation"],"sku":slot["observed"],"note":"模拟逐格人工复核"})
            self.assertEqual(r.status_code,200,r.text)
        r=self.c.post(base+"/finalize");self.assertEqual(r.status_code,200,r.text);return r.json()
    def sample(self,kind="photo"):
        r=self.c.post("/api/inspections/demo/"+kind);self.assertEqual(r.status_code,200,r.text);return r.json()
    def submit_args(self,a):
        return {"audit_id":a["id"],"communicated":True,"promotion":"pending","note":"模拟与门店人员沟通记录","followup":"跟踪货位整改并补充活动物料信息"}
    def test_demo_read_only_and_isolation(self):
        demo=self.c.get("/api/sfa").json();self.assertEqual(len(demo["visits"]),7)
        self.assertEqual(self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()["visits"],[])
        self.assertEqual(self.c.post("/api/sfa/visits/sfa-demo-visit-1/actions",json={"action":"approve","actor_id":"mgr-west","revision":1}).status_code,404)
        self.assertEqual(self.c.get("/api/sfa",params={"scope":"demo","date":"2026-12-29"}).status_code,400)
    def test_missing_plan_and_role(self):
        r=self.c.post("/api/stores",json={"name":"无方案门店","type":"便利店","location":"测试"});self.assertEqual(r.status_code,200)
        self.assertEqual(self.c.post("/api/sfa/visits",json={**self.p,"store_id":r.json()["id"]}).status_code,400)
        self.assertEqual(self.c.post("/api/sfa/visits",json={**self.p,"actor_id":"rep-chen"}).status_code,400)
        self.assertEqual(self.c.post("/api/sfa/visits",json={**self.p,"actor_id":"mgr-east"}).status_code,400)
    def test_concurrent_duplicate_create(self):
        with ThreadPoolExecutor(max_workers=2) as ex:
            results=list(ex.map(lambda _:self.c.post("/api/sfa/visits",json=self.p).status_code,range(2)))
        self.assertEqual(sorted(results),[200,409])
        self.assertEqual(len(self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()["visits"]),1)
    def test_end_to_end_return_and_accept(self):
        v=self.create();v=self.act(v,"checkin","rep-chen",attested=True)
        a=self.confirm(self.sample());args=self.submit_args(a)
        v=self.act(v,"submit","rep-chen",**args);checkout=v["checkout_at"];self.assertEqual(v["status"],"submitted")
        self.act(v,"approve","mgr-east",400)
        v=self.act(v,"return","mgr-west",reason="需补充促销活动物料信息")
        self.assertEqual(v["status"],"returned")
        v=self.act(v,"submit","rep-chen",**{**args,"note":"已补充物料及沟通记录"});self.assertEqual(v["checkout_at"],checkout)
        v=self.act(v,"approve","mgr-west",reason="证据齐全，任务继续跟踪")
        self.assertEqual(v["status"],"approved");self.assertEqual([e["action"] for e in v["history"]],["create","checkin","submit","return","submit","approve"])
        self.act(v,"approve","mgr-west",409)
        r=self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()
        self.assertEqual((r["summary"]["planned"],r["summary"]["approved"],r["summary"]["open_tasks"]),(1,1,5));self.assertEqual(r["visits"][0]["evidence"]["id"],a["id"])
        self.assertTrue(all(t["status"]=="待处理" for t in r["visits"][0]["evidence"]["tasks"]))
        tid=r["visits"][0]["evidence"]["tasks"][0]["id"]
        self.assertEqual(self.c.patch("/api/tasks/"+tid,json={"status":"已完成"}).status_code,200)
        self.assertEqual(self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()["summary"]["open_tasks"],4)
    def test_replace_evidence_preserves_prior_tasks(self):
        v=self.act(self.create(),"checkin","rep-chen",attested=True)
        a=self.confirm(self.sample())
        v=self.act(v,"submit","rep-chen",**self.submit_args(a))
        v=self.act(v,"return","mgr-west",reason="请在同门店补充巡检")
        b=self.confirm(self.sample())
        v=self.act(v,"submit","rep-chen",**self.submit_args(b))
        v=self.act(v,"approve","mgr-west")
        r=self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()
        self.assertEqual(r["summary"]["open_tasks"],10)
        self.assertEqual(len(r["visits"][0]["historical_tasks"]),5)
        self.assertEqual(set(sfa.linked_audit_ids(v)),{a["id"],b["id"]})
    def test_evidence_time_scope_and_followup(self):
        old=self.confirm(self.sample());v=self.create()
        self.act(v,"submit","rep-chen",409,**self.submit_args(old))
        v=self.act(v,"checkin","rep-chen",attested=True)
        self.act(v,"submit","rep-chen",400,**self.submit_args(old))
        pending=self.sample();self.act(v,"submit","rep-chen",400,**self.submit_args(pending))
        wrong=self.confirm(self.sample("calibration"));self.act(v,"submit","rep-chen",400,**self.submit_args(wrong))
        a=self.confirm(pending);self.act(v,"submit","rep-chen",400,**{**self.submit_args(a),"followup":""})
        self.act(v,"submit","rep-chen",400,**{**self.submit_args(a),"communicated":False})
        self.assertEqual(self.c.get("/api/sfa",params={"scope":"local","date":self.date}).json()["visits"][0]["status"],"in_progress")
    def test_strict_revision_and_identity(self):
        v=self.create();self.act(v,"checkin","rep-lin",400,attested=True)
        self.act(v,"checkin","rep-chen",400,attested=False)
        self.act(v,"checkin","rep-chen",422,revision=True,attested=True)
        v2=self.act(v,"checkin","rep-chen",attested=True);self.act(v,"checkin","rep-chen",409,attested=True)
        self.assertEqual(v2["revision"],2)
if __name__=="__main__":unittest.main()
