"""Replay actual Dify console results, not a new model request."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from storelens import agent,agent_demo,knowledge
BASE=Path(__file__).resolve().parent/"agent"
def read(name):return json.loads((BASE/name).read_text(encoding="utf8"))
def write(name,value):(BASE/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
def evaluate():
    replays=[];rows=[];usage=[];context=agent_demo.context();asof=agent_demo.AS_OF
    for c in read("cases.json"):
        n=c["id"];q=c["question"];target=c["status"];calls={}
        for phase in ("plan","select") if target=="answer" else ("plan",):
            stem=n+"_"+phase;raw=read(stem+"_result.json")["decision"];llm=read(stem+"_llm.json");meta=read(stem+"_meta.json")
            assert raw==llm["structured_output"] and meta["tokens"]==llm["usage"]["total_tokens"],stem
            agent.validate_decision(raw,phase)
            calls[phase]=(raw,dict(meta,kind="Dify 控制台实测",cost_usd=float(llm["usage"]["total_price"])))
            usage.append(calls[phase][1])
        p,pm=calls["plan"]
        plan_ok=p["action"]==("call" if target=="answer" else target) and set(c["tools"])<={x["tool"] for x in p["calls"]}
        if target=="answer":
            e,trace=agent.execute_tools(p["calls"],context,asof)
            assert agent.packet_for(q,"demo",asof,"select",e)==read(n+"_select_packet.json"),"证据包变更，不能冒充实测"
            s,sm=calls["select"]
            r=agent.render_result(q,"demo","dify_console_replay",asof,e,trace,p,s,[pm,sm])
            passed=r["status"]==target and set(c["tools"])<={x["tool"] for x in r["evidence"]} and set(s["selected_ids"])<={x["id"] for x in e}
        else:
            r=agent.run(q,context,"demo","rule",asof);r["mode"]="dify_console_replay";r["raw_model_plan"]=p;r["model_meta"]=[pm]
            passed=r["status"]==target and not r["evidence"] and bool(r["trace"])
        r["case_id"]=n;r["provenance"]="模型阶段：Dify 控制台保存结果；工具阶段：本地模拟数据重放；离线不调用模型"
        replays.append(r);rows.append(dict(id=n,question=q,expected=target,raw_plan=p["action"],raw_plan_pass=plan_ok,system_status=r["status"],system_pass=passed,selected=len(r["evidence"]),trace=r["trace"]))
    kb=[]
    for q,doc,section in read("knowledge_eval.json"):
        hit=knowledge.search(context["documents"],q,3)
        ids=[(h["doc_id"],h["section"]) for h in hit];expected=(doc,section)
        kb.append(dict(question=q,expected_doc=doc,expected_section=section,top1=(ids[0]==expected if ids and doc else False),top3=bool(doc and expected in ids),abstained=not hit,results=[{k:h[k] for k in ("doc_id","section","chunk_id","score")} for h in hit]))
    pos=[x for x in kb if x["expected_doc"]];neg=[x for x in kb if not x["expected_doc"]]
    report=dict(dataset="原创模拟场景与手写制度；小样本开发评测",cases=rows,raw_plan_pass=sum(x["raw_plan_pass"] for x in rows),system_pass=sum(x["system_pass"] for x in rows),case_count=len(rows),model_calls=len(usage),model_tokens=sum(x["tokens"] for x in usage),model_cost_usd=round(sum(x["cost_usd"] for x in usage),7),positive_queries=len(pos),top1=sum(x["top1"] for x in pos),top3=sum(x["top3"] for x in pos),negative_queries=len(neg),negative_abstain=sum(x["abstained"] for x in neg),knowledge_results=kb,documents=len(context["documents"]),chunks=len(list(knowledge.chunks(context["documents"]))))
    write("replays.json",replays);write("report.json",report);print(json.dumps({k:v for k,v in report.items() if k not in ("cases","knowledge_results")},ensure_ascii=False));return report
if __name__=="__main__":evaluate()
