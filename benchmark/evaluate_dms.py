"""Recompute deterministic, fictional DMS KPIs and ledger reconciliation."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens.dms_demo import dataset
ROOT=Path(__file__).resolve().parent/"dms"
EXPECTED={"distributors":2,"unassigned_stores":2,"assigned_stores":7,"orders":7,"non_cancelled_orders":6,"pending":2,"confirmed":2,"shipped":1,"delivered":1,"cancelled":1,"open_orders":5,"overdue_orders":1,"shortage_orders":2,"order_amount_cents":138150,"delivered_amount_cents":20100,"delivery_rate":16.7,"on_hand":303,"reserved":67,"available":236,"low_inventory_lines":1,"confirmed_stores":4,"open_shelf_tasks":17,"visits":6,"approved_visits":1}
def evaluate():
    d=dataset()
    results=[{"metric":k,"expected":v,"actual":d["summary"][k],"passed":d["summary"][k]==v} for k,v in EXPECTED.items()]
    assert all(x["passed"] for x in results)
    assert d["reconciliation"]=={"ok":True,"movements_checked":16,"balance_lines":5,"issues":[]}
    assert d["summary"]["on_hand"]-d["summary"]["reserved"]==d["summary"]["available"]
    report={"dataset":"固定原创虚构渠道场景；非实际经营数据","as_of":d["as_of"],"metric_checks":len(results),"metric_checks_passed":sum(x["passed"] for x in results),"results":results,"reconciliation":d["reconciliation"],"note":"指标是业务规则验收，不是实际销量、客户试点或模型准确率。"}
    ROOT.mkdir(exist_ok=True)
    for name,obj in [("demo_snapshot.json",d),("report.json",report)]:
        (ROOT/name).write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))
if __name__=="__main__":evaluate()
