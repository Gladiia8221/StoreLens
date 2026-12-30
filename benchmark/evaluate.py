"""Run from project root: python -m benchmark.evaluate."""
import csv,json,platform,statistics
from pathlib import Path
from PIL import Image
from storelens.eval_cases import cases
from storelens.localvision import analyze_local,ocr_available
ROOT=Path(__file__).resolve().parents[1]
def ratio(a,b): return round(a/b*100,1) if b else None
def summarize(entries):
    known=[e for e in entries if e["truth_status"]=="visible"]
    accepted=[e for e in entries if e["observation"]=="visible"]
    empty=[e for e in entries if e["truth_status"]=="empty"]
    gap=[e for e in entries if e["observation"]=="empty"]
    unknown=[e for e in entries if e["truth_status"]=="unknown"]
    exact=sum(e["observed"]==e["truth_sku"] and e["observation"]=="visible" for e in known)
    true_gap=sum(e["observation"]=="empty" for e in empty)
    brand=sum(e["brand_hint"]==e["truth_sku"].split("-")[0] for e in known)
    agree=sum(e["observation"]==e["truth_status"] and (e["truth_status"]!="visible" or e["observed"]==e["truth_sku"]) for e in entries)
    return dict(slots=len(entries),known=len(known),accepted=len(accepted),exact=exact,sku_precision=ratio(exact,len(accepted)),sku_recall=ratio(exact,len(known)),
                brand_correct=brand,brand_recall=ratio(brand,len(known)),empty=len(empty),gap_predicted=len(gap),gap_correct=true_gap,gap_precision=ratio(true_gap,len(gap)),gap_recall=ratio(true_gap,len(empty)),
                unknown=len(unknown),unknown_rejected=sum(e["observation"]=="unknown" for e in unknown),unknown_reject=ratio(sum(e["observation"]=="unknown" for e in unknown),len(unknown)),agreement=ratio(agree,len(entries)))
def main():
    all_rows=[];timing={}; per=[]; manifest=[]
    for name,item in cases().items():
        image=Image.open(ROOT/"fixtures"/item["file"])
        manifest.append({"id":name,"name":item["name"],"file":item["file"],"layout":item["layout"],"actual":item["actual"],"plan":item["rows"],"catalog":[p["sku"] for p in item["products"]]})
        for method in ["color","hybrid"]:
            raw,meta=analyze_local(image,item["rows"],item["products"],item["layout"],method,closed_scope=True)
            rows=[]
            for x in raw:
                truth=item["actual"][x["row"]-1][x["col"]-1];status="empty" if truth is None else "unknown" if truth=="UNKNOWN" else "visible"
                rows.append({**x,"case":name,"group":item["group"],"method":method,"truth_status":status,"truth_sku":truth if status=="visible" else None})
            all_rows+=rows
            per.append({"case":name,"name":item["name"],"group":item["group"],"method":method,"actual_provider":meta["provider"],"ocr_cells":meta["ocr_cells"],"elapsed_ms":meta["elapsed_ms"],**summarize(rows)})
            print(name,method,per[-1],flush=True)
    aggregate=[]
    for group in ["controlled","generated"]:
        for method in ["color","hybrid"]:
            subset=[e for e in all_rows if e["group"]==group and e["method"]==method]
            elapsed=[e["elapsed_ms"] for e in per if e["group"]==group and e["method"]==method]
            aggregate.append({"group":group,"method":method,"images":len(elapsed),"median_ms":round(statistics.median(elapsed)),"max_ms":max(elapsed),**summarize(subset)})
    failures=[e for e in all_rows if e["method"]=="hybrid" and (e["observation"]!=e["truth_status"] or (e["truth_status"]=="visible" and e["truth_sku"]!=e["observed"]))]
    report={"dataset":"1 张程序受控渲染 + 3 张生成式模拟照片；独立人工检查标签，非真实门店、非随机抽样。封闭目录实验。","ocr_available":ocr_available(),"python":platform.python_version(),"aggregate":aggregate,"per_image":per,"failures":failures,"method_note":"SKU precision=正确SKU/输出SKU；召回=正确SKU/真实已知SKU；品牌召回=正确品牌线索/真实已知SKU。空位指标基于可见货位，不代表库存。时延每图每法单次，报告中位数及最大值，非生产SLA。"}
    (ROOT/"benchmark"/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
    (ROOT/"benchmark"/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    with (ROOT/"benchmark"/"slots.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(all_rows[0]));w.writeheader();w.writerows(all_rows)
if __name__=="__main__":main()
