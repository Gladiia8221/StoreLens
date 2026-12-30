"""Evaluate private preselected same-photo crop grid with adjacent exemplars.
No external calls. Reference gallery is manually labelled from the SAME photo,
therefore dependent and unsuitable as independent validation. Threshold is a
development heuristic, not calibrated and not used to confirm real SKUs.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from storelens.vision_budget import rank_patches,advisory_details
from scripts.vision_budget_eval import evaluate

def patches_from_previous_grid(img,rows,cols):
    # This function is specific to the previously-created white-grid format:
    # 260x330 tiles with coordinate band. Crop by physical grid geometry only.
    W,H=img.size;tw=W//cols;th=H//rows
    for r in range(rows):
        for c in range(cols):
            tile=img.crop((c*tw+5,r*th+38,(c+1)*tw-5,(r+1)*th-5)).convert("RGB")
            a=np.asarray(tile);ys,xs=np.where(np.any(a<235,axis=2))
            if len(xs):tile=tile.crop((int(xs.min()),int(ys.min()),int(xs.max())+1,int(ys.max())+1))
            yield r+1,c+1,tile
def main():
    p=argparse.ArgumentParser();p.add_argument("--image",type=Path,required=True);p.add_argument("--catalog",type=Path,required=True);p.add_argument("--gallery",type=Path,required=True);p.add_argument("--annotations",type=Path,required=True);p.add_argument("--model-report",type=Path,required=True);p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    products=json.loads(args.catalog.read_text());model=json.loads(args.model_report.read_text())
    candidates=[x["candidate"] for x in model["metrics"]["details"]]
    gallery={}
    for prod in products:
        for f in sorted(args.gallery.glob(prod["sku"]+"_*.jpg")):
            with Image.open(f) as im:gallery.setdefault(prod["sku"],[]).append(im.convert("RGB"))
    with Image.open(args.image) as img:ranking,stats=rank_patches(list(patches_from_previous_grid(img,2,4)),products,gallery)
    details=advisory_details(candidates,ranking,stats)
    # Separate human-suggestion evaluation only; never overwrite model observations.
    advice=[{**a,"observation":"visible","observed":d["suggested_sku"]} if d["suggested_sku"] else dict(a) for a,d in zip(candidates,details)]
    local_only=[{"row":d["row"],"col":d["col"],"observation":"visible" if d["suggested_sku"] else "unknown","observed":d["suggested_sku"]} for d in advisory_details([{**a,"observation":"unknown"} for a in candidates],ranking,stats)]
    labels=json.loads(args.annotations.read_text())["annotations"]
    result={"status":"completed","scope":"same-photo adjacent gallery; manually-labelled dependent reference test, not independent; advisory only, not confirmed SKU","model_unchanged":True,"stats":stats,"local_only":evaluate(local_only,labels),"model_plus_advisory":evaluate(advice,labels),"suggestion_count":sum(bool(x["suggested_sku"]) for x in details),"advice_details":details}
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps({k:{a:b for a,b in result[k].items() if a!="details"} for k in ("local_only","model_plus_advisory")}|{"stats":stats,"suggestion_count":result["suggestion_count"]},ensure_ascii=False))
if __name__=="__main__":main()
