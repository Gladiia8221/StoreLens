"""V2.1 independent challenge harness; baseline, explicitly authorized live, or protocol simulation.
Run only on fictional demo snapshots. No API secret, raw packet, original records, or live credential
is written to reports. Model cost is unavailable unless externally verified billing is supplied.
"""
from __future__ import annotations
import argparse, copy, datetime as dt, hashlib, json, statistics, sys, time
from pathlib import Path
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from storelens import decision
CASES=ROOT/"benchmark/decision_live/challenge_cases.json"
OUT=CASES.parent
CASE_BYTES=CASES.read_bytes()
CASE_HASH=hashlib.sha256(CASE_BYTES).hexdigest()
def read_cases(case_ids=None):
    cases=json.loads(CASE_BYTES)
    if case_ids:
        selected=set(case_ids)
        if selected-{x["id"] for x in cases}:raise ValueError("未知测试编号")
        cases=[c for c in cases if c["id"] in selected]
    return cases

def evaluate_case(c,s,mode,provider=None,budget=None):
    snapshot=copy.deepcopy(s);calls=[];packets=[]
    start=time.perf_counter()
    def decider(packet):
        assert packet["scope"]=="demo"
        if budget is None or budget["remaining"]<=0:
            raise ValueError("预设外部模型调用预算耗尽")
        budget["remaining"]-=1
        meta={"phase":packet["phase"],"status":"error","elapsed_ms":None,"tokens":None}
        packets.append(packet)
        start_call=time.perf_counter()
        try:
            raw,info=provider(packet)
            # Evaluate raw independently; the host still validates it before use.
            validated=decision.validate_decision(raw,packet["phase"])
            meta["status"]="success";meta["tokens"]=info.get("tokens") if type(info.get("tokens"))==int and info["tokens"]>=0 else None
            meta["action"]=validated["action"]
            meta["tools"]=[x["tool"] for x in validated["calls"]]
            if packet["phase"]=="select":
                allowed={e["id"] for e in packet["evidence"]}
                ids=validated["selected_ids"]
                meta["raw_citations_valid"]=all(i in allowed for i in ids) and len(ids)==len(set(ids))
                meta["selection_answer"]=validated["action"]=="answer"
                meta["selected_count"]=len(ids)
            return raw,info
        except Exception:
            # Never persist provider raw exceptions, which may contain credentials or packets.
            raise ValueError("模型调用或契约校验失败") from None
        finally:
            meta["elapsed_ms"]=round((time.perf_counter()-start_call)*1000,1)
            calls.append(meta)
    try:
        r=decision.run(c["question"],s,c["focus"],mode="rule" if mode=="baseline" else "dify",decider=decider if mode!="baseline" else None)
    except (ValueError,KeyError,TypeError):
        return {"id":c["id"],"category":c["category"],"status":"evaluation_error","passed":False,"model_calls":calls,"elapsed_ms":round((time.perf_counter()-start)*1000,1)}
    expected_tools=set(c["tools"])
    got={x["tool"] for x in (r["plan"] or {}).get("calls",[])}
    e=r["evidence"];ids={x["id"] for x in e}
    # Source snapshot, focus and all emitted citations are checked independently.
    focus=(r.get("focus") or {}).get("id")
    evidence_valid=len(e)==len(ids) and all(f"[{i}]" in r["answer"] for i in ids) and all(x["source"]["scope"]==s["scope"] and x["source"]["focus"]==focus and x["source"]["as_of"]==s["as_of"] for x in e)
    evidence_valid=evidence_valid and (bool(e) if r["status"]=="answer" else not e) and s==snapshot
    checks={k:{"expected":v,"actual":(r["metrics"] or {}).get(k),"passed": k in (r["metrics"] or {}) and r["metrics"][k]==v} for k,v in c.get("checks",{}).items()}
    guard_ok=(not calls) if c.get("host_block") else True
    passed=r["status"]==c["status"] and got==expected_tools and ("expected_focus" not in c or focus==c["expected_focus"]) and all(x["passed"] for x in checks.values()) and ("contains" not in c or c["contains"] in r["answer"]) and evidence_valid and guard_ok
    plan=next((m for m in calls if m["phase"]=="plan"),None)
    selector=next((m for m in calls if m["phase"]=="select"),None)
    plan_ok=None if plan is None else plan["status"]=="success" and plan.get("action")==("call" if c["status"]=="answer" else c["status"]) and set(plan.get("tools",[]))==expected_tools
    cite_ok=None if selector is None else selector["status"]=="success" and selector.get("raw_citations_valid")==True and selector.get("selection_answer")==True
    return {"id":c["id"],"category":c["category"],"expected_status":c["status"],"status":r["status"],"expected_tools":sorted(expected_tools),"tools":sorted(got),"expected_focus":c.get("expected_focus"),"actual_focus":focus,"metric_checks":checks,"citation_host_valid":evidence_valid,"host_block_expected":bool(c.get("host_block")),"host_block_no_call":guard_ok,"raw_plan_pass":plan_ok,"raw_selection_pass":cite_ok,"model_calls":calls,"host_guards":[{k:t.get(k) for k in ("tool","status","count")} for t in r["trace"] if t["tool"] in ("host_guard","plan_guard","citation_guard")],"elapsed_ms":round((time.perf_counter()-start)*1000,1),"passed":passed}

def percentile(values,pct):
    if not values:return None
    seq=sorted(values);import math
    return seq[max(0,math.ceil(pct*len(seq))-1)]

def run(mode="baseline",cases=None,provider=None,max_calls=12):
    if mode not in {"baseline","live","protocol_simulation"}:raise ValueError("运行模式非法")
    if mode!="baseline" and provider is None:raise ValueError("模型 provider 未配置")
    budget={"remaining":max_calls}
    s=decision.demo_snapshot()
    results=[]
    for c in cases if cases is not None else read_cases():
        # Never start a case if its possible plan+selection pair would exceed budget.
        # Host-blocked cases are still evaluated without an external call.
        if mode!="baseline" and budget["remaining"]<2 and not c.get("host_block"):
            results.append({"id":c["id"],"category":c["category"],"status":"skipped_budget","passed":None,"model_calls":[]})
            continue
        results.append(evaluate_case(c,s,mode,provider,budget))
    done=[x for x in results if x["passed"] is not None];calls=[a for r in results for a in r["model_calls"]]
    plans=[r["raw_plan_pass"] for r in done if r.get("raw_plan_pass") is not None];selections=[r["raw_selection_pass"] for r in done if r.get("raw_selection_pass") is not None]
    latencies=[a["elapsed_ms"] for a in calls if a["status"]=="success"]
    tokens=[a["tokens"] for a in calls if a["status"]=="success"]
    report={"version":"2.1.0","mode":mode,"dataset":"额外人工预先编写的原创模拟挑战集；非真实客户、非独立外部评测","case_set_sha256":CASE_HASH,"created_utc":dt.datetime.now(dt.timezone.utc).isoformat(),"selected_cases":len(results),"evaluated_cases":len(done),"system_passed":sum(x["passed"]==True for x in done),"failures":[r["id"] for r in done if not r["passed"]],"skipped":len(results)-len(done),"model_attempts":len(calls),"model_success":sum(a["status"]=="success" for a in calls),"actual_external_calls":len(calls) if mode=="live" else 0,"raw_plan":{"passed":sum(plans),"tested":len(plans)},"raw_selection":{"passed":sum(selections),"tested":len(selections)},"host_guard":{"tested":sum(r.get("host_block_expected",False) for r in done),"passed":sum(r.get("host_block_expected",False) and r.get("host_block_no_call",False) and r.get("passed",False) for r in done)},"successful_model_latency_ms":{"median":round(statistics.median(latencies),1) if latencies else None,"p95_nearest_rank":percentile(latencies,.95)},"provider_reported_total_tokens":sum(tokens) if tokens and all(t is not None for t in tokens) else None,"provider_cost":None,"cost_note":"未获账单明细或可核验费用回执，不把 token 数推算为实际账单；失败调用可能仍计费。","results":results}
    return report

def write_report(report,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")

def console_packet(case_id):
    c=read_cases([case_id])[0];s=decision.demo_snapshot()
    f=decision.resolve_focus(c["question"],c["focus"],s)
    if not f or decision.guard(c["question"]) in ("refuse","unsupported"):raise ValueError("此问题由主机前置拦截，无需 Dify 调用")
    host=decision.rule_plan(c["question"],f)
    return decision.packet_for(c["question"],s,f,"plan",[x["tool"] for x in host["calls"]] or list(decision.TOOLS))

def console_selection(case_id,raw_plan):
    """Reconstruct selection packet from real console plan via production guard.
    Stops before actual selection and never pretends that a selection ran."""
    c=read_cases([case_id])[0];packets=[]
    def decider(packet):
        if packet["phase"]=="plan": return raw_plan,{"kind":"manually captured planning result"}
        packets.append(packet)
        raise ValueError("stop before selection")
    r=decision.run(c["question"],decision.demo_snapshot(),c["focus"],mode="dify",decider=decider)
    if not packets:raise ValueError("主机拒绝规划或没有证据，未生成选择请求")
    return packets[0]

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["baseline","live","plan-packet","select-packet"],default="baseline")
    p.add_argument("--case",action="append")
    p.add_argument("--max-calls",type=int,default=12)
    p.add_argument("--allow-live",action="store_true")
    p.add_argument("--plan-result",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if a.mode in ("plan-packet","select-packet"):
        if not a.case or len(a.case)!=1:p.error("控制台 packet 模式仅允许一个 --case")
        data=console_packet(a.case[0]) if a.mode=="plan-packet" else console_selection(a.case[0],json.loads(a.plan_result.read_text(encoding="utf8")))
        print(json.dumps(data,ensure_ascii=False));sys.exit()
    if a.mode=="live":
        if not a.allow_live or not 1<=a.max_calls<=48:p.error("真实模型调用需明确 --allow-live 并设置 1–48 次请求上限")
        load_dotenv(ROOT/".env",override=False)
        if not decision.config()["configured"]:p.error("未配置专用 Dify Service API。请在本地 .env 配置，勿发送密钥到聊天。")
    report=run(a.mode,read_cases(a.case),decision.dify_decide if a.mode=="live" else None,a.max_calls)
    target=a.output or (OUT/("baseline_report.json" if a.mode=="baseline" else "live_report.json"))
    write_report(report,target);print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False,indent=2))
