"""CPU grid-based visual baseline: color + optional Tesseract OCR.
No trained object detector, external calls, plan-label leakage or calibrated confidence.
"""
import collections, concurrent.futures, io, os, re, shutil, subprocess, time
import numpy as np
from PIL import Image, ImageOps
from .engine import cell_box, hsv

def ocr_available(): return bool(shutil.which("tesseract"))

def read_text(patch):
    # Enlarged front-panel crop. Intentionally excludes shelf price labels.
    pic=ImageOps.autocontrast(ImageOps.grayscale(patch))
    if pic.width<280: pic=pic.resize((280,round(pic.height*280/pic.width)))
    b=io.BytesIO();pic.save(b,format="PNG")
    try:
        result=subprocess.run(["tesseract","stdin","stdout","--psm","11","-l","eng"],
            input=b.getvalue(),capture_output=True,timeout=8,env={**os.environ,"OMP_THREAD_LIMIT":"1"})
        if result.returncode: return "",False
        return result.stdout.decode("utf-8",errors="replace").strip()[:300],True
    except (OSError,subprocess.TimeoutExpired): return "",False

def analyze_local(image,rows,products,layout,method="hybrid",closed_scope=False):
    if method not in {"hybrid","color"}: raise ValueError("未知本地方法")
    start=time.perf_counter();image=image.convert("RGB");image.load();W,H=image.size
    groups=collections.defaultdict(list)
    for p in products: groups[p["brand"].upper()].append(p)
    ocr_requested=method=="hybrid"; use_ocr=ocr_requested and ocr_available()
    def work(cell):
        r,c=cell;x,y,w,h=cell_box(r,c,len(rows),len(rows[0]),layout)
        def crop(l,t,rr,b):
            return image.crop((int((x+w*l)*W),int((y+h*t)*H),max(int((x+w*l)*W)+1,int((x+w*rr)*W)),max(int((y+h*t)*H)+1,int((y+h*b)*H))))
        arr=np.asarray(crop(.20,.17,.80,.74).convert("HSV"),dtype=np.float32)/255
        hue,sat,val=arr[:,:,0],arr[:,:,1],arr[:,:,2]
        active=(sat>.36)&(val>.21);dark=float((val<.38).mean())
        scores=[]
        for brand,ps in groups.items():
            scores.append((max(float(((np.minimum(abs(hue-hsv(p["color"])[0]),1-abs(hue-hsv(p["color"])[0]))<.065)&active).mean()) for p in ps),brand))
        scores.sort(reverse=True);score,best=scores[0] if scores else (0,None)
        margin=score-(scores[1][0] if len(scores)>1 else 0)
        color_hint=best if score>=.28 and margin>=.13 else None
        raw,ocr_ok=read_text(crop(.08,.09,.92,.78)) if use_ocr else ("",False)
        words=set(re.findall(r"[A-Z0-9]+",raw.upper()))
        matched=[brand for brand in groups if brand in words]
        ocr_hint=matched[0] if len(matched)==1 else None
        # Strong exact catalog-brand OCR can override a color shift, but conflicting hints are uncertain.
        brand=ocr_hint or color_hint
        obs="unknown";sku=None;reason="没有可靠目录匹配"
        if len(matched)>1:
            brand=None;reason="同一货位 OCR 出现多个品牌"
        elif ocr_hint and color_hint and ocr_hint!=color_hint:
            brand=None;reason="OCR 与颜色冲突，需复核"
        elif not brand and dark>=.82 and float(active.mean())<.10 and not words:
            obs="empty";reason="中央区域暗且低色彩，疑似空位"
        elif brand:
            candidates=groups[brand]
            exact=[p for p in candidates if p["sku"].upper() in raw.upper().split()]
            if len(exact)==1 and ocr_hint: sku=exact[0]["sku"]
            elif closed_scope and len(candidates)==1 and (ocr_hint or not use_ocr or (score>=.50 and margin>=.20 and not words)):
                sku=candidates[0]["sku"]
            elif closed_scope and ocr_hint and "ENERGY" in words:
                energy=[p for p in candidates if p["sku"].endswith("-ENERGY")]
                if len(energy)==1:sku=energy[0]["sku"]
            if sku:
                obs="visible";reason="封闭样本目录匹配" if closed_scope else "OCR 读到目录 SKU"
            else: reason="仅有品牌线索，包装规格或 SKU 无法独立确认"
        return {"row":r,"col":c,"observed":sku,"observation":obs,"score":round(dark if obs=="empty" else score,3),"reason":reason,
                "brand_hint":brand,"ocr_text":raw,"evidence":f"色相覆盖 {score:.0%}，领先差 {margin:.0%}；暗区 {dark:.0%}"+(f"；OCR {'成功' if ocr_ok else '失败'}" if use_ocr else "；未运行 OCR"),
                "ocr_ok":ocr_ok}
    cells=[(r,c) for r,row in enumerate(rows,1) for c in range(1,len(row)+1)]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4 if use_ocr else 1) as pool: raw=list(pool.map(work,cells))
    count=sum(s["ocr_ok"] for s in raw);actual="local_hybrid" if count else "local_color"
    return raw,{"kind":"本地 HSV + OCR" if count else "本地 HSV 色相","provider":actual,
         "elapsed_ms":round((time.perf_counter()-start)*1000),"ocr_cells":count,"total_cells":len(raw),"closed_scope":closed_scope,
         "warning":("仅封闭模拟目录；品牌可见不等同真实 SKU。 " if closed_scope else "上传模式不以品牌推断 SKU，无法确认需人工复核。 ")+("OCR 未运行或失败，使用颜色基线。" if ocr_requested and not count else "预设规则网格、非通用目标检测；分数为色相覆盖或暗区比例，不是概率。")}
