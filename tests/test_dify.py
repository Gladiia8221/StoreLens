import json,os,tempfile,unittest
from unittest.mock import patch
import httpx
from PIL import Image
from fastapi.testclient import TestClient
from storelens import dify
from storelens.app import app,FIX
from storelens.engine import *
class DifyTests(unittest.TestCase):
    def test_protocol(self):
        seen={}
        def handler(req):
            self.assertEqual(req.headers["Authorization"],"Bearer test-key")
            if req.url.path.endswith("/files/upload"):
                self.assertIn(b"image/jpeg",req.content);self.assertIn(b"storelens-",req.content)
                import re
                seen["user"]=re.search(rb'name="user"\r\n\r\n([^\r]+)',req.content).group(1).decode()
                return httpx.Response(201,json={"id":"fake-file"})
            p=json.loads(req.content);self.assertEqual(p["user"],seen["user"])
            self.assertEqual(p["inputs"]["shelf_image"]["upload_file_id"],"fake-file")
            self.assertEqual(p["inputs"]["grid"],"3x8")
            self.assertEqual(p["response_mode"],"blocking")
            self.assertNotIn("expected",p["inputs"])
            return httpx.Response(200,json={"workflow_run_id":"fake-run","data":{"status":"succeeded","total_tokens":100,"outputs":{"result_json":json.dumps({"observations":[{"row":1,"col":1,"observation":"visible","observed":"MINTA-330","score":.9}]})}}})
        with patch.dict(os.environ,{"STORELENS_DIFY_BASE":"https://example.test/v1","STORELENS_DIFY_KEY":"test-key"}),httpx.Client(transport=httpx.MockTransport(handler)) as client:
            raw,meta=dify.analyze(Image.open(FIX/"calibrated_shelf.jpg"),PLAN_ROWS,CATALOG,LAYOUT,client)
            self.assertEqual(raw[0]["observed"],"MINTA-330");self.assertEqual(meta["total_tokens"],100)
    def test_failed_workflow(self):
        def handler(req):
            return httpx.Response(201,json={"id":"fake-file"}) if req.url.path.endswith("/upload") else httpx.Response(200,json={"data":{"status":"failed","outputs":{}}})
        with patch.dict(os.environ,{"STORELENS_DIFY_BASE":"https://example.test/v1","STORELENS_DIFY_KEY":"test-key"}),httpx.Client(transport=httpx.MockTransport(handler)) as client:
            with self.assertRaisesRegex(ValueError,"未成功"):dify.analyze(Image.open(FIX/"calibrated_shelf.jpg"),PLAN_ROWS,CATALOG,LAYOUT,client)
    def test_dify_gate(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"STORELENS_DATA_DIR":tmp,"STORELENS_DIFY_KEY":"","STORELENS_DIFY_BASE":""}),TestClient(app) as c:
            for consent,want in [("false",400),("true",503)]:
                with open(FIX/"calibrated_shelf.jpg","rb") as f:
                    r=c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify","consent":consent},files={"file":("x.jpg",f,"image/jpeg")})
                    self.assertEqual(r.status_code,want)
            self.assertEqual(len(c.get("/api/bootstrap").json()["audits"]),1)
    def test_dify_low_score_rejected(self):
        raw=[{"row":1,"col":1,"observed":"MINTA-330","observation":"visible","score":.2}]
        self.assertEqual(normalize_observations(raw,PLAN_ROWS,CATALOG,"dify_api",LAYOUT)[0]["observation"],"unknown")
