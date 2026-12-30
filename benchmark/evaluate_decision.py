"""Reproduce the V1.9 fixed synthetic question suite and independent metric checks.
Model adversarial checks are simulated decisions; no external requests.
"""
from pathlib import Path
import json,sys,copy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens import decision
ROOT=Path(__file__).resolve().parent/"decision"
EXPECTED={"stores":9,"confirmed_stores":4,"pending_audits":0,"confirmed_slots":48,"match_slots":30,"compliance_pct":62.5,"open_tasks":17,"high_tasks":6,"visits":6,"checked_in":4,"approved_visits":1,"overdue_visits":1,"submitted_visits":1,"returned_visits":1,"open_orders":5,"order_amount_cents":138150,"delivered_amount_cents":20100,"overdue_orders":1,"shortage_orders":2,"on_hand":303,"reserved":67,"available_inventory":236,"low_inventory_lines":1,"promotion_targets":8,"accepted_targets":4,"promotion_coverage_pct":50.0,"pending_executions":1,"rejected_executions":1,"pending_claim_cents":30000,"approved_claim_cents":40000,"settled_claim_cents":80000,"campaign_budget_cents":315000,"active_available_budget_cents":150000,"closed_unspent_budget_cents":15000}
def evaluate():
    s=decision.demo_snapshot();original=copy.deepcopy(s);cases=json.loads((ROOT/"cases.json").read_text());replays=[];results=[]
    for c in cases:
        r=decision.run(c["question"],s,c["focus"])
        tools=[x["tool"] for x in (r["plan"] or {}).get("calls",[])]
        ok=r["status"]==c["status"] and tools==c["tools"] and ("expected_focus" not in c or r["focus"]["id"]==c["expected_focus"]) and all((r["metrics"] or {}).get(k)==v for k,v in c.get("checks",{}).items()) and ("contains" not in c or c["contains"] in r["answer"])
        # Every cited E ID references a returned evidence object; provenance matches scope and timestamp.
        ids={e["id"] for e in r["evidence"]}
        assert len(ids)==len(r["evidence"])
        assert all(f"[{i}]" in r["answer"] for i in ids)
        assert all(e["source"]["scope"]==s["scope"] and e["source"]["focus"]==r["focus"]["id"] and e["source"]["as_of"]==s["as_of"] for e in r["evidence"])
        assert r["status"]=="answer" or not r["evidence"]
        results.append({"id":c["id"],"expected_status":c["status"],"actual_status":r["status"],"tools":tools,"passed":ok})
        replays.append({"case":c,"result":r})
    metrics=decision.run("生成今日经营日报",s)["metrics"]
    mchecks=[{"metric":k,"expected":v,"actual":metrics[k],"passed":metrics[k]==v} for k,v in EXPECTED.items()]
    assert s==original
    assert all(x["passed"] for x in results+mchecks),[x for x in results+mchecks if not x["passed"]]
    report={"dataset":"原创虚构DMS/SFA/TPM同一快照；手写开发验收集","as_of":s["as_of"],"question_count":len(results),"question_passed":sum(x["passed"] for x in results),"metric_checks":len(mchecks),"metric_passed":sum(x["passed"] for x in mchecks),"question_results":results,"metric_results":mchecks,"note":"本地规则和统计/证据口径验收；不是大模型泛化准确率。没有外部模型调用。"}
    (ROOT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    (ROOT/"replays.json").write_text(json.dumps(replays,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("question_results","metric_results")},ensure_ascii=False))
    return report
if __name__=="__main__":evaluate()
