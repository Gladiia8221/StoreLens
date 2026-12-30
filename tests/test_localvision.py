import unittest,os,tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image
from storelens.app import app,FIX
from storelens.eval_cases import cases
from storelens.localvision import analyze_local,ocr_available

class LocalTests(unittest.TestCase):
    def run_case(self,case,method="color",closed=True):
        c=cases()[case]
        return analyze_local(Image.open(FIX/c["file"]),c["rows"],c["products"],c["layout"],method,closed)
    def test_controlled_color(self):
        slots,meta=self.run_case("controlled")
        self.assertEqual(meta["provider"],"local_color")
        self.assertEqual(sum(x["observation"]=="visible" for x in slots),21)
        self.assertEqual(sum(x["observation"]=="empty" for x in slots),2)
        self.assertTrue(all("色相" in x["evidence"] for x in slots))
    def test_same_brand_variants_not_inferred_from_plan(self):
        slots,meta=self.run_case("multi")
        self.assertEqual(sum(x["observation"]=="visible" for x in slots),0)
        self.assertEqual(sum(bool(x["brand_hint"]) for x in slots),22)
    def test_open_catalog_no_assumed_sku(self):
        slots,meta=self.run_case("controlled",closed=False)
        self.assertEqual(sum(x["observation"]=="visible" for x in slots),0)
    def test_no_ocr_fallback(self):
        with patch("storelens.localvision.shutil.which",return_value=None):
            slots,meta=self.run_case("controlled","hybrid")
            self.assertEqual(meta["provider"],"local_color")
            self.assertEqual(meta["ocr_cells"],0)
            self.assertIn("OCR 未运行",meta["warning"])
    @unittest.skipUnless(ocr_available(),"Tesseract executable unavailable")
    def test_actual_ocr(self):
        slots,meta=self.run_case("cool","hybrid")
        self.assertGreater(meta["ocr_cells"],0)
        self.assertTrue(any("NOVA" in x["ocr_text"] for x in slots))
        self.assertEqual(slots[9]["observation"],"unknown") # AURA on lower row
    def test_api_evaluation_demo_upload_and_gate(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"STORELENS_DATA_DIR":tmp}):
            with TestClient(app) as c:
                report=c.get("/api/evaluation")
                self.assertEqual(report.status_code,200)
                self.assertEqual(report.json()["aggregate"][2]["slots"],48)
                r=c.post("/api/inspections/demo/vision-warm");self.assertEqual(r.status_code,200,r.text)
                audit=r.json();self.assertIn(audit["provider"],["local_color","local_hybrid"])
                self.assertEqual(len(audit["slots"]),12)
                self.assertEqual(c.post("/api/inspections/"+audit["id"]+"/finalize").status_code,409)
                with open(FIX/"calibrated_shelf.jpg","rb") as f:
                    upload=c.post("/api/inspections/upload",data={"store_id":"demo-hz-01","mode":"local"},files={"file":("test.jpg",f,"image/jpeg")})
                self.assertEqual(upload.status_code,200,upload.text)
                a=upload.json();self.assertFalse(a["meta"]["closed_scope"])
                self.assertEqual(a["metrics"]["observed"],0)
                self.assertEqual(len(c.get("/api/bootstrap").json()["tasks"]),0)
