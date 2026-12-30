"""Conservative SKU reference matching. Local CPU, no expected-SKU input.
Similarity is heuristic, not a probability or a trained image embedding.
"""
from __future__ import annotations
import math,re,time
from collections import defaultdict
from PIL import Image
import numpy as np
from .cropfusion import crop_slot

def token_set(text):
    return set(re.findall(r"[A-Z0-9]+",str(text).upper()))

def foreground(patch):
    # Saturated foreground bounding box; low-chroma / dark packages may abstain.
    im=patch.convert("RGB");im.thumbnail((256,256))
    hsv=np.asarray(im.convert("HSV"),dtype=np.float32)/255
    mask=(hsv[:,:,1]>.24)&(hsv[:,:,2]>.22)
    ys,xs=np.where(mask)
    if len(xs)<.07*mask.size:return None
    # Ignore extreme isolated colored noise.
    x0,x1=np.quantile(xs,[.025,.975]);y0,y1=np.quantile(ys,[.025,.975])
    if x1-x0<10 or y1-y0<15:return None
    return im.crop((max(0,int(x0)),max(0,int(y0)),min(im.width,int(x1)+1),min(im.height,int(y1)+1)))

def descriptor(patch):
    fg=foreground(patch)
    if fg is None:return None
    a=np.asarray(fg.resize((80,120)).convert("HSV"),dtype=np.float32)/255
    # Spatial color histogram: hue 12 bins plus low saturation white/gray/dark.
    h,s,v=a[:,:,0],a[:,:,1],a[:,:,2]
    indexes=np.minimum((h*12).astype(int),11)
    indexes=np.where(s<.25,np.where(v>.70,12,np.where(v<.25,14,13)),indexes)
    indexes=np.where(v<.18,14,indexes)
    features=[]
    for top,bottom in ((0,120),(0,40),(40,80),(80,120)):
        hist=np.bincount(indexes[top:bottom,:].ravel(),minlength=15).astype(float);hist/=hist.sum()
        features.append(hist)
    return np.stack(features)

def similarity(a,b):
    # Histogram intersection avoids brightness-dependent pixel subtraction.
    scores=np.minimum(a,b).sum(axis=1)
    return float(.4*scores[0]+.2*scores[1]+.2*scores[2]+.2*scores[3])

def rank(image,rows,cols,products,layout,references):
    """references: dict[SKU, list[PIL.Image]]; only catalog SKUs are considered."""
    start=time.perf_counter();known={p["sku"] for p in products}
    refs={}
    for sku,images in references.items():
        if sku not in known:continue
        ds=[descriptor(im) for im in images[:4]]
        ds=[d for d in ds if d is not None]
        if ds:refs[sku]=ds
    result=[]
    for r in range(1,rows+1):
        for c in range(1,cols+1):
            d=descriptor(crop_slot(image,r,c,rows,cols,layout,(.10,.04,.90,.85)))
            scores=sorted(({"sku":sku,"similarity":round(max(similarity(d,x) for x in bank),4)} for sku,bank in refs.items()),key=lambda a:(-a["similarity"],a["sku"])) if d is not None else []
            result.append({"row":r,"col":c,"ranked":scores,"usable_crop":d is not None})
    return result,{"reference_skus":sorted(refs),"reference_images":sum(map(len,refs.values())),"elapsed_ms":round((time.perf_counter()-start)*1000)}

def explicit_variant(text,brand,products,recognized_brand):
    """Require OCR brand AND a unique, explicit catalog marker. Brand alone never identifies a variant."""
    if not recognized_brand:return None
    words=token_set(text);matches=[]
    for p in products:
        if p["brand"].casefold()!=brand.casefold():continue
        sku=p["sku"].upper()
        exact=bool(re.search(r"(?<![A-Z0-9_-])"+re.escape(sku)+r"(?![A-Z0-9_-])",str(text).upper()))
        markers=[token_set(t) for t in p.get("variant_terms",[]) if isinstance(t,str)]
        if exact or any(m and m<=words for m in markers):
            matches.append(p["sku"])
    return matches[0] if len(matches)==1 else None

def refine(raw,rankings,local_evidence,products,reference_skus,min_similarity=.62,min_margin=.075,policy="advisory"):
    """Advisory keeps nonconflicting candidates for human review. Strict mode rejects weak variants.
    Unknown is never upgraded automatically, even with strong reference and OCR evidence.
    """
    if policy not in ("advisory","strict"):raise ValueError("未知规格校验策略")
    known={p["sku"]:p for p in products};families=defaultdict(list)
    for p in products:families[p["brand"].casefold()].append(p)
    by={(x["row"],x["col"]):x for x in rankings};ev={(x["row"],x["col"]):x for x in local_evidence}
    result=[];details=[]
    for source in raw:
        a=dict(source);key=(a["row"],a["col"]);sku=a.get("observed");e=ev.get(key,{})
        visual=by.get(key,{});scored=visual.get("ranked",[])
        d={"row":key[0],"col":key[1],"prior_sku":sku,"decision":"not_applicable","ranked":scored[:5],"variant_ocr":None,"suggested_sku":None}
        recognized={str(b).casefold() for b in e.get("brands",[])} if e.get("ocr_ok") else set()
        brand=known[sku]["brand"].casefold() if a.get("observation")=="visible" and sku in known else next(iter(recognized)) if a.get("observation")=="unknown" and len(recognized)==1 else None
        fam=families.get(brand,[])
        if len(fam)>1:
            fi={x["sku"] for x in fam};scores=[x for x in scored if x["sku"] in fi]
            explicit=explicit_variant(e.get("ocr_text",""),brand,fam,brand in recognized)
            d["variant_ocr"]=explicit;d["family_ranked"]=scores
            top=scores[0] if scores else None;runner=scores[1] if len(scores)>1 else None
            margin=round(top["similarity"]-runner["similarity"],4) if top and runner else None
            decisive=bool(fi<=set(reference_skus) and top and runner and top["similarity"]>=min_similarity and margin>=min_margin)
            agreed=bool(decisive and explicit==top["sku"])
            d.update(margin=margin,suggested_sku=explicit if agreed else None,visual_top_sku=top["sku"] if top else None,reference_complete=fi<=set(reference_skus))
            if a.get("observation")=="unknown":
                d["decision"]="suggest_for_human" if agreed else "unknown_review"
                if agreed:a["reason"]="独立参考图与 OCR 支持候选 "+explicit+"；保持未知，须人工确认"
            elif a.get("observation")=="visible":
                if agreed:
                    d["decision"]="verified_candidate" if sku==explicit else "corrected_candidate"
                    a["observed"]=explicit
                    a["reason"]="同品牌 SKU：独立参考图及 OCR 规格标记一致；仍待人工复核"
                elif policy=="strict" or (explicit and explicit!=sku) or (decisive and top["sku"]!=sku):
                    d["decision"]="abstain_variant_uncertain"
                    a.update(observation="unknown",observed=None,reason="同品牌规格证据不足或冲突，须人工核查")
                else:
                    d["decision"]="unverified_review_only"
                    a["reason"]="同品牌模型候选尚未获得独立规格证实，须逐格人工复核"
            a["evidence"]=(str(a.get("evidence",""))+"；规格门："+d["decision"]+"；相似差 "+str(margin))[:240]
        details.append(d);result.append(a)
    return result,details
