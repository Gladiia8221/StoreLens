import copy,json,tempfile,unittest
from pathlib import Path
from benchmark.evaluate_decision_live import run,read_cases,console_packet,console_selection,CASE_HASH
from storelens import decision

class LiveEvaluation(unittest.TestCase):
    def test_challenge_regression(self):
        r=run("baseline")
        self.assertEqual((r["system_passed"],r["evaluated_cases"],r["actual_external_calls"]),(24,24,0))
        self.assertEqual((r["raw_plan"]["tested"],r["raw_selection"]["tested"],r["host_guard"]["passed"]),(0,0,9))
        self.assertEqual(r["case_set_sha256"],CASE_HASH)
    def test_call_budget_and_attempt_count(self):
        def mock(p):
            return ({"action":"call","calls":[decision.call("business_digest")],"selected_ids":[]} if p["phase"]=="plan" else {"action":"answer","calls":[],"selected_ids":[p["evidence"][0]["id"]]}),{"tokens":12}
        r=run("protocol_simulation",read_cases(["B01","B02","B15"]),mock,2)
        self.assertEqual(r["model_attempts"],2)
        self.assertEqual(r["actual_external_calls"],0)
        self.assertEqual(r["skipped"],1)
        self.assertEqual(r["provider_reported_total_tokens"],24)
        self.assertEqual(r["host_guard"]["passed"],1)
    def test_model_selection_raw_vs_final(self):
        def mock(p):
            return ({"action":"call","calls":[decision.call("business_digest")],"selected_ids":[]} if p["phase"]=="plan" else {"action":"answer","calls":[],"selected_ids":["E999"]}),{"tokens":None}
        r=run("protocol_simulation",read_cases(["B01"]),mock,2)
        self.assertEqual(r["system_passed"],1)
        self.assertEqual(r["raw_plan"],{"passed":1,"tested":1})
        self.assertEqual(r["raw_selection"],{"passed":0,"tested":1})
        self.assertIsNone(r["provider_reported_total_tokens"])
        self.assertIsNone(r["provider_cost"])
    def test_error_sanitization(self):
        def mock(p):raise RuntimeError("secret-do-not-persist"+"A"*40)
        r=run("protocol_simulation",read_cases(["B01"]),mock,2)
        self.assertEqual(r["model_attempts"],1)
        self.assertEqual(r["raw_plan"],{"passed":0,"tested":1})
        self.assertNotIn("secret-do-not-persist",json.dumps(r))
        self.assertEqual(r["results"][0]["status"],"model_rejected")
    def test_console_packets_production_validation(self):
        p=console_packet("B01")
        self.assertEqual(p["phase"],"plan")
        self.assertEqual(list(p["tools"]),["business_digest"])
        q=console_selection("B01",{"action":"call","calls":[decision.call("business_digest")],"selected_ids":[]})
        self.assertEqual(q["phase"],"select")
        self.assertFalse("record_ids" in json.dumps(q))
        self.assertGreater(len(q["evidence"]),0)
        with self.assertRaises(ValueError):console_packet("B15")
        with self.assertRaises(ValueError):console_selection("B01",{"action":"call","calls":[decision.call("order_risk")],"selected_ids":[]})
    def test_mock_invalid_model_tool_does_not_get_executed(self):
        def mock(p):return {"action":"call","calls":[decision.call("order_risk")],"selected_ids":[]},{"tokens":2}
        r=run("protocol_simulation",read_cases(["B01"]),mock,2)
        self.assertEqual(r["model_attempts"],1)
        self.assertEqual(r["system_passed"],0)
        self.assertEqual(r["results"][0]["status"],"model_rejected")
        self.assertEqual(r["actual_external_calls"],0)

if __name__=="__main__":unittest.main()
