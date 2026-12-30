"""Opt-in same-photo packaging-reference development regression. No private fixture bundled.
At most one live workflow call per invocation. Labels loaded only AFTER request.
Output may contain private image hash and details: keep under pilot/private.
"""
import argparse,json,sys,time
from pathlib import Path
from PIL import Image
from dotenv import load_dotenv
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from storelens.vision_budget import request
def evaluate(candidates,annotations):
    by={(x["row"],x["col"]):x for x in candidates};correct=known_correct=unknown_correct=visible=0
    details=[]
    for exp in annotations:
        slot=by.get((exp["row"],exp["col"]),{});status=slot.get("observation")
        expected=exp["expected_observation"];ref=exp.get("expected_reference_id")
        hit=status==expected and (expected!="visible" or slot.get("observed")==ref)
        visible+=status=="visible";correct+=hit;known_correct+=hit and expected=="visible";unknown_correct+=hit and expected=="unknown"
        details.append({"row":exp["row"],"col":exp["col"],"expected":expected,"expected_reference":ref,"candidate":slot,"match":bool(hit)})
    known=sum(a["expected_observation"]=="visible" for a in annotations)
    return {"cells":len(annotations),"correct_status_or_reference":correct,"expected_known":known,"known_correct":known_correct,"expected_unknown":len(annotations)-known,"unknown_correct":unknown_correct,"visible_predictions":visible,"unknown_predictions":sum(x["observation"]=="unknown" for x in candidates),"empty_predictions":sum(x["observation"]=="empty" for x in candidates),"reference_precision":known_correct/visible if visible else None,"reference_recall":known_correct/known if known else None,"details":details}
def main():
    p=argparse.ArgumentParser();p.add_argument("--image",type=Path,required=True);p.add_argument("--catalog",type=Path,required=True);p.add_argument("--annotations",type=Path,required=True);p.add_argument("--rows",type=int,required=True);p.add_argument("--cols",type=int,required=True);p.add_argument("--allow-live",action="store_true");p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    if not args.allow_live:p.error("Explicit --allow-live required; upload only an authorized image")
    load_dotenv(ROOT/".env")
    catalog=json.loads(args.catalog.read_text())
    report={"source":"actual published unified Dify Service API","scope":"same authorized photograph, preselected crop grid; packaging reference only; development regression, NOT independent holdout","status":"blocked"}
    try:
        with Image.open(args.image) as image:candidates,meta=request(image,args.rows,args.cols,catalog,scope="packaging_reference")
        # Truth labels deliberately accessed only after visual response, not transmitted.
        labels=json.loads(args.annotations.read_text())["annotations"]
        report.update(status="completed",metrics=evaluate(candidates,labels),meta=meta,input_bytes=args.image.stat().st_size)
    except (ValueError,OSError,KeyError,TypeError) as e:report.update(status="failed",error=str(e)[:200] if isinstance(e,ValueError) else type(e).__name__)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    # Print only aggregate counts (no photo, keys, individual outputs or input hash).
    s={k:v for k,v in report.get("metrics",{}).items() if k!="details"}
    print(json.dumps({"status":report["status"],"metrics":s,"meta":{k:v for k,v in report.get("meta",{}).items() if k not in ("raw_observations","image")},"error":report.get("error")},ensure_ascii=False))
if __name__=="__main__":main()
