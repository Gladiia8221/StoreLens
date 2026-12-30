import os,tempfile,unittest,json,copy
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from fastapi.testclient import TestClient
from storelens import engine as e,vision,db
from storelens.app import app,FIX

class RulesTests(unittest.TestCase):
    def test_calibration_matches_fixture(self):
        raw=e.color_observations(Image.open(FIX/"calibrated_shelf.jpg"),e.PLAN_ROWS,e.CATALOG)
        truth=json.loads((FIX/"ground_truth.json").read_text())["slots"]
        self.assertEqual(len(raw),24)
        self.assertEqual([(x["observation"],x["observed"]) for x in raw],[(x["observation"],x["observed"]) for x in truth])
    def test_photo_compliance(self):
        sl=e.normalize_observations(e.photo_observations(),e.PHOTO_EXPECTED,e.PHOTO_CATALOG,"fixture_replay",e.PHOTO_LAYOUT)
        m=e.metrics(sl,e.PHOTO_CATALOG)
        self.assertEqual((m["total"],m["match"],m["misplaced"],m["gaps"],m["confirmed_gaps"],m["unknown"],m["reviewed"]),(24,19,3,2,0,0,0))
        self.assertEqual(m["compliance"],79.2)
        self.assertEqual(m["share_denominator"],22)
        self.assertAlmostEqual(sum(x["percent"] for x in m["shares"]),100,delta=.2)
    def test_missing_unknown_and_duplicate(self):
        raw=[{"row":1,"col":1,"observation":"visible","observed":e.M,"score":.9},{"row":1,"col":1,"observation":"empty","score":.9},
             {"row":1,"col":2,"observation":"visible","observed":"INVALID","score":.99},{"row":1,"col":3,"observation":"visible","observed":e.M,"score":.5}]
        sl=e.normalize_observations(raw,e.PLAN_ROWS,e.CATALOG,"vision_api")
        self.assertTrue(all(x["status"]=="unknown" for x in sl))
    def test_malformed_model_observations(self):
        raw=[{"row":1,"col":1,"observation":[],"observed":{},"score":.9},{"row":1,"col":2,"observation":"visible","observed":[],"score":.9},
             {"row":1,"col":3,"observation":"visible","observed":e.M,"score":1.5},{"row":True,"col":1,"observation":"visible","observed":e.M}]
        sl=e.normalize_observations(raw,e.PLAN_ROWS,e.CATALOG,"vision_api")
        self.assertEqual(sum(x["status"]=="unknown" for x in sl),24)
    def test_gap_requires_review(self):
        sl=e.normalize_observations(e.photo_observations(),e.PHOTO_EXPECTED,e.PHOTO_CATALOG,"fixture_replay")
        gap=next(x for x in sl if x["status"]=="suspected_gap")
        changed=e.review_slot(gap,"empty",None,"现场确认",{x["sku"] for x in e.PHOTO_CATALOG})
        self.assertTrue(changed["reviewed"]);self.assertEqual(changed["status"],"confirmed_gap")
        self.assertEqual(gap["status"],"suspected_gap")
    def test_unsupported_plan(self):
        with self.assertRaises(ValueError):e.validate_rows([[e.M],[e.M,e.N]],{e.M,e.N})
        with self.assertRaises(ValueError):e.validate_rows([["UNKNOWN"]],{e.M,e.N})
    def test_unknown_not_restock(self):
        sl=e.normalize_observations([],[[e.M]],e.CATALOG,"manual")
        sl=[e.review_slot(sl[0],"unknown",None,"低清",{p["sku"] for p in e.CATALOG})]
        tasks=e.make_tasks({"slots":sl,"id":"a","store":{"name":"s"}})
        self.assertEqual(tasks[0]["type"],"recheck")
    def test_unreviewed_prevents_task(self):
        sl=e.normalize_observations([],[[e.M]],e.CATALOG,"manual")
        with self.assertRaises(ValueError):e.make_tasks({"slots":sl,"id":"a","store":{"name":"s"}})

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.tmp.name,"STORELENS_VISION_URL":"","STORELENS_VISION_MODEL":"","STORELENS_VISION_KEY":""})
        self.env.start();self.ctx=TestClient(app);self.c=self.ctx.__enter__()
    def tearDown(self):
        self.ctx.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def photo(self):
        r=self.c.get("/api/bootstrap");self.assertEqual(r.status_code,200)
        return self.c.get("/api/inspections/"+r.json()["audits"][0]["id"]).json()
    def create_manual(self):
        with open(FIX/"simulated_store.png","rb") as f:
            r=self.c.post("/api/inspections/upload",data={"store_id":e.PHOTO_STORE["id"],"mode":"manual"},files={"file":("sample.png",f,"image/png")})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    def test_startup_and_static(self):
        self.assertEqual(self.c.get("/").status_code,200);self.assertEqual(self.c.get("/assets/app.js").status_code,200)
        self.assertEqual(self.c.get("/api/health").json()["version"],"3.0.0")
        a=self.photo();self.assertEqual(a["provider"],"fixture_replay");self.assertEqual(self.c.get(a["photo"]).status_code,200)
    def test_demo_calibration_actual(self):
        r=self.c.post("/api/inspections/demo/calibration");self.assertEqual(r.status_code,200)
        a=r.json();self.assertEqual(a["provider"],"calibration");self.assertEqual(a["metrics"]["unknown"],1);self.assertEqual(a["metrics"]["gaps"],2)
    def test_no_tasks_before_finalize(self):
        a=self.photo()
        self.assertEqual(self.c.post("/api/inspections/"+a["id"]+"/finalize").status_code,409)
        self.assertEqual(self.c.get("/api/bootstrap").json()["tasks"],[])
    def test_complete_review_tasks_idempotency_and_lock(self):
        a=self.photo();base="/api/inspections/"+a["id"]
        r=self.c.post(base+"/approve-matches");self.assertEqual(r.status_code,200);self.assertEqual(r.json()["metrics"]["reviewed"],19)
        for s in a["slots"]:
            if s["status"]=="match":continue
            r=self.c.patch(base+"/slots/"+s["id"],json={"observation":s["observation"],"sku":s["observed"],"note":"已查看图片"})
            self.assertEqual(r.status_code,200,r.text)
        r=self.c.post(base+"/finalize");self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["metrics"]["reviewed"],24)
        tasks=self.c.get("/api/bootstrap").json()["tasks"];self.assertEqual(len(tasks),5)
        self.assertEqual(sum(x["type"]=="restock" for x in tasks),2)
        self.assertEqual(self.c.post(base+"/finalize").status_code,200);self.assertEqual(len(self.c.get("/api/bootstrap").json()["tasks"]),5)
        self.assertEqual(self.c.patch(base+"/slots/1-1",json={"observation":"unknown"}).status_code,409)
        t=tasks[0];r=self.c.patch("/api/tasks/"+t["id"],json={"status":"已完成"});self.assertEqual(r.json()["status"],"已完成")
        report=self.c.get(base+"/report");self.assertEqual(report.status_code,200);self.assertIn("巡检编号",report.text)
    def test_manual_upload(self):
        a=self.create_manual();self.assertEqual(a["metrics"]["unknown"],24);self.assertEqual(a["provider"],"manual")
        self.assertEqual(self.c.get(a["photo"]).status_code,200)
        self.assertEqual(self.c.get("/api/images/foo.jpg").status_code,404)
    def test_corrupt_image(self):
        r=self.c.post("/api/inspections/upload",data={"store_id":e.PHOTO_STORE["id"],"mode":"manual"},files={"file":("bad.png",b"abc","image/png")})
        self.assertEqual(r.status_code,400)
    def test_vision_without_key_no_fake_result(self):
        with open(FIX/"simulated_store.png","rb") as f:
            r=self.c.post("/api/inspections/upload",data={"store_id":e.PHOTO_STORE["id"],"mode":"vision","consent":"true"},files={"file":("x.png",f,"image/png")})
        self.assertEqual(r.status_code,503);self.assertEqual(len(self.c.get("/api/bootstrap").json()["audits"]),1)
    def test_vision_consent_required(self):
        with open(FIX/"simulated_store.png","rb") as f:
            r=self.c.post("/api/inspections/upload",data={"store_id":e.PHOTO_STORE["id"],"mode":"vision"},files={"file":("x.png",f,"image/png")})
        self.assertEqual(r.status_code,400)
    def test_mock_vision_adapter(self):
        import httpx
        with patch.dict(os.environ,{"STORELENS_VISION_URL":"https://vision.example.test/v1/chat/completions","STORELENS_VISION_MODEL":"test-model","STORELENS_VISION_KEY":"excluded-test-secret"}):
            def handler(req):
                body=json.loads(req.content)
                self.assertEqual(body["model"],"test-model")
                self.assertTrue(body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
                self.assertEqual(len(body["messages"][0]["content"]),4)
                self.assertIn(e.M,body["messages"][0]["content"][2]["text"])
                return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps({"observations":[{"row":1,"col":1,"observation":"visible","observed":e.M,"score":.9}]})}}],"usage":{"total_tokens":123}})
            with httpx.Client(transport=httpx.MockTransport(handler)) as client:
                raw,meta=vision.analyze(Image.open(FIX/"calibrated_shelf.jpg"),e.PLAN_ROWS,e.CATALOG,e.LAYOUT,client=client,reference_images=[(e.M,Image.open(FIX/"MINTA-330.jpg"))])
            self.assertEqual(raw[0]["observed"],e.M);self.assertEqual(meta["usage"]["total_tokens"],123);self.assertEqual(meta["references_sent"],1)
            self.assertNotIn("excluded-test-secret",json.dumps(meta))
    def test_store_plan_catalog_snapshot(self):
        s=self.c.post("/api/stores",json={"name":"测试门店","type":"便利店"}).json()
        p={"sku":"NEW-01","name":"测试","brand":"Test","color":"#335577","price":2,"description":"测试"}
        self.assertEqual(self.c.post("/api/catalog",json=p).status_code,200)
        self.assertEqual(self.c.put("/api/plans/"+s["id"],json={"name":"测试方案","rows":[[p["sku"],p["sku"]]]}).status_code,200)
        with open(FIX/"simulated_store.png","rb") as f:
            a=self.c.post("/api/inspections/upload",data={"store_id":s["id"]},files={"file":("a.png",f,"image/png")}).json()
        self.assertEqual(len(a["slots"]),2)
        self.c.put("/api/plans/"+s["id"],json={"name":"第二版","rows":[[p["sku"]]]})
        self.assertEqual(len(self.c.get("/api/inspections/"+a["id"]).json()["slots"]),2)
        self.assertEqual(self.c.put("/api/plans/"+s["id"],json={"name":"坏方案","rows":[["NOPE"]]}).status_code,400)
    def test_reference_image_and_edit_preserve(self):
        p={"sku":"P-REF","name":"测试饮料","brand":"Test","color":"#446677","price":None,"description":"测试"}
        self.assertEqual(self.c.post("/api/catalog",json=p).status_code,200)
        with open(FIX/"MINTA-330.jpg","rb") as f:
            r=self.c.post("/api/catalog/P-REF/reference",files={"file":("ref.jpg",f,"image/jpeg")})
        self.assertEqual(r.status_code,200,r.text);link=r.json()["reference"]
        self.assertEqual(self.c.get(link).status_code,200)
        p["name"]="更名后"
        self.assertEqual(self.c.post("/api/catalog",json=p).json()["reference"],link)
    def test_batch_preserves_manual_note(self):
        a=self.photo();base="/api/inspections/"+a["id"]
        self.c.patch(base+"/slots/1-1",json={"observation":"visible","sku":a["slots"][0]["expected"],"note":"独立人工复核记录"})
        r=self.c.post(base+"/approve-matches")
        self.assertEqual(r.json()["slots"][0]["note"],"独立人工复核记录")
    def test_csv_formula_guard(self):
        a=self.create_manual();base="/api/inspections/"+a["id"]
        self.c.patch(base+"/slots/1-1",json={"observation":"unknown","note":"=1+1"})
        self.assertIn("'=1+1",self.c.get(base+"/report").text)
    def test_invalid_layout(self):
        with open(FIX/"simulated_store.png","rb") as f:
            r=self.c.post("/api/inspections/upload",data={"store_id":e.PHOTO_STORE["id"],"left":.9,"right":.1},files={"file":("x.png",f,"image/png")})
        self.assertEqual(r.status_code,400)
    def test_invalid_sku_rejected(self):
        a=self.photo()
        self.assertEqual(self.c.patch("/api/inspections/"+a["id"]+"/slots/1-1",json={"observation":"visible","sku":"NOT-REGISTERED"}).status_code,400)
if __name__=="__main__":unittest.main()
