"""V2.2 regression: one secret, mutually exclusive phases, fail-closed, human review."""
import json,os,tempfile,unittest
from unittest.mock import patch
from PIL import Image
import httpx
from fastapi.testclient import TestClient
from storelens import gateway,dify,decision
from storelens.app import app,FIX
from storelens.engine import CATALOG,PLAN_ROWS,LAYOUT,DEMO_STORE,ACTUAL_ROWS

CFG={"STORELENS_UNIFIED_DIFY_BASE":"https://example.test/v1","STORELENS_UNIFIED_DIFY_KEY":"synthetic-only"}
def run_resp(outputs):return httpx.Response(200,json={"workflow_run_id":"mock","data":{"status":"succeeded","total_tokens":31,"outputs":outputs}})
class UnifiedTest(unittest.TestCase):
    def test_unified_binding_shared_and_no_public_secret(self):
        with patch.dict(os.environ,CFG):
            self.assertEqual(dify.config(),decision.config())
            status=gateway.public_status()
            self.assertEqual(status["binding"],"unified")
            self.assertTrue(status["vision_configured"] and status["decision_configured"])
            self.assertNotIn("synthetic-only",json.dumps(status))
    def test_partial_not_fall_back(self):
        with patch.dict(os.environ,{**CFG,"STORELENS_UNIFIED_DIFY_KEY":"","STORELENS_DIFY_BASE":"https://example.test/v1","STORELENS_DIFY_KEY":"legacy"}):
            self.assertFalse(dify.config()["configured"])
    def test_vision_excludes_plan_and_downgrades_empty(self):
        seen=[]
        def handler(req):
            seen.append(req)
            self.assertEqual(req.headers["Authorization"],"Bearer synthetic-only")
            if req.url.path.endswith("/upload"):
                self.assertIn(b"image/jpeg",req.content)
                return httpx.Response(201,json={"id":"file1"})
            body=json.loads(req.content)
            self.assertEqual(body["inputs"]["packet"],"")
            self.assertNotIn("expected",body["inputs"])
            self.assertEqual(body["inputs"]["grid"],"3x8")
            return run_resp({"result_json":{"observations":[{"row":1,"col":1,"observation":"empty","observed":None,"score":.99}]}})
        with patch.dict(os.environ,CFG),httpx.Client(transport=httpx.MockTransport(handler)) as client:
            raw,meta=dify.analyze(Image.open(FIX/"calibrated_shelf.jpg"),PLAN_ROWS,CATALOG,LAYOUT,client)
            self.assertEqual(raw[0]["observation"],"unknown")
            self.assertEqual(meta["host_empty_candidates"],1)
            self.assertEqual(len(seen),2)
            self.assertIsNone(meta["cost_usd"])
    def test_decision_no_file_and_strict_unique_select(self):
        phases=[]
        def handler(req):
            body=json.loads(req.content);p=json.loads(body["inputs"]["packet"]);phases.append(p["phase"])
            self.assertEqual(body["inputs"]["catalog_json"],"")
            self.assertNotIn("shelf_image",body["inputs"])
            v={"action":"call","calls":[decision.call("business_digest")],"selected_ids":[]} if p["phase"]=="plan" else {"action":"answer","calls":[],"selected_ids":["E01"]}
            return run_resp({"decision" if p["phase"]=="plan" else "decision_selection":v})
        with patch.dict(os.environ,CFG),httpx.Client(transport=httpx.MockTransport(handler)) as c:
            r=decision.run("生成今日经营日报",decision.demo_snapshot(),mode="dify",decider=lambda p:decision.dify_decide(p,c))
        self.assertEqual(phases,["plan","select"]);self.assertEqual(r["status"],"answer")
        self.assertEqual(r["metrics"]["open_orders"],5)
        self.assertEqual([m["phase"] for m in r["model_meta"]],phases)
    def test_cross_branch_rejected(self):
        v={"action":"answer","calls":[],"selected_ids":[]}
        for outs in ({"decision":v},{"decision_selection":v,"result_json":{"observations":[]}},{"status":"invalid_input","error":"invalid"}):
            with patch.dict(os.environ,CFG),httpx.Client(transport=httpx.MockTransport(lambda req:run_resp(outs))) as c:
                with self.assertRaises(ValueError):decision.dify_decide({"phase":"select"},c)
    def test_host_vision_review_and_closed_loop(self):
        # Fault injection at remote HTTP adapter boundary, NOT live inference.
        def mock(image,rows,products,layout,**kwargs):
            return [{"row":i,"col":j,"observation":"unknown" if v=="UNKNOWN" or v is None else "visible","observed":v if v!="UNKNOWN" else None,"score":.95} for i,row in enumerate(ACTUAL_ROWS,1) for j,v in enumerate(row,1)], {"kind":"mock transport","total_tokens":0}
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{**CFG,"STORELENS_DATA_DIR":td}),patch("storelens.app.dify.analyze",side_effect=mock),TestClient(app) as c:
            self.assertTrue(c.get("/api/integration/status").json()["vision_configured"])
            with (FIX/"calibrated_shelf.jpg").open("rb") as f:
                r=c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify","consent":"true"},files={"file":("fixture.jpg",f,"image/jpeg")})
            self.assertEqual(r.status_code,200);a=r.json();aid=a["id"]
            self.assertEqual(a["metrics"]["reviewed"],0)
            self.assertEqual(c.post(f"/api/inspections/{aid}/finalize").status_code,409)
            self.assertEqual(c.post(f"/api/inspections/{aid}/approve-matches").status_code,409)
            for slot in a["slots"]:
                v=ACTUAL_ROWS[slot["row"]-1][slot["col"]-1]
                obs="empty" if v is None else "unknown" if v=="UNKNOWN" else "visible"
                self.assertEqual(c.patch(f"/api/inspections/{aid}/slots/{slot['id']}",json={"observation":obs,"sku":v if obs=="visible" else None,"note":"合成场景标注"}).status_code,200)
            self.assertEqual(c.post(f"/api/inspections/{aid}/finalize").status_code,200)
            tasks=[t for t in c.get("/api/bootstrap").json()["tasks"] if t["audit_id"]==aid]
            self.assertGreater(len(tasks),0)
            self.assertEqual(c.patch(f"/api/tasks/{tasks[0]['id']}",json={"status":"已完成"}).status_code,200)
    def test_unauthorized_upload_no_call(self):
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{**CFG,"STORELENS_DATA_DIR":td}),patch("storelens.app.dify.analyze") as mock,TestClient(app) as c:
            r=c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify"},files={"file":("f.jpg",b"x","image/jpeg")})
            self.assertEqual(r.status_code,400);mock.assert_not_called()
