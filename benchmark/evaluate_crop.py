"""Reproduce V1.3 paired model replay and deterministic reject gate, no network."""
import json,csv,re
from pathlib import Path
from storelens.cropfusion import fuse
ROOT=Path(__file__).resolve().parent/"crop"
def load(name):return json.loads((ROOT/name).read_text(encoding="utf8"))
def save(name,obj):(ROOT/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
def pct(a,b):return round(100*a/b,1) if b else None
def metrics(items):
    n=len(items); correct=sum(i["correct"] for i in items)
    sku_pred=sum(i["observation"]=="visible" for i in items);sku_truth=sum(i["truth_status"]=="visible" for i in items)
    sku_correct=sum(i["correct"] and i["observation"]=="visible" for i in items)
    empty_pred=sum(i["observation"]=="empty" for i in items);empty_truth=sum(i["truth_status"]=="empty" for i in items)
    empty_correct=sum(i["correct"] and i["observation"]=="empty" for i in items)
    accepted=sum(i["observation"]!="unknown" for i in items)
    accepted_correct=sum(i["correct"] and i["observation"]!="unknown" for i in items)
    return dict(slots=n,correct=correct,agreement=pct(correct,n),sku_predicted=sku_pred,sku_truth=sku_truth,sku_correct=sku_correct,
        sku_precision=pct(sku_correct,sku_pred),sku_recall=pct(sku_correct,sku_truth),empty_predicted=empty_pred,empty_truth=empty_truth,
        empty_correct=empty_correct,empty_precision=pct(empty_correct,empty_pred),empty_recall=pct(empty_correct,empty_truth),
        false_empty=empty_pred-empty_correct,unknown=n-accepted,accepted=accepted,accepted_precision=pct(accepted_correct,accepted),
        unknown_correct=sum(i["correct"] and i["observation"]=="unknown" for i in items),
        gate_changes=sum(i.get("gate","pass") not in ("pass","model_unknown") for i in items))
def evaluate():
    report={"dataset":"2 张原创模拟货架，24 个货位；生成图和受控渲染分组报告。",
        "warning":"同一 Dify 草稿、gpt-4o-mini、同一提示词/商品目录/网格，各方法仅单次运行；拒识门不重跑模型，分数不是校准概率。非真实门店准确率。",
        "methods":{"grid":"整图带网格","contact":"独立货位裁切拼图","fused":"裁切 + OCR/外观拒识"},"cases":[],"aggregate":[]}
    flat=[];run_meta=load("run_meta.json")
    for case in ("clearcase","controlled"):
        m=load(case+"_manifest.json");e=load(case+"_evidence.json")
        truth=m["actual"];rows=len(truth);cols=len(truth[0])
        observations={};runs={}
        for method in ("grid","contact"):
            output=load(case+"_"+method+"_result.json");observations[method]=json.loads(output["result_json"])["observations"]
            llm=load(case+"_"+method+"_llm.json");u=llm["usage"]
            runs[method]={"tokens":u["total_tokens"],"cost_usd":float(u["total_price"]),"model_latency_s":u["latency"],**run_meta[case+"_"+method]}
        observations["fused"]=fuse(observations["contact"],e["evidence"],rows,cols,m["catalog"])
        save(case+"_fused.json",{"observations":observations["fused"],"pre_fusion_observations":observations["contact"],"local_evidence":e["evidence"],"evidence_stats":e["meta"]})
        sub={"case":case,"group":m["group"],"name":"模拟货架 · 同品牌多规格" if case=="clearcase" else "受控渲染 · 深色商品","rows":[],"runs":runs,"evidence_stats":e["meta"]}
        for method,arr in observations.items():
            index={(v["row"],v["col"]):v for v in arr}
            records=[]
            for r,line in enumerate(truth,1):
                for c,sku in enumerate(line,1):
                    status="empty" if sku is None else "unknown" if sku=="UNKNOWN" else "visible"
                    a=index.get((r,c),{});obs=a.get("observation","unknown");seen=a.get("observed") if obs=="visible" else None
                    records.append({"case":case,"method":method,"row":r,"col":c,"truth_status":status,"truth_sku":sku,
                        "observation":obs,"observed":seen,"score":a.get("score"),"gate":a.get("gate","pass"),
                        "correct":obs==status and (status!="visible" or seen==sku)})
            flat.extend(records);sub["rows"].append({"method":method,**metrics(records)})
        report["cases"].append(sub)
    for method in report["methods"]:report["aggregate"].append({"method":method,**metrics([i for i in flat if i["method"]==method])})
    save("report.json",report)
    with (ROOT/"slots.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
    return report
if __name__=="__main__":
    r=evaluate()
    for c in r["cases"]:
        print(c["name"])
        for s in c["rows"]:print(s["method"],s["correct"],s["false_empty"],s["empty_recall"],s["accepted_precision"],s["unknown"])
    print(r["aggregate"])
