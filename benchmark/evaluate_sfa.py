"""Recompute the fixed fictional SFA scenario and independently verify expected KPI values."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens import sfa_demo
ROOT=Path(__file__).resolve().parent/"sfa"
EXPECTED={"planned":6,"cancelled":1,"checked_in":4,"submitted_ever":3,"approved":1,"overdue":1,"awaiting_review":1,"returned":1,"in_progress":1,"coverage_stores":4,"planned_stores":6,"visit_rate":66.7,"acceptance_rate":16.7,"on_time":2,"on_time_rate":50.0,"avg_minutes":21.3,"duration_count":3,"linked_tasks":13,"open_tasks":12}
def evaluate():
    snapshot=sfa_demo.dataset();results=[{"metric":k,"expected":v,"actual":snapshot["summary"][k],"passed":snapshot["summary"][k]==v} for k,v in EXPECTED.items()]
    assert all(x["passed"] for x in results)
    assert snapshot["recommendations"][0]["store_id"]=="sfa-demo-8"
    report={"dataset":"原创虚构SFA业务验收场景，非真实门店或真实人员","as_of":snapshot["as_of"],"metric_checks":len(results),"metric_checks_passed":sum(x["passed"] for x in results),"results":results,"recommendations":snapshot["recommendations"],"visits":len(snapshot["visits"]),"note":"只验证固定样本统计口径，未进行真实客户试点。"}
    ROOT.mkdir(exist_ok=True)
    for name,o in [("demo_snapshot.json",snapshot),("report.json",report)]:(ROOT/name).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("results","recommendations")},ensure_ascii=False))
if __name__=="__main__":evaluate()
