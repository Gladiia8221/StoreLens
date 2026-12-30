"""Re-evaluate saved Dify outputs, image reference ranks, strict/advisory policies.
No network. All inputs and prior OCR evidence are kept, reference rank is recomputed.
"""
import csv,json
from pathlib import Path
from PIL import Image
from storelens import reference,cropfusion
from benchmark.evaluate_crop import metrics
ROOT=Path(__file__).resolve().parents[1];DIR=ROOT/"benchmark/reference"
def load(n):return json.loads((DIR/n).read_text(encoding="utf8"))
def save(n,o):(DIR/n).write_text(json.dumps(o,ensure_ascii=False,indent=2),encoding="utf8")
def evaluate():
    gallery=load("gallery.json")
    refs={sku:[Image.open(ROOT/"fixtures"/f).copy() for f in paths] for sku,paths in gallery.items()}
    report={"dataset":"两张新增原创模拟样本，24格；分别为生成照片、受控渲染，4张独立商品参考图。","warning":"V1.3 与 V1.4 共用同一次 Dify 输出；严格策略预设，建议策略根据本轮样本观察决定，属于探索性开发比较，不能外推真实门店。","methods":{"v13":"V1.3 裁切+拒识","strict":"严格规格门","advisory":"参考辅助建议（默认）"},"cases":[],"aggregate":[]}
    flat=[];all_suggestions=[]
    for name in ("variant_photo","variant_controlled"):
        m=load(name+"_manifest.json");e=load(name+"_evidence.json")
        llm=load(name+"_llm.json");meta=load(name+"_meta.json")
        raw=json.loads(load(name+"_result.json")["result_json"])["observations"]
        im=Image.open(ROOT/"fixtures"/m["file"]);rank,stats=reference.rank(im,2,6,m["catalog"],m["layout"],refs)
        baseline=cropfusion.fuse(raw,e["evidence"],2,6,m["catalog"])
        methods={"v13":baseline}
        for policy in ("strict","advisory"):
            methods[policy],details=reference.refine(baseline,rank,e["evidence"],m["catalog"],stats["reference_skus"],policy=policy)
            save(name+"_"+policy+".json",{"observations":methods[policy],"reference_details":details,"reference_stats":stats,"local_evidence":e["evidence"],"evidence_stats":e["meta"],"pre_fusion_observations":raw,"pre_reference_observations":baseline})
        sub={"case":name,"name":"新品模拟照片" if name=="variant_photo" else "独立受控渲染","group":m["group"],"rows":[],"reference_stats":stats,"dify":{"elapsed_s":meta["elapsed_s"],"tokens":llm["usage"]["total_tokens"],"cost_usd":float(llm["usage"]["total_price"])}}
        for method,arr in methods.items():
            record=[]
            for a in arr:
                r,c=a["row"],a["col"];truth=m["actual"][r-1][c-1];ts="empty" if truth is None else "unknown" if truth=="UNKNOWN" else "visible";obs=a["observation"];seen=a.get("observed") if obs=="visible" else None
                record.append({"case":name,"method":method,"row":r,"col":c,"truth_status":ts,"truth_sku":truth,"observation":obs,"observed":seen,"correct":obs==ts and (ts!="visible" or seen==truth)})
            flat+=record;sub["rows"].append({"method":method,**metrics(record)})
        details=load(name+"_advisory.json")["reference_details"]
        suggestions=[]
        for d in details:
            r,c=d["row"],d["col"];truth=m["actual"][r-1][c-1];sku=d.get("suggested_sku")
            if d["decision"]=="suggest_for_human":
                suggestions.append({"case":name,"row":r,"col":c,"truth":truth,"suggested_sku":sku,"correct":sku==truth})
        count=sum(a["observation"]=="unknown" and (m["actual"][a["row"]-1][a["col"]-1] or "").startswith("NOVA") for a in baseline)
        sub["suggestions"]={"count":len(suggestions),"correct":sum(s["correct"] for s in suggestions),"unknown_known_variant":count,"items":suggestions}
        sub["rank_variant"]={"total":sum((x or "").startswith("NOVA") for row in m["actual"] for x in row),"correct":sum((m["actual"][x["row"]-1][x["col"]-1] or "").startswith("NOVA") and bool(x["ranked"]) and x["ranked"][0]["sku"]==m["actual"][x["row"]-1][x["col"]-1] for x in rank)}
        all_suggestions+=suggestions;report["cases"].append(sub)
    for meth in report["methods"]:report["aggregate"].append({"method":meth,**metrics([i for i in flat if i["method"]==meth])})
    report["suggestions"]={"count":len(all_suggestions),"correct":sum(s["correct"] for s in all_suggestions),"unknown_known_variant":sum(c["suggestions"]["unknown_known_variant"] for c in report["cases"])}
    report["rank_variant"]={"total":sum(c["rank_variant"]["total"] for c in report["cases"]),"correct":sum(c["rank_variant"]["correct"] for c in report["cases"])}
    save("report.json",report)
    with (DIR/"slots.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(flat[0]));w.writeheader();w.writerows(flat)
    return report
if __name__=="__main__":
    r=evaluate()
    print([(a["method"],a["correct"],a["unknown"],a["false_empty"]) for a in r["aggregate"]],r["suggestions"],r["rank_variant"])
    for c in r["cases"]:print(c["case"],[(a["method"],a["correct"]) for a in c["rows"]],c["suggestions"])
