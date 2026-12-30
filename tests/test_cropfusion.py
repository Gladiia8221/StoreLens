import unittest,os,tempfile,json,re,io
from unittest.mock import patch
from PIL import Image,ImageDraw
from fastapi.testclient import TestClient
import httpx
from storelens import cropfusion as cf,dify
from storelens.app import app,FIX
from storelens.engine import CATALOG,LAYOUT,DEMO_STORE,PLAN_ROWS
def candidate(obs,sku=None,score=.95,r=1,c=1):
    return dict(row=r,col=c,observation=obs,observed=sku,score=score)
def evidence(**kw):
    return {"row":1,"col":1,"ocr_ok":True,"brands":[],"skus":[],"empty_support":False,**kw}
class CropTests(unittest.TestCase):
    def check(self,raw,ev,obs,gate):
        result=cf.fuse(raw,ev,1,1,CATALOG)[0]
        self.assertEqual(result["observation"],obs)
        self.assertEqual(result["gate"],gate)
        if obs!="visible":self.assertIsNone(result["observed"])
    def test_grid_geometry_and_contact_sheet(self):
        im=Image.new("RGB",(400,200),"red");ImageDraw.Draw(im).rectangle((200,0,399,199),fill="blue")
        full=dict(left=0,top=0,right=1,bottom=1)
        self.assertEqual(cf.crop_slot(im,1,1,1,2,full).getpixel((20,20)),(255,0,0))
        self.assertEqual(cf.crop_slot(im,1,2,1,2,full).getpixel((20,20)),(0,0,255))
        sheet=cf.contact_sheet(im,1,2,full)
        self.assertEqual(sheet.size,(540,300));self.assertEqual(sheet.getpixel((135,150)),(255,0,0));self.assertEqual(sheet.getpixel((405,150)),(0,0,255))
        with self.assertRaises(ValueError):cf.contact_sheet(im,0,2,full)
    def test_unknown_never_promoted(self):
        self.check([candidate("unknown","MINTA-330")],[evidence(skus=["MINTA-330"])],"unknown","model_unknown")
    def test_empty_requires_support(self):
        self.check([candidate("empty")],[evidence()],"unknown","empty_evidence_insufficient")
        self.check([candidate("empty")],[evidence(empty_support=True)],"empty","pass")
        self.check([candidate("empty")],[],"unknown","empty_evidence_insufficient")
    def test_visible_conflicts(self):
        self.check([candidate("visible","MINTA-330")],[evidence(brands=["Nova"])],"unknown","ocr_brand_conflict")
        self.check([candidate("visible","MINTA-330")],[evidence(skus=["NOVA-330"])],"unknown","ocr_sku_conflict")
        self.check([candidate("visible","MINTA-330")],[evidence(empty_support=True)],"unknown","appearance_empty_conflict")
        self.check([candidate("visible","MINTA-330")],[evidence(skus=["MINTA-330"])],"visible","pass")
    def test_invalid_duplicate_and_low_confidence(self):
        self.check([candidate("visible","INVALID")],[],"unknown","outside_catalog")
        self.check([candidate("visible","MINTA-330",.3)],[],"unknown","invalid_candidate")
        self.check([candidate("visible","MINTA-330"),candidate("visible","NOVA-330")],[],"unknown","invalid_candidate")
        self.check([candidate("visible","MINTA-330",r=2)],[],"unknown","invalid_candidate")
    def test_missing_ocr_does_not_confirm_dark(self):
        im=Image.new("RGB",(300,200),"black")
        ev,stats=cf.local_evidence(im,1,1,CATALOG,LAYOUT,read_ocr=False)
        self.assertFalse(stats["ocr_available"]);self.assertFalse(ev[0]["empty_support"])
    def test_captured_evidence_dark_product(self):
        data=json.loads((FIX.parent/"benchmark/crop/controlled_evidence.json").read_text())
        by={(e["row"],e["col"]):e for e in data["evidence"]}
        self.assertTrue(by[(1,2)]["empty_support"]);self.assertTrue(by[(2,3)]["empty_support"])
        self.assertFalse(by[(2,2)]["empty_support"]);self.assertIn("NOVA",by[(2,2)]["ocr_text"])
    def test_adapter_contact_payload_and_gate(self):
        img=Image.new("RGB",(500,300),"red")
        def handler(req):
            if req.url.path.endswith("/upload"):
                self.assertIn(b"image/jpeg",req.content)
                jpeg=re.search(rb"\xff\xd8[\s\S]*?\xff\xd9",req.content).group()
                self.assertEqual(Image.open(io.BytesIO(jpeg)).size,(540,300))
                return httpx.Response(201,json={"id":"fake"})
            inputs=json.loads(req.content)["inputs"];self.assertEqual(inputs["grid"],"1x2")
            self.assertNotIn("expected",inputs);self.assertNotIn("plan",inputs)
            return httpx.Response(200,json={"data":{"status":"succeeded","outputs":{"result_json":json.dumps({"observations":[candidate("empty"),candidate("visible","MINTA-330",c=2)]})}}})
        with patch.dict(os.environ,{"STORELENS_DIFY_BASE":"https://example.test/v1","STORELENS_DIFY_KEY":"test"}),patch.object(cf,"local_evidence",return_value=([evidence(),evidence(col=2)],{"ocr_available":True})),httpx.Client(transport=httpx.MockTransport(handler)) as c:
            raw,meta=dify.analyze(img,[["NOVA-330","MINTA-330"]],CATALOG,LAYOUT,c,input_mode="contact")
            self.assertEqual(meta["input_mode"],"contact");self.assertEqual(raw[0]["observation"],"unknown");self.assertEqual(raw[1]["observation"],"visible")
            self.assertEqual(meta["pre_fusion_observations"][0]["observation"],"empty")
    def test_replay_api_review_guard(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"STORELENS_DATA_DIR":tmp}),TestClient(app) as c:
            for kind in ("clearcase","controlled"):
                r=c.post("/api/inspections/demo/crop-"+kind);self.assertEqual(r.status_code,200)
                a=r.json();self.assertEqual(a["provider"],"dify_fused_replay");self.assertEqual(len(a["slots"]),12)
                root="/api/inspections/"+a["id"]
                self.assertEqual(c.post(root+"/approve-matches").status_code,409)
                self.assertEqual(c.post(root+"/finalize").status_code,409)
            self.assertEqual(c.get("/api/evaluation").json()["crop"]["aggregate"][2]["correct"],22)
    def test_upload_consent_and_no_credentials(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"STORELENS_DATA_DIR":tmp,"STORELENS_DIFY_BASE":"","STORELENS_DIFY_KEY":""}),TestClient(app) as c:
            for consent,status in (("false",400),("true",503)):
                with open(FIX/"calibrated_shelf.jpg","rb") as f:
                    r=c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify_crop","consent":consent},files={"file":("x.jpg",f,"image/jpeg")})
                    self.assertEqual(r.status_code,status)
            self.assertEqual(len(c.get("/api/bootstrap").json()["audits"]),1)
