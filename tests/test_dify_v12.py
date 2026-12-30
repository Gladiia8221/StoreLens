import unittest,json,tempfile,os
from unittest.mock import patch
from fastapi.testclient import TestClient
from storelens.app import app,ROOT
from storelens.engine import normalize_observations,CATALOG,M
from workflow.validator import main
class DifyV12Test(unittest.TestCase):
    def test_code_validation(self):
        raw={"observations":[{"row":1,"col":1,"observation":"visible","observed":"NOVA","score":1,"reason":"brand only"},
            {"row":1,"col":2,"observation":"empty","observed":None,"score":0.1,"reason":"uncertain"},
            {"row":1,"col":3,"observation":"visible","observed":M,"score":1},
            {"row":1,"col":3,"observation":"empty","score":1},
            {"row":9,"col":1,"observation":"empty","score":1}]}
        o=json.loads(main(raw,json.dumps(CATALOG),"1x4")["result_json"])
        self.assertEqual([x["observation"] for x in o["observations"]],["unknown"]*4)
        self.assertEqual(o["validation_summary"]["duplicate_cells"],1)
        self.assertEqual(o["validation_summary"]["missing_cells"],1)
        self.assertEqual(o["validation_summary"]["discarded_out_of_grid"],1)
    def test_rule_nonempty_low_score(self):
        raw=[{"row":1,"col":1,"observation":"empty","score":.1}]
        self.assertEqual(normalize_observations(raw,[[M]],CATALOG,"dify_api")[0]["observation"],"unknown")
    def test_replay_and_gate(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"STORELENS_DATA_DIR":tmp}),TestClient(app) as c:
            a=c.post("/api/inspections/demo/dify-warm").json()
            self.assertEqual(a["provider"],"dify_replay");self.assertEqual(len(a["slots"]),12)
            self.assertEqual(a["metrics"]["reviewed"],0)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/approve-matches").status_code,409)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/finalize").status_code,409)
            for s in a["slots"]:
                self.assertEqual(c.patch(f"/api/inspections/{a['id']}/slots/{s['id']}",json={"observation":s["observation"],"sku":s["observed"],"note":"测试用逐格确认非实地结论"}).status_code,200)
            self.assertEqual(c.post(f"/api/inspections/{a['id']}/finalize").status_code,200)
            r=c.get("/api/evaluation").json()["dify"]
            self.assertEqual(r["aggregate"][1]["correct"],12)
    def test_export_matches_validator(self):
        import yaml
        p=yaml.safe_load((ROOT/"workflow"/"app.yaml").read_text())
        code=next(n["data"]["code"] for n in p["workflow"]["graph"]["nodes"] if n["data"]["type"]=="code")
        self.assertEqual(code.strip(),(ROOT/"workflow"/"validator.py").read_text().strip())
        self.assertEqual(p["workflow"]["environment_variables"],[])
