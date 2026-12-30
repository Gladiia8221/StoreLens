"""Regenerate crops and fresh OCR evidence into a separate output folder; no network/model call.
Do not overwrite the historical evidence used by the published paired evaluation.
Run: python -m benchmark.crop.prepare_inputs ./reproduced_inputs
"""
import json,base64,sys
from pathlib import Path
from PIL import Image
from storelens.cropfusion import contact_sheet,local_evidence
from storelens.vision import annotate
ROOT=Path(__file__).resolve().parents[2]
def run(dest):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    for case in ("clearcase","controlled"):
        m=json.loads((ROOT/"benchmark/crop"/(case+"_manifest.json")).read_text(encoding="utf8"))
        image=Image.open(ROOT/"fixtures"/m["file"]).convert("RGB")
        # No per-slot expected SKU is sent; annotate only needs the grid shape.
        nr,nc=len(m["actual"]),len(m["actual"][0]);shape=[[None]*nc for _ in range(nr)]
        (dest/(case+"_grid.jpg")).write_bytes(base64.b64decode(annotate(image,shape,m["layout"]).split(",",1)[1]))
        contact_sheet(image,nr,nc,m["layout"]).save(dest/(case+"_contact.jpg"),quality=90)
        catalog=[{k:p.get(k) for k in ("sku","name","brand","description")} for p in m["catalog"]]
        (dest/(case+"_catalog.json")).write_text(json.dumps(catalog,ensure_ascii=False),encoding="utf8")
        ev,meta=local_evidence(image,nr,nc,m["catalog"],m["layout"])
        (dest/(case+"_evidence.json")).write_text(json.dumps({"evidence":ev,"meta":meta},ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":
    run(sys.argv[1] if len(sys.argv)>1 else ROOT/"reproduced_inputs")
