import os,tempfile,unittest,copy,datetime as dt
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens import dms,dms_demo,sfa
from storelens.app import app

class DMSRuleTests(unittest.TestCase):
    def setUp(self):
        self.at=sfa.parse("2026-12-30T08:00:00+08:00")
        self.stores=[{"id":"s1","name":"测试甲店"},{"id":"s2","name":"测试乙店"}]
        self.products=[{"sku":"A","name":"测试饮料A"},{"sku":"B","name":"测试饮料B"}]
        self.state=dms.empty()
        self.d=self.runop("distributor",{"actor_id":dms.OPS,"code":"D-1","name":"测试经销商","region":"测试片区"})
        self.runop("assignment",{"actor_id":dms.OPS,"distributor_id":self.d["id"],"store_id":"s1","reason":"测试门店业务归属"})
    def runop(self,op,p,at=None):
        self.state,result=dms.command(self.state,op,p,self.stores,self.products,at or self.at)
        return result
    def stock(self,sku,quantity,kind="receipt",reference="IN-1",actor=None):
        return self.runop("stock",{"actor_id":actor or dms.warehouse(self.d["id"]),"distributor_id":self.d["id"],"sku":sku,"quantity":quantity,"kind":kind,"reference":reference,"note":"测试库存业务凭证"})
    def order(self,lines=None,reference="SO-1",date="2026-12-30",actor=None):
        return self.runop("order",{"actor_id":actor or dms.receiver("s1"),"store_id":"s1","reference":reference,"due_date":date,"lines":lines or [{"sku":"A","quantity":10,"unit_price_cents":155}]})
    def action(self,o,a,actor=None,**kw):
        return self.runop("action",{"actor_id":actor or (dms.receiver("s1") if a=="deliver" else dms.warehouse(self.d["id"])),"order_id":o["id"],"revision":o["revision"],"action":a,"reference":"PROOF-1","note":"测试订单操作记录",**kw})
    def test_demo_snapshot_and_reconciliation(self):
        x=dms_demo.dataset();m=x["summary"]
        self.assertEqual((m["distributors"],m["assigned_stores"],m["unassigned_stores"],m["orders"],m["open_orders"],m["overdue_orders"],m["shortage_orders"]),(2,7,2,7,5,1,2))
        self.assertEqual((m["on_hand"],m["reserved"],m["available"],m["low_inventory_lines"]),(303,67,236,1))
        self.assertEqual((m["order_amount_cents"],m["delivered_amount_cents"],m["delivery_rate"]),(138150,20100,16.7))
        self.assertEqual((m["confirmed_stores"],m["open_shelf_tasks"],m["visits"],m["approved_visits"]),(4,17,6,1))
        self.assertEqual(x["reconciliation"],{"ok":True,"movements_checked":16,"balance_lines":5,"issues":[]})
    def test_strict_integer_and_sku(self):
        for qty in [True,1.5,0,-1,1000001]:
            with self.subTest(qty=qty),self.assertRaises(ValueError):self.stock("A",qty)
        with self.assertRaises(ValueError):self.stock("MISSING",10)
        with self.assertRaises(ValueError):self.stock("A",10,actor="warehouse:other")
    def test_duplicate_codes_and_refs(self):
        with self.assertRaises(dms.Conflict):self.runop("distributor",{"actor_id":dms.OPS,"code":"d-1","name":"重复经销商","region":"测试区"})
        self.stock("A",20)
        with self.assertRaises(dms.Conflict):self.stock("B",20,reference="in-1")
        self.order()
        with self.assertRaises(dms.Conflict):self.order(reference="so-1")
    def test_line_validation_and_due(self):
        for line in [{"sku":"A","quantity":0,"unit_price_cents":100},{"sku":"A","quantity":1,"unit_price_cents":1.5},{"sku":"A","quantity":1,"unit_price_cents":-10},{"sku":"NO","quantity":1,"unit_price_cents":100}]:
            with self.subTest(line=line),self.assertRaises(ValueError):self.order([line])
        line={"sku":"A","quantity":1,"unit_price_cents":100}
        with self.assertRaises(ValueError):self.order([line,line])
        for date in ["2026-12-29","2026-02-30","2027-12-30"]:
            with self.assertRaises(ValueError):self.order(date=date)
        with self.assertRaises(ValueError):self.order(actor="store:s2")
    def test_multi_line_atomic_shortage(self):
        self.stock("A",30);self.stock("B",2,reference="IN-2")
        o=self.order([{"sku":"A","quantity":10,"unit_price_cents":105},{"sku":"B","quantity":3,"unit_price_cents":123}]);before=copy.deepcopy(self.state)
        with self.assertRaises(dms.Conflict):self.action(o,"confirm")
        self.assertEqual(self.state,before);self.assertEqual(dms.get_balance(self.state,self.d["id"],"A")["reserved"],0)
    def test_adjust_must_preserve_reservation(self):
        self.stock("A",20);o=self.action(self.order(),"confirm");before=copy.deepcopy(self.state)
        with self.assertRaises(dms.Conflict):self.stock("A",-11,"adjust","AD-1")
        self.assertEqual(self.state,before);self.stock("A",-10,"adjust","AD-1")
        self.assertEqual(dms.get_balance(self.state,self.d["id"],"A"),{"on_hand":10,"reserved":10,"available":0})
        self.assertTrue(dms.reconcile(self.state)["ok"])
    def test_cancel_releases_only_reservation(self):
        self.stock("A",20);o=self.action(self.order(),"confirm");o=self.action(o,"cancel",actor=dms.receiver("s1"))
        self.assertEqual(o["status"],"cancelled");self.assertEqual(dms.get_balance(self.state,self.d["id"],"A"),{"on_hand":20,"reserved":0,"available":20});self.assertEqual(self.state["ledger"][-1]["kind"],"release")
        self.assertTrue(dms.reconcile(self.state)["ok"])
    def test_delivery_no_second_stock_change(self):
        self.stock("A",20);o=self.action(self.order(),"confirm");o=self.action(o,"ship");before=copy.deepcopy(self.state["ledger"]);o=self.action(o,"deliver")
        self.assertEqual(o["status"],"delivered");self.assertEqual(self.state["ledger"],before)
        self.assertEqual(dms.get_balance(self.state,self.d["id"],"A"),{"on_hand":10,"reserved":0,"available":10})
    def test_invalid_transition_and_stale(self):
        self.stock("A",20);o=self.order()
        with self.assertRaises(dms.Conflict):self.action(o,"ship")
        with self.assertRaises(ValueError):self.action(o,"confirm",actor="warehouse:wrong")
        c=self.action(o,"confirm")
        with self.assertRaises(dms.Conflict):self.action(o,"confirm")
        with self.assertRaises(dms.Conflict):self.action(c,"deliver")
        shipped=self.action(c,"ship")
        with self.assertRaises(dms.Conflict):self.action(shipped,"cancel")
    def test_reconcile_detects_changed_before_or_reserved(self):
        self.stock("A",20);o=self.action(self.order(),"confirm")
        corrupted=copy.deepcopy(self.state);corrupted["ledger"][-1]["before"]["available"]=999
        self.assertFalse(dms.reconcile(corrupted)["ok"])
        corrupted=copy.deepcopy(self.state);corrupted["orders"][0]["status"]="delivered"
        self.assertFalse(dms.reconcile(corrupted)["ok"])
    def test_exact_fen_and_maximum(self):
        o=self.order([{"sku":"A","quantity":3,"unit_price_cents":199},{"sku":"B","quantity":2,"unit_price_cents":101}])
        self.assertEqual(o["amount_cents"],799);self.assertEqual(o["quantity"],5)
        with self.assertRaises(ValueError):self.order([{"sku":"A","quantity":1000000,"unit_price_cents":10000000}],reference="BIG")

class DMSApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.tmp.name});self.env.start();self.c=TestClient(app);self.c.__enter__()
        self.today=sfa.now().date().isoformat()
        self.sid="demo-sh-01";self.sid2="demo-hz-01"
    def tearDown(self):self.c.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def post(self,path,p,status=200):
        r=self.c.post("/api/dms/"+path,json=p);self.assertEqual(r.status_code,status,r.text);return r.json()
    def dealer(self,code="T-1"):
        return self.post("distributors",{"actor_id":dms.OPS,"code":code,"name":"演示经销商"+code,"region":"模拟片区"})
    def assign(self,d,sid=None,status=200):
        return self.post("assignments",{"actor_id":dms.OPS,"store_id":sid or self.sid,"distributor_id":d["id"],"reason":"测试门店渠道关系"},status)
    def stock(self,d,qty=100,sku="NOVA-330",kind="receipt",ref="IN-1",status=200,actor=None):
        return self.post("stock",{"actor_id":actor or dms.warehouse(d["id"]),"distributor_id":d["id"],"sku":sku,"kind":kind,"quantity":qty,"reference":ref,"note":"模拟收货或盘点依据"},status)
    def order(self,qty=20,sid=None,ref="SO-1",status=200,lines=None):
        sid=sid or self.sid
        return self.post("orders",{"actor_id":dms.receiver(sid),"store_id":sid,"reference":ref,"due_date":self.today,"lines":lines or [{"sku":"NOVA-330","quantity":qty,"unit_price_cents":451}]},status)
    def action(self,o,a,status=200,actor=None,reference="PROOF-1",**kw):
        return self.post("orders/"+o["id"]+"/actions",{"actor_id":actor or (dms.receiver(o["store_id"]) if a=="deliver" else dms.warehouse(o["distributor_id"])),"action":a,"revision":o["revision"],"reference":reference,"note":"模拟履约凭证与说明",**kw},status)
    def get(self):return self.c.get("/api/dms?scope=local").json()
    def confirm_audit(self,a=None):
        a=a or self.c.post("/api/inspections/demo/photo").json();base="/api/inspections/"+a["id"]
        self.assertEqual(self.c.post(base+"/approve-matches").status_code,200)
        for s in a["slots"]:
            if s["status"]=="match":continue
            self.assertEqual(self.c.patch(base+"/slots/"+s["id"],json={"observation":s["observation"],"sku":s["observed"],"note":"模拟复核"}).status_code,200)
        r=self.c.post(base+"/finalize");self.assertEqual(r.status_code,200);return r.json()
    def test_demo_read_only_and_local_isolation(self):
        x=self.c.get("/api/dms").json();self.assertEqual(len(x["orders"]),7)
        self.assertEqual(self.get()["orders"],[]);self.assertEqual(self.get()["ledger"],[])
        self.action(x["orders"][0],"confirm",400)
        self.assertEqual(self.get()["distributors"],[])
    def test_full_order_lifecycle_persistence(self):
        d=self.dealer();self.assign(d);self.stock(d)
        o=self.order(20);self.assertEqual(self.get()["summary"]["reserved"],0)
        o=self.action(o,"confirm");self.assertEqual((self.get()["summary"]["on_hand"],self.get()["summary"]["reserved"],self.get()["summary"]["available"]),(100,20,80))
        self.action(o,"confirm",409)
        o=self.action(o,"ship",reference="SHIP-1")
        self.assertEqual((self.get()["summary"]["on_hand"],self.get()["summary"]["reserved"]),(80,0))
        self.action(o,"deliver",400,actor=dms.receiver(self.sid2))
        before=self.get()["ledger"];o=self.action(o,"deliver",reference="REC-1")
        x=self.get();self.assertEqual(x["ledger"],before);self.assertEqual(o["status"],"delivered");self.assertEqual(x["summary"]["delivery_rate"],100)
        self.assertEqual(x["summary"]["delivered_amount_cents"],9020);self.assertTrue(x["reconciliation"]["ok"]);self.assertEqual(len(o["history"]),4)
    def test_confirm_concurrency_no_oversell(self):
        d=self.dealer();self.assign(d);self.assign(d,self.sid2);self.stock(d,30)
        a=self.order(20);b=self.order(20,self.sid2,"SO-2")
        def reserve(o):
            return self.c.post("/api/dms/orders/"+o["id"]+"/actions",json={"actor_id":dms.warehouse(d["id"]),"revision":o["revision"],"action":"confirm"}).status_code
        with ThreadPoolExecutor(max_workers=2) as ex:results=list(ex.map(reserve,[a,b]))
        self.assertEqual(sorted(results),[200,409]);x=self.get()
        self.assertEqual((x["summary"]["on_hand"],x["summary"]["reserved"],x["summary"]["available"]),(30,20,10));self.assertTrue(x["reconciliation"]["ok"])
    def test_concurrent_stock_ref_idempotence(self):
        d=self.dealer();p={"actor_id":dms.warehouse(d["id"]),"distributor_id":d["id"],"sku":"NOVA-330","kind":"receipt","quantity":10,"reference":"IN-SAME","note":"重复入库测试凭证"}
        with ThreadPoolExecutor(max_workers=2) as ex:result=list(ex.map(lambda _:self.c.post("/api/dms/stock",json=p).status_code,range(2)))
        self.assertEqual(sorted(result),[200,409]);self.assertEqual(self.get()["summary"]["on_hand"],10)
    def test_transfer_block_and_historical_orders(self):
        d1=self.dealer();d2=self.dealer("T-2");self.assign(d1);self.stock(d1)
        o=self.order();self.assign(d2,status=409);o=self.action(o,"cancel")
        a=self.assign(d2);self.assertEqual(a["previous_distributor_id"],d1["id"])
        x=self.get();self.assertEqual(x["orders"][0]["distributor_id"],d1["id"])
        self.assertEqual(next(s for s in x["stores"] if s["store_id"]==self.sid)["assignment"]["distributor_id"],d2["id"])
    def test_unassigned_and_stock_scope_gates(self):
        self.order(status=400)
        d=self.dealer();self.stock(d,actor="warehouse:wrong",status=400)
        self.stock(d,qty=True,status=422)
        self.assign(d);self.stock(d)
        o=self.action(self.order(20),"confirm")
        self.stock(d,-81,kind="adjust",ref="AD-1",status=409)
        self.assertEqual(self.get()["summary"]["on_hand"],100)
    def test_actual_sfa_and_shelf_link_without_stock_mutation(self):
        prior=self.confirm_audit();d=self.dealer();self.assign(d)
        r=self.c.post("/api/sfa/visits",json={"actor_id":"mgr-west","rep_id":"rep-chen","store_id":self.sid,"date":self.today,"planned_time":"10:00","objective":"测试渠道终端拜访"});self.assertEqual(r.status_code,200,r.text)
        a=self.confirm_audit();x=self.get();s=next(s for s in x["stores"] if s["store_id"]==self.sid)
        self.assertEqual(s["confirmed_audit"]["id"],a["id"]);self.assertEqual(len(s["open_tasks"]),5);self.assertEqual(s["visits"],1);self.assertEqual(x["summary"]["on_hand"],0)
        old_tasks=self.c.get("/api/bootstrap").json()["tasks"];self.assertEqual(len(old_tasks),10)
        d2=self.dealer("T-2");self.assign(d2)
        s=next(s for s in self.get()["stores"] if s["store_id"]==self.sid);self.assertIsNone(s["confirmed_audit"]);self.assertEqual(s["open_tasks"],[]);self.assertEqual(s["visits"],0)
        self.assertEqual(len(self.c.get("/api/bootstrap").json()["tasks"]),10)
    def test_pending_multi_line_shortage_rolls_back(self):
        d=self.dealer();self.assign(d);self.stock(d,50);self.stock(d,3,"MINTA-330",ref="IN-2")
        o=self.order(lines=[{"sku":"NOVA-330","quantity":10,"unit_price_cents":400},{"sku":"MINTA-330","quantity":5,"unit_price_cents":500}]);before=self.get()["ledger"]
        self.action(o,"confirm",409);x=self.get();self.assertEqual(x["ledger"],before);self.assertEqual(x["summary"]["reserved"],0)
    def test_duplicate_proofs_rejected(self):
        d=self.dealer();self.assign(d);self.stock(d,100)
        a=self.action(self.order(10),"confirm");a=self.action(a,"ship",reference="SHIP-A")
        b=self.action(self.order(10,ref="SO-2"),"confirm")
        self.action(b,"ship",409,reference="ship-a");self.assertEqual(self.get()["summary"]["reserved"],10)
        b=self.action(b,"ship",reference="SHIP-B");a=self.action(a,"deliver",reference="REC-A")
        self.action(b,"deliver",409,reference="rec-a");self.assertEqual(self.get()["summary"]["delivered"],1)
if __name__=="__main__":unittest.main()
