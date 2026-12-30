"""Reproducible fixed fictional TPM scenario and three what-if scenarios."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens import tpm,tpm_demo
ROOT=Path(__file__).resolve().parent/"tpm"
EXPECTED={"campaigns":4,"active_campaigns":2,"closed_campaigns":1,"draft_campaigns":1,"target_store_campaigns":8,"accepted_store_campaigns":4,"coverage_pct":50.0,"budget_cents":315000,"pending_cents":30000,"approved_cents":40000,"settled_cents":80000,"available_cents":150000,"closed_unspent_cents":15000,"pending_executions":1,"pending_claims":1}
def evaluate():
    d=tpm_demo.dataset();results=[{"metric":k,"expected":v,"actual":d["summary"][k],"passed":d["summary"][k]==v} for k,v in EXPECTED.items()]
    assert all(x["passed"] for x in results)
    m=d["summary"]
    assert m["budget_cents"]==m["pending_cents"]+m["approved_cents"]+m["settled_cents"]+m["available_cents"]+m["closed_unspent_cents"]
    assert d["reconciliation"]=={"ok":True,"campaigns_checked":4,"claims_checked":4,"issues":[]}
    base={"baseline_units":1000,"promotion_units":1400,"contribution_cents_per_unit":300,"spend_cents":80000,"other_cost_cents":15000}
    cases=[]
    for title,p,expected in [("positive",base,26.3),("negative",{**base,"promotion_units":900},-131.6),("undefined",{**base,"contribution_cents_per_unit":0,"spend_cents":0,"other_cost_cents":0},None)]:
        r=tpm.scenario(p);assert r["roi_pct"]==expected;cases.append({"label":title,"inputs":p,"result":r,"expected_roi_pct":expected,"passed":True})
    report={"dataset":"固定原创虚构促销场景，非客户实测","as_of":d["as_of"],"metric_checks":len(results),"metric_checks_passed":sum(x["passed"] for x in results),"results":results,"scenario_checks":len(cases),"scenarios":cases,"reconciliation":d["reconciliation"],"note":"仅固定业务规则及成本假设验证，不是生产营收、实际核销、因果增量或模型准确率。"}
    ROOT.mkdir(exist_ok=True)
    for name,obj in [("demo_snapshot.json",d),("report.json",report)]:(ROOT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("results","scenarios")},ensure_ascii=False))
if __name__=="__main__":evaluate()
