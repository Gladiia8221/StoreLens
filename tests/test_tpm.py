import copy,datetime as dt,os,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens import tpm,tpm_demo,dms,sfa
from storelens.app import app,FIX
from storelens.engine import DEMO_PLAN
NOTE="测试操作与业务说明"
class TPMRules(unittest.TestCase):
    def setUp(self):
        self.at=sfa.parse("2026-12-30T08:00:00+08:00")
        self.channel=dms.empty();self.stores=[{"id":"a","name":"测试甲店"},{"id":"b","name":"测试乙店"}];self.products=[{"sku":"A","name":"商品A"},{"sku":"B","name":"商品B"}];self.audits=[];self.visits=[];self.state=tpm.empty()
        self.dealer=self.dms("distributor",{"actor_id":dms.OPS,"code":"D-1","name":"测试经销商","region":"模拟片区"})
        for st in self.stores:self.assign(st["id"],self.dealer)
    def dms(self,op,p):
        self.channel,r=dms.command(self.channel,op,p,self.stores,self.products,self.at);return r
    def assign(self,sid,dl):return self.dms("assignment",{"actor_id":dms.OPS,"store_id":sid,"distributor_id":dl["id"],"reason":NOTE})
    def runop(self,op,p,at=None):
        self.state,r=tpm.command(self.state,op,p,self.channel,self.stores,self.products,self.audits,self.visits,at or self.at);return r
    def campaign(self,**kw):
        p={"actor_id":tpm.OPS,"code":"P-1","name":"促销活动","sku":"A","store_ids":["a","b"],"budget_cents":10000,"store_cap_cents":8000,"min_facings":2,"start_date":"2026-12-30","end_date":"2026-12-30","policy":NOTE};p.update(kw);return self.runop("campaign",p)
    def action(self,kind,r,action,actor,at=None,**kw):
        return self.runop(kind+"_action",{kind+"_id":r["id"],"revision":r["revision"],"actor_id":actor,"action":action,"note":NOTE,**kw},at)
    def active(self,**kw):return self.action("campaign",self.campaign(**kw),"activate",tpm.OPS)
    def audit(self,sid="a",facings=2,**kw):
        a={"id":"audit-"+str(len(self.audits)),"store":{"id":sid},"products":self.products,"source":"模拟确认巡检","status":"已确认","created_at":sfa.stamp(self.at),"finalized_at":sfa.stamp(self.at),"slots":[{"id":str(i),"reviewed":True,"observation":"visible","observed":"A"} for i in range(facings)]+[{"id":"unknown","reviewed":True,"observation":"unknown","observed":"A"}]};a.update(kw);self.audits.append(a);return a
    def submit(self,c,a,**kw):
        p={"actor_id":"rep-chen","campaign_id":c["id"],"store_id":a["store"]["id"],"audit_id":a["id"],"note":NOTE};p.update(kw);return self.runop("execution",p)
    def accept(self,c,sid="a"):
        e=self.submit(c,self.audit(sid));return self.action("execution",e,"accept",tpm.REVIEW)
    def claim(self,c,e,amount=7000,ref="C-1",**kw):
        p={"actor_id":dms.warehouse(e["distributor_id"]),"campaign_id":c["id"],"execution_id":e["id"],"amount_cents":amount,"reference":ref,"note":NOTE};p.update(kw);return self.runop("claim",p)
    def test_fixed_demo(self):
        d=tpm_demo.dataset();self.assertEqual(d["summary"],{"campaigns":4,"active_campaigns":2,"closed_campaigns":1,"draft_campaigns":1,"target_store_campaigns":8,"accepted_store_campaigns":4,"coverage_pct":50.0,"budget_cents":315000,"pending_cents":30000,"approved_cents":40000,"settled_cents":80000,"available_cents":150000,"closed_unspent_cents":15000,"pending_executions":1,"pending_claims":1});self.assertTrue(d["reconciliation"]["ok"])
    def test_role_and_strict_amount(self):
        for kw in ({"actor_id":"rep-chen"},{"budget_cents":True},{"budget_cents":100.1},{"min_facings":0},{"store_cap_cents":10001},{"store_ids":["a","a"]},{"store_ids":["missing"]},{"end_date":"2026-12-29"}):
            with self.assertRaises(ValueError):self.campaign(**kw)
        self.assertEqual(self.state,tpm.empty())
    def test_duplicate_and_overlap(self):
        c=self.active()
        with self.assertRaises(tpm.Conflict):self.campaign(code="p-1")
        b=self.campaign(code="P-2",store_ids=["b"])
        with self.assertRaisesRegex(tpm.Conflict,"重叠"):self.action("campaign",b,"activate",tpm.OPS)
        self.action("campaign",self.campaign(code="P-3",sku="B"),"activate",tpm.OPS)
    def test_draft_cancel_and_prepublish(self):
        c=self.campaign();a=self.audit()
        with self.assertRaises(tpm.Conflict):self.submit(c,a)
        c=self.action("campaign",c,"cancel",tpm.OPS)
        with self.assertRaises(tpm.Conflict):self.action("campaign",c,"activate",tpm.OPS)
    def test_evidence_time_and_status(self):
        c=self.active()
        for a in [self.audit(status="待复核"),self.audit(created_at="2026-12-30T07:59:00+08:00"),self.audit(finalized_at="2026-12-30T09:00:00+08:00"),self.audit(products=[{"sku":"B"}])]:
            with self.assertRaises(ValueError):self.submit(c,a)
        a=self.audit("b")
        with self.assertRaises(ValueError):self.submit(c,a,store_id="a")
    def test_unknown_not_counted_fail_closed(self):
        c=self.active();a=self.audit(facings=1);e=self.submit(c,a)
        self.assertEqual((e["evidence"]["facings"],e["evidence"]["unknown_slots"],e["evidence"]["rule_pass"]),(1,1,False))
        with self.assertRaises(tpm.Conflict):self.action("execution",e,"accept",tpm.REVIEW)
        with self.assertRaises(tpm.Conflict):self.claim(c,e)
        e=self.action("execution",e,"reject",tpm.REVIEW)
        with self.assertRaises(tpm.Conflict):self.submit(c,a)
        self.accept(c)
    def test_optional_sfa_must_match(self):
        c=self.active();a=self.audit()
        v={"id":"v","status":"submitted","audit_id":a["id"],"store_id":"a","rep_id":"rep-chen","reviewed_at":sfa.stamp(self.at)}
        self.visits.append(v)
        with self.assertRaises(ValueError):self.submit(c,a,visit_id="v")
        v["status"]="approved"
        with self.assertRaises(ValueError):self.submit(c,a,visit_id="v",actor_id="rep-lin")
        self.assertEqual(self.submit(c,a,visit_id="v")["evidence"]["visit_id"],"v")
    def test_transfer_snapshot(self):
        c=self.active();e=self.accept(c)
        other=self.dms("distributor",{"actor_id":dms.OPS,"code":"D-2","name":"其他经销商","region":"测试区域"})
        self.assign("a",other);self.assign("b",other)
        with self.assertRaisesRegex(tpm.Conflict,"归属已变化"):self.submit(c,self.audit("b"))
        with self.assertRaises(ValueError):self.claim(c,e,actor_id=dms.warehouse(other["id"]))
        self.assertEqual(self.claim(c,e)["distributor_id"],self.dealer["id"])
    def test_stale_draft_assignment(self):
        c=self.campaign();other=self.dms("distributor",{"actor_id":dms.OPS,"code":"D-2","name":"其他经销商","region":"测试区域"});self.assign("a",other)
        with self.assertRaisesRegex(tpm.Conflict,"归属已变化"):self.action("campaign",c,"activate",tpm.OPS)
    def test_budget_lifecycle_and_duplicate(self):
        c=self.active();e=self.accept(c);e2=self.accept(c,"b")
        x=self.claim(c,e);before=copy.deepcopy(self.state)
        with self.assertRaisesRegex(tpm.Conflict,"预算余额不足"):self.claim(c,e2,4000,"C-2")
        self.assertEqual(self.state,before)
        with self.assertRaises(tpm.Conflict):self.claim(c,e,2000,"C-3")
        x=self.action("claim",x,"approve",tpm.FINANCE);self.assertEqual(tpm.budget(c,self.state["claims"])["available"],3000)
        x=self.action("claim",x,"settle",tpm.FINANCE,reference="SET-1");self.assertEqual(tpm.budget(c,self.state["claims"])["settled"],7000);self.assertEqual(tpm.budget(c,self.state["claims"])["available"],3000)
        with self.assertRaises(tpm.Conflict):self.action("claim",x,"reject",tpm.FINANCE)
        self.assertTrue(tpm.reconcile(self.state)["ok"])
    def test_rejection_release_and_new_reference(self):
        c=self.active();e=self.accept(c);x=self.claim(c,e);x=self.action("claim",x,"reject",tpm.FINANCE);self.assertEqual(tpm.budget(c,self.state["claims"])["available"],10000)
        with self.assertRaises(tpm.Conflict):self.claim(c,e,5000,"c-1")
        self.claim(c,e,5000,"C-2")
    def test_stale_and_role_gates(self):
        c=self.active();e=self.accept(c);x=self.claim(c,e);before=copy.deepcopy(x)
        with self.assertRaises(ValueError):self.action("claim",x,"approve","tpm-ops")
        with self.assertRaises(tpm.Conflict):self.action("claim",x,"settle",tpm.FINANCE,reference="SET")
        x=self.action("claim",x,"approve",tpm.FINANCE)
        with self.assertRaises(tpm.Conflict):self.action("claim",before,"reject",tpm.FINANCE)
    def test_close_gates(self):
        c=self.active();e=self.accept(c);x=self.claim(c,e)
        tomorrow=self.at+dt.timedelta(days=1)
        with self.assertRaises(tpm.Conflict):self.action("campaign",c,"close",tpm.OPS)
        with self.assertRaises(tpm.Conflict):self.action("campaign",c,"close",tpm.OPS,tomorrow)
        self.action("claim",x,"reject",tpm.FINANCE,tomorrow);c=self.action("campaign",c,"close",tpm.OPS,tomorrow)
        with self.assertRaises(tpm.Conflict):self.claim(c,e,1000,"C-2")
    def test_reconcile_detects_orphan_and_overspend(self):
        c=self.active();e=self.accept(c);self.claim(c,e);bad=copy.deepcopy(self.state);bad["claims"][0]["amount_cents"]=20000;self.assertFalse(tpm.reconcile(bad)["ok"]);bad=copy.deepcopy(self.state);bad["claims"][0]["execution_id"]="missing";self.assertFalse(tpm.reconcile(bad)["ok"])
    def test_scenario_positive_negative_zero(self):
        p={"baseline_units":1000,"promotion_units":1400,"contribution_cents_per_unit":300,"spend_cents":80000,"other_cost_cents":15000}
        r=tpm.scenario(p);self.assertEqual((r["incremental_units"],r["net_incremental_contribution_cents"],r["roi_pct"],r["break_even_incremental_units"]),(400,25000,26.3,317))
        p["promotion_units"]=900;self.assertEqual(tpm.scenario(p)["net_incremental_contribution_cents"],-125000)
        p.update(spend_cents=0,other_cost_cents=0,contribution_cents_per_unit=0);r=tpm.scenario(p);self.assertIsNone(r["roi_pct"]);self.assertIsNone(r["break_even_incremental_units"])
        with self.assertRaises(ValueError):tpm.scenario({**p,"baseline_units":True})

class TPMApi(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.tmp.name});self.env.start();self.c=TestClient(app);self.c.__enter__()
        self.today=sfa.now().date().isoformat()
    def tearDown(self):self.c.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def post(self,path,p,status=200):
        r=self.c.post("/api/"+path,json=p);self.assertEqual(r.status_code,status,r.text);return r.json()
    def get(self):return self.c.get("/api/tpm?scope=local").json()
    def setup_dealer(self):
        d=self.post("dms/distributors",{"actor_id":dms.OPS,"code":"TPM-D1","name":"演示经销商","region":"模拟片区"})
        for sid in ["demo-sh-01","demo-hz-01"]:self.post("dms/assignments",{"actor_id":dms.OPS,"store_id":sid,"distributor_id":d["id"],"reason":NOTE})
        return d
    def setup_campaign(self,**kw):
        p={"actor_id":tpm.OPS,"code":"API-P1","name":"测试促销活动","sku":"NOVA-330","store_ids":["demo-sh-01","demo-hz-01"],"budget_cents":10000,"store_cap_cents":8000,"min_facings":1,"start_date":self.today,"end_date":self.today,"policy":NOTE};p.update(kw)
        c=self.post("tpm/campaigns",p);return self.act("campaign",c,"activate",tpm.OPS)
    def act(self,k,r,a,actor,status=200,**kw):return self.post(f"tpm/{k}s/{r['id']}/actions",{"actor_id":actor,"revision":r["revision"],"action":a,"note":NOTE,**kw},status)
    def confirm(self,kind):
        # For API integration, upload the original controlled sample and assign a
        # synthetic test store plan containing the same NOVA catalog. Photo demo
        # uses a different catalog, and must NOT bypass the SKU check.
        sid="demo-sh-01" if kind=="photo" else "demo-hz-01"
        plan=self.c.put("/api/plans/"+sid,json={"name":"测试模拟货架","rows":DEMO_PLAN["rows"]})
        self.assertEqual(plan.status_code,200,plan.text)
        a=self.c.post("/api/inspections/upload",data={"store_id":sid,"mode":"manual"},files={"file":("synthetic.jpg",(FIX/"calibrated_shelf.jpg").read_bytes(),"image/jpeg")})
        self.assertEqual(a.status_code,200,a.text);a=a.json();base="/api/inspections/"+a["id"]
        for slot in a["slots"]:
            sku=slot["expected"]
            self.assertEqual(self.c.patch(base+"/slots/"+slot["id"],json={"observation":"visible","sku":sku,"note":NOTE}).status_code,200)
        r=self.c.post(base+"/finalize");self.assertEqual(r.status_code,200);return r.json()
    def submit(self,c,a,**kw):return self.post("tpm/executions",{"actor_id":"rep-chen","campaign_id":c["id"],"store_id":a["store"]["id"],"audit_id":a["id"],"note":NOTE,**kw})
    def claim_payload(self,c,e,ref,amount=7000):return {"actor_id":dms.warehouse(e["distributor_id"]),"campaign_id":c["id"],"execution_id":e["id"],"amount_cents":amount,"reference":ref,"note":NOTE}
    def test_demo_local_isolation(self):
        self.assertEqual(self.c.get("/api/tpm").json()["summary"]["campaigns"],4);self.assertEqual(self.get()["summary"]["campaigns"],0)
        self.assertEqual(self.c.get("/api/tpm?scope=demo").json(),self.c.get("/api/tpm").json())
        self.post("tpm/campaigns/tpm-demo-campaign-001/actions",{"actor_id":tpm.OPS,"revision":1,"action":"cancel","note":NOTE},400);self.assertEqual(self.get()["campaigns"],[])
    def test_local_claim_lifecycle_and_inventory_unchanged(self):
        d=self.setup_dealer();self.post("dms/stock",{"actor_id":dms.warehouse(d["id"]),"distributor_id":d["id"],"sku":"NOVA-330","kind":"receipt","quantity":100,"reference":"IN-1","note":NOTE})
        before=self.c.get("/api/dms?scope=local").json()["ledger"]
        c=self.setup_campaign();a=self.confirm("photo");e=self.submit(c,a);e=self.act("execution",e,"accept",tpm.REVIEW)
        p=self.claim_payload(c,e,"EXP-1");x=self.post("tpm/claims",p);self.assertEqual(self.get()["summary"]["available_cents"],3000)
        x=self.act("claim",x,"approve",tpm.FINANCE);x=self.act("claim",x,"settle",tpm.FINANCE,reference="SET-1")
        r=self.get();self.assertEqual(r["summary"]["settled_cents"],7000);self.assertEqual(r["summary"]["available_cents"],3000);self.assertEqual(len(x["history"]),3);self.assertEqual(r["claims"][0]["status"],"settled")
        self.assertEqual(self.c.get("/api/dms?scope=local").json()["ledger"],before);self.assertTrue(r["reconciliation"]["ok"])
    def test_concurrent_claim_budget(self):
        self.setup_dealer();c=self.setup_campaign()
        a=self.confirm("photo");b=self.confirm("calibration")
        e=self.act("execution",self.submit(c,a),"accept",tpm.REVIEW);f=self.act("execution",self.submit(c,b),"accept",tpm.REVIEW)
        ps=[self.claim_payload(c,e,"EXP-A"),self.claim_payload(c,f,"EXP-B")]
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda p:self.c.post("/api/tpm/claims",json=p).status_code,ps))
        self.assertEqual(sorted(results),[200,409]);r=self.get();self.assertEqual((r["summary"]["pending_cents"],r["summary"]["available_cents"]),(7000,3000));self.assertTrue(r["reconciliation"]["ok"])
    def test_concurrent_duplicate_voucher(self):
        self.setup_dealer();c=self.setup_campaign();e=self.act("execution",self.submit(c,self.confirm("photo")),"accept",tpm.REVIEW);p=self.claim_payload(c,e,"EXP-A",1000)
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:self.c.post("/api/tpm/claims",json=p).status_code,[0,1]))
        self.assertEqual(sorted(results),[200,409]);self.assertEqual(self.get()["summary"]["pending_cents"],1000)
    def test_sfa_real_api_link(self):
        self.setup_dealer();c=self.setup_campaign()
        v=self.post("sfa/visits",{"actor_id":"mgr-west","rep_id":"rep-chen","store_id":"demo-sh-01","date":self.today,"planned_time":"10:00","objective":NOTE})
        v=self.post("sfa/visits/"+v["id"]+"/actions",{"actor_id":"rep-chen","action":"checkin","revision":v["revision"],"attested":True})
        a=self.confirm("photo")
        v=self.post("sfa/visits/"+v["id"]+"/actions",{"actor_id":"rep-chen","action":"submit","revision":v["revision"],"audit_id":a["id"],"communicated":True,"promotion":"checked","note":NOTE,"followup":NOTE})
        v=self.post("sfa/visits/"+v["id"]+"/actions",{"actor_id":"mgr-west","action":"approve","revision":v["revision"],"reason":NOTE})
        e=self.submit(c,a,visit_id=v["id"]);self.assertEqual(e["evidence"]["visit_id"],v["id"])
    def test_invalid_scenario_and_exact_amount(self):
        p={"baseline_units":1000,"promotion_units":1400,"contribution_cents_per_unit":300,"spend_cents":80000,"other_cost_cents":15000}
        self.assertEqual(self.post("tpm/scenario",p)["roi_pct"],26.3)
        self.post("tpm/scenario",{**p,"baseline_units":True},422)
if __name__=="__main__":unittest.main()
