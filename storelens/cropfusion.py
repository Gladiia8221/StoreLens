"""Independent slot crops and conservative local evidence / model fusion.

No plan SKU, labels or expected stock are passed to the recognizer. Contact-sheet
labels contain coordinates only. OCR/appearance is a reject gate, not an oracle.
"""
from __future__ import annotations
import concurrent.futures, math, re, time
from PIL import Image, ImageDraw, ImageFont, ImageOps
import numpy as np
from .engine import cell_box
from .localvision import read_text, ocr_available

def bounds(rows,cols):
    if type(rows) is not int or type(cols) is not int or not (1<=rows<=6 and 1<=cols<=12):
        raise ValueError("货架尺寸须为 1–6 层 × 1–12 位")

def crop_slot(image,r,c,rows,cols,layout,inner=(.035,.025,.965,.855)):
    bounds(rows,cols)
    if not (1<=r<=rows and 1<=c<=cols):raise ValueError("货位超出范围")
    x,y,w,h=cell_box(r,c,rows,cols,layout);W,H=image.size
    l,t,rr,b=inner
    x0=max(0,round((x+w*l)*W));y0=max(0,round((y+h*t)*H))
    x1=min(W,max(x0+1,round((x+w*rr)*W)));y1=min(H,max(y0+1,round((y+h*b)*H)))
    return image.crop((x0,y0,x1,y1)).convert("RGB")

def _font(size):
    try:return ImageFont.truetype("DejaVuSans-Bold.ttf",size)
    except OSError:return ImageFont.load_default()

def contact_sheet(image,rows,cols,layout):
    """Grid-preserving mosaic; crop first, label in separate band, no neighbor pixel padding."""
    bounds(rows,cols)
    tw=min(270, max(105, 1536//cols));th=min(300,max(125,1536//rows))
    pad=max(3,tw//35);band=max(20,min(30,th//9))
    sheet=Image.new("RGB",(tw*cols,th*rows),(230,234,238));d=ImageDraw.Draw(sheet)
    ft=_font(max(13,band-8))
    for r in range(1,rows+1):
        for c in range(1,cols+1):
            x,y=(c-1)*tw,(r-1)*th
            d.rectangle((x+pad,y+pad,x+tw-pad-1,y+band+pad-1),fill=(16,61,78))
            d.text((x+pad+6,y+pad+2),f"{r}-{c}",fill="white",font=ft)
            patch=crop_slot(image,r,c,rows,cols,layout)
            # Keep aspect ratio; white/gray margins make the crop's content boundary explicit.
            patch=ImageOps.contain(patch,(tw-2*pad,th-band-2*pad),Image.Resampling.LANCZOS)
            sheet.paste(patch,(x+(tw-patch.width)//2,y+band+pad+(th-band-2*pad-patch.height)//2))
            d.rectangle((x+pad-1,y+band+pad-1,x+tw-pad,y+th-pad),outline=(119,144,156),width=1)
    return sheet

def local_evidence(image,rows,cols,products,layout,read_ocr=True):
    """Measure occupancy features on independent crops. OCR exact token matches only."""
    bounds(rows,cols);start=time.perf_counter()
    brands={str(p["brand"]).upper():p["brand"] for p in products}
    skus={p["sku"].upper():p["sku"] for p in products};available=read_ocr and ocr_available()
    def work(rc):
        r,c=rc
        patch=crop_slot(image,r,c,rows,cols,layout,(.12,.08,.88,.82))
        core=np.asarray(patch.convert("HSV"),dtype=np.float32)/255.
        sat,val=core[:,:,1],core[:,:,2]
        dark=float((val<.36).mean());color=float(((sat>.38)&(val>.24)).mean())
        gray=np.asarray(patch.convert("L").resize((128,128)),dtype=np.float32)/255.
        edge=float((np.abs(np.diff(gray,axis=0))>.085).mean()/2+(np.abs(np.diff(gray,axis=1))>.085).mean()/2)
        text,ok=read_text(patch) if available else ("",False)
        words=set(re.findall(r"[A-Z0-9]+",text.upper()))
        # Match complete SKU strings, including hyphenated SKU forms, not fragments/prefixes.
        found=[sku for key,sku in skus.items() if re.search(r"(?<![A-Z0-9_-])"+re.escape(key)+r"(?![A-Z0-9_-])",text.upper())]
        found_brands=[name for key,name in brands.items() if key in words]
        # An empty candidate must meet all appearance checks and have a functioning OCR pass,
        # plus no text token of >=3 letters. A dark product may still look empty: retain human review.
        readable=any(re.fullmatch(r"[A-Z]{3,}[0-9]*",w) for w in words)
        empty_support=bool(ok and dark>=.76 and color<=.12 and edge<=.055 and not readable and not found)
        return {"row":r,"col":c,"ocr_text":text,"ocr_ok":bool(ok),"brands":sorted(found_brands),"skus":sorted(found),"dark":round(dark,4),"color":round(color,4),"edge":round(edge,4),
         "empty_support":empty_support,"readable_text":readable}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4 if available else 1) as pool:
        out=list(pool.map(work,[(r,c) for r in range(1,rows+1) for c in range(1,cols+1)]))
    return out,{"ocr_available":bool(available),"ocr_ok_cells":sum(e["ocr_ok"] for e in out),"elapsed_ms":round((time.perf_counter()-start)*1000)}

def fuse(raw,evidence,rows,cols,products):
    """Veto-only gate: never upgrade unknown, invent a SKU or confirm physical inventory."""
    bounds(rows,cols)
    known={p["sku"]:p for p in products}
    def index(items):
        out={}
        for v in items if isinstance(items,list) else []:
            if not isinstance(v,dict):continue
            r,c=v.get("row"),v.get("col")
            if type(r) is not int or type(c) is not int or not (1<=r<=rows and 1<=c<=cols):continue
            out[(r,c)]=v if (r,c) not in out else None
        return out
    by=index(raw);ev=index(evidence);result=[]
    for r in range(1,rows+1):
        for c in range(1,cols+1):
            model=by.get((r,c)) or {};e=ev.get((r,c)) or {}
            obs=model.get("observation");sku=model.get("observed");score=model.get("score");why=model.get("reason","")
            valid=type(score) in (float,int) and math.isfinite(score) and .70<=score<=1
            gate="pass"
            if obs not in ("visible","empty","unknown") or obs in ("visible","empty") and not valid:
                obs="unknown";gate="invalid_candidate"
            elif obs=="visible":
                if not isinstance(sku,str) or sku not in known:obs="unknown";gate="outside_catalog"
                elif e.get("skus") and set(e["skus"])!={sku}:obs="unknown";gate="ocr_sku_conflict"
                elif e.get("brands") and {x.upper() for x in e["brands"]}!={known[sku]["brand"].upper()}:
                    obs="unknown";gate="ocr_brand_conflict"
                elif e.get("empty_support"):obs="unknown";gate="appearance_empty_conflict"
            elif obs=="empty":
                if not e.get("empty_support"):obs="unknown";gate="empty_evidence_insufficient"
            else:gate="model_unknown"
            if obs!="visible":sku=None
            if not valid:score=None
            explanations={"pass":"模型候选通过独立拒识校验，仍须人工复核","invalid_candidate":"模型输出无效、缺失、重复或低置信","outside_catalog":"非目录 SKU","ocr_sku_conflict":"OCR SKU 与模型冲突","ocr_brand_conflict":"OCR 品牌与模型冲突","appearance_empty_conflict":"模型商品与独立空位特征冲突","empty_evidence_insufficient":"空位候选缺少 OCR/外观双重独立证据","model_unknown":"模型拒识"}
            reason=explanations[gate]+("；原始观察："+str(why)[:70] if why else "")
            result.append({"row":r,"col":c,"observation":obs,"observed":sku,"score":score,"reason":reason,"ocr_text":str(e.get("ocr_text",""))[:300],
              "brand_hint":", ".join(e.get("brands",[])),
              "evidence":f"拒识门：{gate}；OCR {'可用' if e.get('ocr_ok') else '不可用'}；暗区 {e.get('dark','—')}；彩色区 {e.get('color','—')}；边缘 {e.get('edge','—')}","gate":gate})
    return result
