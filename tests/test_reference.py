import unittest,os,tempfile,json
from unittest.mock import patch
from pathlib import Path
from PIL import Image,ImageDraw
from fastapi.testclient import TestClient
from storelens import reference as rf,advisor,layout
from storelens.app import app,FIX
from storelens.engine import CATALOG,DEMO_STORE
ROOT=FIX.parent
CASE=json.loads((ROOT/"benchmark/reference/variant_photo_manifest.json").read_text())
PRODUCTS=CASE["catalog"];SKUS=["NOVA-330","NOVA-ENERGY-330"]
def obs(sku=None,kind="visible"):
    return [{"row":1,"col":1,"observation":kind,"observed":sku,"score":.99,"reason":"model"}]
def ev(text="NOVA CLASSIC",brand=True,ok=True):
    return [{"row":1,"col":1,"ocr_text":text,"brands":["Nova"] if brand else [],"ocr_ok":ok}]
def ranks(first="NOVA-330",second="NOVA-ENERGY-330",scores=(.91,.78)):
    return [{"row":1,"col":1,"ranked":[{"sku":first,"similarity":scores[0]},{"sku":second,"similarity":scores[1]}]}]
class ReferenceTests(unittest.TestCase):
    def ref(self,raw,ranking=None,evidence=None,refs=None,policy="advisory"):
        return rf.refine(raw,ranking or ranks(),evidence or ev(),PRODUCTS,SKUS if refs is None else refs,policy=policy)
    def test_no_unknown_upgrade(self):
        r,d=self.ref(obs(None,"unknown"))
        self.assertEqual(r[0]["observation"],"unknown");self.assertIsNone(r[0]["observed"])
        self.assertEqual(d[0]["decision"],"suggest_for_human");self.assertEqual(d[0]["suggested_sku"],"NOVA-330")
    def test_corrected_candidate_requires_two_signals(self):
        r,d=self.ref(obs("NOVA-ENERGY-330"))
        self.assertEqual(r[0]["observed"],"NOVA-330");self.assertEqual(d[0]["decision"],"corrected_candidate")
        r,d=self.ref(obs("NOVA-ENERGY-330"),evidence=ev("NOVA ENERGY"))
        self.assertEqual(r[0]["observation"],"unknown")
    def test_no_brand_no_suggestion(self):
        r,d=self.ref(obs(None,"unknown"),evidence=ev("CLASSIC",False))
        self.assertIsNone(d[0]["suggested_sku"]);self.assertEqual(r[0]["observation"],"unknown")
    def test_incomplete_gallery_no_confirmation(self):
        r,d=self.ref(obs("NOVA-330"),refs=["NOVA-330"])
        self.assertEqual(d[0]["decision"],"unverified_review_only");self.assertIsNone(d[0]["suggested_sku"])
        strict,_=self.ref(obs("NOVA-330"),refs=["NOVA-330"],policy="strict")
        self.assertEqual(strict[0]["observation"],"unknown")
    def test_weak_margin_advisory_strict(self):
        rr=ranks(scores=(.87,.85));r,d=self.ref(obs("NOVA-330"),rr)
        self.assertEqual(r[0]["observed"],"NOVA-330");self.assertEqual(d[0]["decision"],"unverified_review_only")
        strict,_=self.ref(obs("NOVA-330"),rr,policy="strict");self.assertEqual(strict[0]["observation"],"unknown")
    def test_empty_never_upgraded(self):
        r,d=self.ref(obs(None,"empty"));self.assertEqual(r[0]["observation"],"empty");self.assertIsNone(d[0]["suggested_sku"])
    def test_conflicting_markers(self):
        self.assertIsNone(rf.explicit_variant("NOVA CLASSIC ENERGY","nova",PRODUCTS,True))
        self.assertIsNone(rf.explicit_variant("NOVA CLASSICS","nova",PRODUCTS,True))
    def test_gray_crop_abstains(self):
        self.assertIsNone(rf.descriptor(Image.new("RGB",(200,300),"gray")))
    def test_replay_evaluation(self):
        from benchmark.evaluate_reference import evaluate
        r=evaluate();self.assertEqual(r["rank_variant"],{"total":9,"correct":9});self.assertEqual(r["suggestions"],{"count":3,"correct":3,"unknown_known_variant":4})
        self.assertEqual([x["correct"] for x in r["aggregate"]],[19,14,19])
class LayoutTests(unittest.TestCase):
    def test_uniform_abstains(self):
        r=layout.suggest(Image.new("RGB",(800,600),"gray"),3,4,{"left":.05,"right":.95,"top":.05,"bottom":.95})
        self.assertEqual(r["axes"]["x"]["status"],"weak_seams")
        self.assertEqual(r["layout"]["left"],.05)
    def test_regular_seams_suggestion(self):
        # crisp equal interior dividers, independently known synthetic geometry
        im=Image.new("L",(1000,600),150);d=ImageDraw.Draw(im)
        for x in (280,510,740):d.rectangle((x,0,x+4,599),fill=20)
        r=layout.suggest(im,2,4,{"left":.04,"right":.96,"top":.04,"bottom":.96})
        self.assertEqual(r["axes"]["x"]["status"],"suggested");self.assertEqual(r["axes"]["y"]["status"],"insufficient_internal_seams")
        self.assertAlmostEqual(r["layout"]["left"],.05,delta=.01)
class Api14(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,{"STORELENS_DATA_DIR":self.tmp.name,"STORELENS_DIFY_KEY":"","STORELENS_DIFY_BASE":""});self.env.start()
        self.c=TestClient(app).__enter__()
    def tearDown(self):
        self.c.__exit__(None,None,None);self.env.stop();self.tmp.cleanup()
    def test_seed_gallery_and_append(self):
        catalog=self.c.get("/api/bootstrap").json()["catalog"]
        p=next(p for p in catalog if p["sku"]=="NOVA-330");self.assertEqual(len(p["references"]),2)
        for i in range(2):
            with open(FIX/"v14/refs/NOVA-330-1.jpg","rb") as f:
                r=self.c.post("/api/catalog/NOVA-330/reference",data={"append":"true"},files={"file":("a.jpg",f,"image/jpeg")})
                self.assertEqual(r.status_code,200);self.assertEqual(len(r.json()["references"]),i+3)
        with open(FIX/"v14/refs/NOVA-330-1.jpg","rb") as f:
            self.assertEqual(self.c.post("/api/catalog/NOVA-330/reference",data={"append":"true"},files={"file":("a.jpg",f,"image/jpeg")}).status_code,400)
    def test_reference_replay_and_suggestion_review(self):
        a=self.c.post("/api/inspections/demo/reference-photo").json();uri="/api/inspections/"+a["id"]
        self.assertEqual(a["provider"],"dify_reference_replay");self.assertEqual(self.c.post(uri+"/approve-matches").status_code,409)
        d=next(x for x in a["meta"]["reference_details"] if x["decision"]=="suggest_for_human")
        slot=next(x for x in a["slots"] if x["row"]==d["row"] and x["col"]==d["col"]);self.assertEqual(slot["observation"],"unknown")
        self.assertEqual(self.c.get("/api/bootstrap").json()["tasks"],[])
        rec=self.c.get(uri+"/recommendations").json();self.assertEqual(rec["reviewed"],0);self.assertFalse(any(x["type"]=="restock_check" for x in rec["recommendations"]))
        a=self.c.patch(uri+"/slots/"+slot["id"],json={"observation":"visible","sku":d["suggested_sku"],"note":"人工观察确认"}).json()
        self.assertEqual(a["metrics"]["reviewed"],1);self.assertEqual(self.c.post(uri+"/finalize").status_code,409)
    def test_analytics_excludes_unreviewed_and_deduplicates(self):
        rec=self.c.get("/api/analytics").json();self.assertEqual(rec["confirmed_stores"],0);self.assertIsNone(rec["compliance"])
        for i in range(2):
            a=self.c.post("/api/inspections/demo/photo").json();u="/api/inspections/"+a["id"]
            a=self.c.post(u+"/approve-matches").json()
            for s in a["slots"]:
                if not s["reviewed"]:self.c.patch(u+"/slots/"+s["id"],json={"observation":s["observation"],"sku":s["observed"]})
            self.assertEqual(self.c.post(u+"/finalize").status_code,200)
        r=self.c.get("/api/analytics").json();self.assertEqual(r["confirmed_audits"],2);self.assertEqual(r["confirmed_stores"],1);self.assertEqual(r["total_slots"],24)
        self.assertEqual(r["gaps"],2)
    def test_layout_endpoint_read_only(self):
        with open(FIX/"v14/variant_shelf.png","rb") as f:
            resp=self.c.post("/api/layout/suggest",data={"store_id":"demo-reference-01"},files={"file":("s.png",f,"image/png")})
            self.assertEqual(resp.status_code,200);self.assertIn("axes",resp.json())
        self.assertEqual(len(self.c.get("/api/bootstrap").json()["audits"]),1)
    def test_consent_and_missing_key(self):
        for consent,status in (("false",400),("true",503)):
            with open(FIX/"v14/variant_controlled.jpg","rb") as f:
                r=self.c.post("/api/inspections/upload",data={"mode":"dify_reference","store_id":"demo-reference-01","consent":consent},files={"file":("s.jpg",f,"image/jpeg")})
                self.assertEqual(r.status_code,status)
    def test_reference_live_path_mocked(self):
        raw=json.loads((ROOT/"benchmark/reference/variant_photo_advisory.json").read_text())
        prior=raw["pre_reference_observations"]
        with patch("storelens.dify.analyze",return_value=(prior,{"local_evidence":raw["local_evidence"]})) as adapter:
            with open(FIX/"v14/variant_shelf.png","rb") as f:
                result=self.c.post("/api/inspections/upload",data={"mode":"dify_reference","store_id":"demo-reference-01","consent":"true","left":.005,"right":.995,"top":.06,"bottom":.94},files={"file":("s.png",f,"image/png")})
                self.assertEqual(result.status_code,200);a=result.json()
                self.assertEqual(a["provider"],"dify_reference");self.assertEqual(a["meta"]["reference_stats"]["reference_images"],8)
                # 4 NOVA views + 4 other legacy single-SKU reference photos.
                self.assertEqual(adapter.call_args.kwargs["input_mode"],"contact")
                self.assertEqual(self.c.post("/api/inspections/"+a["id"]+"/approve-matches").status_code,409)
