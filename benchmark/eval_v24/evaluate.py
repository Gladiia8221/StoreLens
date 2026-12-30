"""Deterministic original synthetic stress test, fixed thresholds, grouped seeds.
No remote API, no user photos, no ground truth sent to recognition. Independent
rendering seeds but same procedural renderer/domain; NOT a real-store holdout.
"""
import argparse,hashlib,json,random,sys,time
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont,ImageEnhance,ImageFilter
import numpy as np
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from storelens import vision_budget as vb
CAT=[("A-GREEN","AURA",(37,156,111),"GREEN"),("A-LIME","AURA",(104,177,77),"LIME"),("B-RED","BORA",(177,55,63),"RED"),("B-ORANGE","BORA",(217,119,44),"ORANGE"),("C-BLUE","CIVO",(49,92,181),"BLUE"),("D-PURPLE","DOVA",(121,76,153),"PURPLE")]
PRODUCTS=[{"sku":x[0],"name":x[1]+" "+x[3],"brand":x[1],"description":"Original synthetic package"} for x in CAT]
GROUPS={"gallery":[101,102,103],"calibration":[201,202,203,204],"holdout":[301,302,303,304,305,306,307,308,309,310,311,312]}
def font(size):
 try:return ImageFont.truetype("DejaVuSans-Bold.ttf",size)
 except OSError:return ImageFont.load_default()
def patch(sku,seed,condition):
 rng=random.Random(seed);w,h=122,180;im=Image.new("RGB",(w,h),(40,45,48));d=ImageDraw.Draw(im)
 if sku is None:
  d.rectangle((0,150,w,180),fill=(69,65,65));return im
 p=next((p for p in CAT if p[0]==sku),("UNKNOWN","XENO",(122,123,54),"NEW"))
 col=tuple(max(0,min(255,x+rng.randint(-15,15))) for x in p[2]);x=rng.randint(9,21);y=rng.randint(5,12);ww=rng.randint(78,94)
 d.rounded_rectangle((x,y,x+ww,170),radius=9,fill=col,outline=(25,36,40),width=2)
 d.rectangle((x+4,25,x+ww-4,45),fill=(238,240,232));d.text((x+9,54),p[1],font=font(21),fill=(250,249,240))
 d.rectangle((x+9,95,x+ww-9,118),fill=(240,240,226));d.text((x+13,97),p[3],font=font(13),fill=(28,40,42))
 d.ellipse((x+20,124,x+60,158),fill=tuple(min(255,v+23) for v in col),outline=(247,244,233),width=2)
 if condition=="warm":im=ImageEnhance.Color(im).enhance(.75);im=Image.blend(im,Image.new("RGB",im.size,(170,112,60)),.19)
 elif condition=="dim":im=ImageEnhance.Brightness(im).enhance(.48)
 elif condition=="blur":im=im.resize((43,64)).resize((w,h),Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(.7))
 elif condition=="occluded":ImageDraw.Draw(im).rectangle((0,57,58,125),fill=(92,88,84))
 elif condition=="glare":ImageDraw.Draw(im).polygon([(65,9),(81,9),(108,170),(89,170)],fill=(220,218,209))
 return im
def ordered_case(seed):
 rng=random.Random(seed);labels=[x[0] for x in CAT]+[rng.choice(CAT)[0] for _ in range(3)]+["UNKNOWN",None,None];rng.shuffle(labels)
 cond=["clean","warm","dim","blur","occluded","glare"][seed%6]
 return labels,cond,[(i//4+1,i%4+1,patch(s,seed*100+i,cond)) for i,s in enumerate(labels)]
def score(labels,answers):
 known=sum(s not in (None,"UNKNOWN") for s in labels);unknown=len(labels)-known
 visible=sum(s is not None for s in answers);correct=sum(t==p and t not in (None,"UNKNOWN") for t,p in zip(labels,answers));unk_correct=sum(t in (None,"UNKNOWN") and p is None for t,p in zip(labels,answers))
 return dict(slots=len(labels),known=known,unknown=unknown,visible=visible,correct=correct,unknown_correct=unk_correct,false_unknown_accept=unknown-unk_correct,abstentions=len(labels)-visible)
def aggregate(cases,method):
 rows=[c[method] for c in cases];d={k:sum(r[k] for r in rows) for k in rows[0] if k!="elapsed_ms"}
 d.update(precision=round(d["correct"]/d["visible"],4) if d["visible"] else None,recall=round(d["correct"]/d["known"],4) if d["known"] else None,rejection=round(d["abstentions"]/d["slots"],4),unknown_false_accept=round(d["false_unknown_accept"]/d["unknown"],4),p50_ms=round(float(np.percentile([r["elapsed_ms"] for r in rows],50)),2),p95_ms=round(float(np.percentile([r["elapsed_ms"] for r in rows],95)),2),external_calls=0,auto_confirmed=0)
 return d
def run(output,assets):
 gallery={p[0]:[patch(p[0],seed*100+i,"clean") for seed in GROUPS["gallery"]] for i,p in enumerate(CAT)}
 runs={};manifest=[]
 for split in ("calibration","holdout"):
  cases=[]
  for seed in GROUPS[split]:
   labels,cond,patches=ordered_case(seed)
   t=time.perf_counter();rank,stats=vb.rank_patches(patches,PRODUCTS,gallery);elapsed=round((time.perf_counter()-t)*1000,2)
   top=[r["ranked"][0]["sku"] if r["ranked"] else None for r in rank]
   blank=[{"row":r,"col":c,"observation":"unknown"} for r,c,_ in patches]
   advice=vb.advisory_details(blank,rank,stats);guard=[d["suggested_sku"] for d in advice]
   # Compare same ranking with and without guard, not a remote model comparison.
   case={"id":f"{split}-{seed}","condition":cond,"top1":{**score(labels,top),"elapsed_ms":elapsed},"guarded":{**score(labels,guard),"elapsed_ms":elapsed}}
   cases.append(case)
   manifest.append({"id":case["id"],"split":split,"seed":seed,"condition":cond,"labels":labels,"patch_digest":hashlib.sha256(b"".join(im.tobytes() for _,_,im in patches)).hexdigest()})
   if assets and seed in (301,303,306):
    sheet=Image.new("RGB",(4*122,3*180));[sheet.paste(im,((c-1)*122,(r-1)*180)) for r,c,im in patches];sheet.save(assets/f"synthetic-{seed}.jpg",quality=88)
  runs[split]={"groups":len(cases),"top1":aggregate(cases,"top1"),"guarded":aggregate(cases,"guarded"),"per_group":cases}
 report={"version":"2.4","scope":"original procedurally generated stress test: grouped disjoint seeds; same synthetic renderer, not real-store validation","thresholds":{"similarity":vb.ADVICE_MIN_SIM,"margin":vb.ADVICE_MIN_MARGIN,"frozen_before_eval":True},"splits":runs,"gallery_count":sum(map(len,gallery.values())),"seed_groups":GROUPS,"model_comparison_scope":"local unrestricted nearest vs guarded advisory; no live model calls","monetary_cost_usd":None,"real_holdout_status":"not available","limitations":["Synthetic seed split only; renderer and catalog shared.","No SKU confirmation, no inventory claim.","Remote model comparisons preserved as historical V2.3, not comparable to synthetic split."]}
 output.write_text(json.dumps(report,ensure_ascii=False,indent=2));output.with_name("manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2));return report
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--output",type=Path,default=Path(__file__).with_name("report.json"));p.add_argument("--assets",type=Path,default=Path(__file__).parent/"samples");a=p.parse_args();a.output.parent.mkdir(parents=True,exist_ok=True);a.assets.mkdir(parents=True,exist_ok=True);r=run(a.output,a.assets);print(json.dumps({"gallery":r["gallery_count"],"calibration":r["splits"]["calibration"]["guarded"],"holdout":r["splits"]["holdout"]["guarded"],"holdout_top1":r["splits"]["holdout"]["top1"]},ensure_ascii=False))
