import json,os,tempfile,unittest
from unittest.mock import patch
from io import BytesIO
import httpx
from PIL import Image
from fastapi.testclient import TestClient
from storelens import vision_budget as vb
from storelens.app import app,FIX
from storelens.engine import CATALOG,PLAN_ROWS,LAYOUT,DEMO_STORE,normalize_observations

CFG={"STORELENS_UNIFIED_DIFY_BASE":"https://example.test/v1","STORELENS_UNIFIED_DIFY_KEY":"synthetic-only"}
class BudgetTests(unittest.TestCase):
    def test_bounded_image_and_grid(self):
        image=Image.open(FIX/"calibrated_shelf.jpg")
        sheet=vb.compact_sheet(image,3,8,LAYOUT)
        b,m=vb.bounded_jpeg(sheet,vb.image_budget(3,8))
        self.assertLessEqual(len(b),vb.MAX_IMAGE_BYTES);self.assertLessEqual(max(m["width"],m["height"]),768)
        self.assertEqual(Image.open(BytesIO(b)).format,"JPEG")
        with self.assertRaises(ValueError):vb.compact_sheet(image,6,12,LAYOUT)
    def test_alias_stability_scope_and_spec(self):
        encoded,a=vb.prepare_catalog(CATALOG);encoded2,b=vb.prepare_catalog(list(reversed(CATALOG)))
        self.assertEqual((encoded,a),(encoded2,b))
        self.assertEqual(set(a.values()),{p["sku"] for p in CATALOG})
        self.assertTrue(all(x["sku"].startswith("P") for x in json.loads(encoded)))
        self.assertTrue(all("330" in x["description"] for x in json.loads(encoded)))
        ref=[{"sku":"REF-X","name":"blue package","brand":"Test","description":"blue and white logo"}]
        r,m=vb.prepare_catalog(ref,"packaging_reference")
        self.assertIn("匹配包装类型",r);self.assertEqual(m,{"R01":"REF-X"})
        with self.assertRaises(ValueError):vb.prepare_catalog(ref)
        with self.assertRaises(ValueError):vb.prepare_catalog(CATALOG,"packaging_reference")
    def test_no_silent_catalog_truncate(self):
        with self.assertRaises(ValueError):vb.prepare_catalog([{"sku":f"X{i}"} for i in range(33)])
        with self.assertRaises(ValueError):vb.prepare_catalog([CATALOG[0],CATALOG[0]])
    def test_decode_rejects_invalid_duplicate_empty_and_missing(self):
        rows=[{"row":1,"col":1,"observation":"visible","observed":"P01","score":.99},{"row":1,"col":1,"observation":"visible","observed":"P01","score":.99},{"row":1,"col":2,"observation":"empty","observed":None,"score":1.0},{"row":1,"col":3,"observation":"visible","observed":"P99","score":.99},{"row":2,"col":1,"observation":"visible","observed":"P01","score":float("nan")},{"row":2,"col":2,"observation":"visible","observed":"P01","score":.69}]
        out,stats=vb.decode(rows,{"P01":"SKU"},2,3);self.assertEqual([x["observation"] for x in out],["unknown"]*6)
        self.assertEqual(set(stats["gate_counts"]),{"duplicate_cell","empty_requires_human","outside_catalog","invalid_score","low_score","missing_cell"})
    def test_actual_protocol_one_call_no_truth_or_ref_images(self):
        seen=[]
        def handler(req):
            seen.append(req)
            if req.url.path.endswith("upload"):
                self.assertIn(b"compact.jpg",req.content)
                return httpx.Response(201,json={"id":"fixture-file"})
            body=json.loads(req.content)
            self.assertEqual(set(body["inputs"]),{"packet","shelf_image","catalog_json","grid"})
            cat=json.loads(body["inputs"]["catalog_json"])
            self.assertEqual(cat[0]["sku"],"P01")
            item={"row":1,"col":1,"observation":"visible","observed":"P01","score":.9,"reason":"test"}
            return httpx.Response(200,json={"data":{"status":"succeeded","total_tokens":12,"outputs":{"result_json":{"observations":[item]},"raw_observations":{"observations":[item]}}}})
        with patch.dict(os.environ,CFG),httpx.Client(transport=httpx.MockTransport(handler)) as c:
            result,meta=vb.request(Image.open(FIX/"calibrated_shelf.jpg"),3,8,CATALOG,client=c)
            self.assertEqual(len(seen),2);self.assertEqual(meta["workflow_calls"],1);self.assertEqual(meta["total_tokens"],12);self.assertIsNone(meta["cost_usd"])
            self.assertEqual(sum(x["observation"]=="visible" for x in result),1)
            self.assertEqual(len(result),24);self.assertTrue(meta["raw_available"])
    def test_failure_no_retry(self):
        seen=[]
        def handler(req):
            seen.append(req)
            return httpx.Response(429)
        with patch.dict(os.environ,CFG),httpx.Client(transport=httpx.MockTransport(handler)) as c:
            with self.assertRaisesRegex(ValueError,"429"):vb.request(Image.open(FIX/"calibrated_shelf.jpg"),3,8,CATALOG,client=c)
        self.assertEqual(len(seen),1)
    def test_advice_never_changes_observation_and_incomplete_abstains(self):
        a=[{"row":1,"col":1,"observation":"unknown","observed":None}]
        ranking=[{"row":1,"col":1,"ranked":[{"sku":"A","similarity":.9},{"sku":"B","similarity":.6}]}]
        self.assertEqual(vb.advisory_details(a,ranking,{"gallery_complete":True})[0]["suggested_sku"],"A")
        self.assertIsNone(vb.advisory_details(a,ranking,{"gallery_complete":False})[0]["suggested_sku"])
        self.assertEqual(a[0]["observation"],"unknown");self.assertIsNone(a[0]["observed"])
        a[0]["observation"]="visible";self.assertIsNone(vb.advisory_details(a,ranking,{"gallery_complete":True})[0]["suggested_sku"])
    def test_model_candidate_weak_and_empty_remain_unknown_in_host(self):
        raw=[{"row":1,"col":1,"observation":"empty","score":1.0},{"row":1,"col":2,"observation":"visible","observed":CATALOG[0]["sku"],"score":.3}]
        out=normalize_observations(raw,PLAN_ROWS,CATALOG,"dify_budget",LAYOUT)
        self.assertEqual([x["observation"] for x in out[:2]],["unknown","unknown"])
        self.assertTrue(all(not x["reviewed"] for x in out))
    def test_api_consent_no_call(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{**CFG,"STORELENS_DATA_DIR":d}),patch("storelens.app.vision_budget.analyze") as mock,TestClient(app) as c:
            r=c.post("/api/inspections/upload",data={"mode":"dify_budget","store_id":DEMO_STORE["id"]},files={"file":("x.jpg",b"x","image/jpeg")})
            self.assertEqual(r.status_code,400);mock.assert_not_called()
    def test_api_budget_mode_no_bulk_or_finalize(self):
        def mocked(image,rows,products,layout,gallery):
            return [{"row":1,"col":1,"observation":"visible","observed":rows[0][0],"score":.9}],{"kind":"mock","workflow_calls":1,"total_tokens":12}
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{**CFG,"STORELENS_DATA_DIR":d}),patch("storelens.app.vision_budget.analyze",side_effect=mocked),TestClient(app) as c:
            with open(FIX/"calibrated_shelf.jpg","rb") as f:
                res=c.post("/api/inspections/upload",data={"mode":"dify_budget","store_id":DEMO_STORE["id"],"consent":"true"},files={"file":("x.jpg",f,"image/jpeg")})
            self.assertEqual(res.status_code,200,res.text[:400]);a=res.json();self.assertEqual(a["provider"],"dify_budget");self.assertEqual(a["metrics"]["reviewed"],0)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/approve-matches").status_code,409)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/finalize").status_code,409)
    def test_cloud_workflow_only_visual_prompt_changed(self):
        import yaml
        from pathlib import Path
        root=Path(__file__).resolve().parents[1]/"workflow"
        a=yaml.safe_load((root/"StoreLens_V2.2_Unified.yaml").read_text());b=yaml.safe_load((root/"StoreLens_V2.3_Unified.yaml").read_text())
        na=a["workflow"]["graph"]["nodes"];nb=b["workflow"]["graph"]["nodes"]
        changes=[(x,y) for x,y in zip(na,nb) if x!=y];self.assertEqual(len(changes),1)
        x,y=changes[0];self.assertIn("多模态",x["data"]["title"])
        self.assertTrue(y["data"]["prompt_template"][0]["text"].endswith(x["data"]["prompt_template"][0]["text"]))
        y["data"]["prompt_template"]=x["data"]["prompt_template"];self.assertEqual(a,b)
    def test_local_gallery_no_network_and_no_auto_observations(self):
        with patch("storelens.vision_budget.request") as remote:
            gallery={p["sku"]:[Image.open(FIX/(p["sku"]+".jpg")).convert("RGB")] for p in CATALOG}
            result,meta=vb.analyze_local(Image.open(FIX/"calibrated_shelf.jpg"),PLAN_ROWS,CATALOG,LAYOUT,gallery)
            remote.assert_not_called()
            self.assertEqual(meta["workflow_calls"],0);self.assertEqual(meta["total_tokens"],0)
            self.assertTrue(all(a["observation"]=="unknown" for a in result))
            self.assertTrue(any(d["suggested_sku"] for d in meta["reference_details"]))
    def test_local_mode_no_remote_consent_and_no_autofinalize(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{**CFG,"STORELENS_DATA_DIR":d}),patch("storelens.vision_budget.request") as remote,TestClient(app) as c:
            with open(FIX/"calibrated_shelf.jpg","rb") as f:
                res=c.post("/api/inspections/upload",data={"mode":"local_reference","store_id":DEMO_STORE["id"]},files={"file":("x.jpg",f,"image/jpeg")})
            self.assertEqual(res.status_code,200,res.text[:400]);a=res.json();self.assertEqual(a["provider"],"local_reference")
            remote.assert_not_called();self.assertEqual(a["meta"]["workflow_calls"],0);self.assertEqual(a["metrics"]["reviewed"],0)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/approve-matches").status_code,409)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/finalize").status_code,409)
