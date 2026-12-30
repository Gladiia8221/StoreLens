"""Separate original synthetic fixture check; no network, not new holdout."""
import sys,json
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from storelens.engine import CATALOG,ACTUAL_ROWS,LAYOUT
from storelens import cropfusion,vision_budget as vb
def run():
    im=Image.open(ROOT/'fixtures/calibrated_shelf.jpg')
    gallery={p['sku']:[Image.open(ROOT/'fixtures'/(p['sku']+'.jpg')).convert('RGB')] for p in CATALOG}
    patches=[(r,c,cropfusion.crop_slot(im,r,c,3,8,LAYOUT)) for r in range(1,4) for c in range(1,9)]
    ranked,stats=vb.rank_patches(patches,CATALOG,gallery)
    candidates=[{'row':r,'col':c,'observation':'unknown','observed':None} for r,c,_ in patches]
    advice=vb.advisory_details(candidates,ranked,stats)
    known=correct=unknown=unknown_correct=pred=0
    for d in advice:
        e=ACTUAL_ROWS[d['row']-1][d['col']-1];a=d['suggested_sku'];pred+=a is not None
        if e not in (None,'UNKNOWN'):known+=1;correct+=a==e
        else:unknown+=1;unknown_correct+=a is None
    return {'scope':'existing original synthetic calibration fixture; distinct from real photo, historical fixture not independent production data','candidate_kind':'local-only advisory; no confirmed SKU','known':known,'known_correct':correct,'unknown':unknown,'unknown_correct':unknown_correct,'visible_suggestions':pred,'correct_status_or_reference':correct+unknown_correct,'cells':len(advice),'precision':correct/pred if pred else None,'recall':correct/known if known else None,'stats':stats}
if __name__=='__main__':print(json.dumps(run(),ensure_ascii=False,indent=2))
