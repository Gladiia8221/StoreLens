"""Deterministic audit rules independent from image-recognition providers."""
from __future__ import annotations
import collections, colorsys, io, math
from PIL import Image
import numpy as np

CATALOG = [
 {"sku":"MINTA-330","name":"薄荷气泡水 330ml","brand":"Minta","color":"#25A891","price":5.5,"description":"青绿色包装，正面 MINTA"},
 {"sku":"NOVA-330","name":"经典可乐 330ml","brand":"Nova","color":"#225DA2","price":4.5,"description":"蓝色包装，正面 NOVA"},
 {"sku":"SUNVA-330","name":"橙味汽水 330ml","brand":"Sunva","color":"#E79935","price":5.0,"description":"橙色包装，正面 SUNVA"},
 {"sku":"LUMA-330","name":"葡萄气泡水 330ml","brand":"Luma","color":"#8756A9","price":5.5,"description":"紫色包装，正面 LUMA"},
 {"sku":"RUBI-330","name":"莓果苏打 330ml","brand":"Rubi","color":"#CB485F","price":5.0,"description":"红色包装，正面 RUBI"},
]
M,N,S,L,R=[p["sku"] for p in CATALOG]
PLAN_ROWS=[[M,M,M,N,N,N,S,S],[S,S,L,L,L,R,R,R],[M,M,N,N,S,S,L,R]]
ACTUAL_ROWS=[[M,M,M,N,N,N,S,S],[S,None,L,L,R,R,R,R],[M,M,N,"UNKNOWN",S,None,L,R]]
# Cell region in normalized image coordinates. Full image is an aligned 3x8 synthetic bay.
LAYOUT={"left":0.035,"top":0.04,"right":0.965,"bottom":0.96}
DEMO_STORE={"id":"demo-hz-01","name":"星桥便利 · 湖滨店","location":"杭州 · 模拟门店","type":"便利店"}
DEMO_PLAN={"id":"demo-plan","store_id":DEMO_STORE["id"],"name":"饮料标准陈列 · 3层8位","rows":PLAN_ROWS}

def validate_rows(rows, known):
    if not isinstance(rows,list) or not 1<=len(rows)<=6: raise ValueError("陈列层数应为 1–6")
    n=len(rows[0]) if isinstance(rows[0],list) else 0
    if not 1<=n<=12 or any(not isinstance(row,list) or len(row)!=n for row in rows):
        raise ValueError("每层需要相同的 1–12 个货位")
    if any(s not in known for row in rows for s in row): raise ValueError("陈列方案包含未登记商品")
    return rows

def cell_box(row,col,rows,cols,layout=None):
    l=layout or LAYOUT
    w=(l["right"]-l["left"])/cols; h=(l["bottom"]-l["top"])/rows
    return [round(l["left"]+(col-1)*w,5),round(l["top"]+(row-1)*h,5),round(w,5),round(h,5)]

def hsv(hexval):
    a=hexval.lstrip('#')
    return colorsys.rgb_to_hsv(*(int(a[i:i+2],16)/255 for i in (0,2,4)))

def color_observations(image:Image.Image, rows, products):
    """Actual CPU deterministic HSV baseline. Calibrated synthetic photo only.
    Does not attempt general real-world SKU detection."""
    if len(rows)!=3 or len(rows[0])!=8: raise ValueError("校准基线仅支持内置 3×8 样本")
    img=np.array(image.convert("HSV"),dtype=np.float32)
    H,W=img.shape[:2]
    out=[]
    for rn,row in enumerate(rows,1):
        for cn,_expected in enumerate(row,1):
            x,y,w,h=cell_box(rn,cn,len(rows),len(row))
            # Center crop excludes shelf rail and neighboring cells.
            patch=img[int((y+h*.19)*H):int((y+h*.72)*H),int((x+w*.23)*W):int((x+w*.77)*W)]
            sat=patch[:,:,1]/255; val=patch[:,:,2]/255; hue=patch[:,:,0]/255
            active=(sat>.34)&(val>.23)
            scores=[]
            for p in products:
                t=hsv(p["color"])[0]
                distance=np.minimum(abs(hue-t),1-abs(hue-t))
                scores.append((float(((distance<.047)&active).mean()),p["sku"]))
            scores.sort(reverse=True)
            best,sku=scores[0] if scores else (0,None)
            dark=float((val<.29).mean())
            if best>=.32 and (len(scores)<2 or best-scores[1][0]>.13):
                status="visible"; reason="受控样本色相匹配"; conf=round(best,3)
            elif dark>.72:
                status="empty"; sku=None; reason="受控样本暗色背景，疑似空位"; conf=round(dark,3)
            else:
                status="unknown"; sku=None; reason="目录无可靠颜色匹配"; conf=None
            out.append({"row":rn,"col":cn,"observed":sku,"observation":status,"score":conf,"reason":reason})
    return out

def normalize_observations(raw, rows, products, provider, layout=None):
    known={p["sku"] for p in products}
    indexed={}
    if not isinstance(raw,list): raise ValueError("无法识别模型响应中的 observations 数组")
    for item in raw:
        if not isinstance(item,dict): continue
        r,c=item.get("row"),item.get("col")
        if type(r)!=int or type(c)!=int or not 1<=r<=len(rows) or not 1<=c<=len(rows[r-1]): continue
        if (r,c) in indexed:
            indexed[(r,c)]={"observation":"unknown","reason":"重复货位，需人工复核"}
        else: indexed[(r,c)]=item
    results=[]
    for r,row in enumerate(rows,1):
        for c,expected in enumerate(row,1):
            candidate=indexed.get((r,c),{})
            obs=candidate.get("observation","unknown"); sku=candidate.get("observed")
            score=candidate.get("score")
            if not isinstance(obs,str) or obs not in {"visible","empty","unknown"} or (obs=="visible" and (not isinstance(sku,str) or sku not in known)): obs="unknown"
            if obs in {"visible","empty"} and provider in {"vision_api","dify_api","dify_replay","dify_fused","dify_fused_replay","dify_reference","dify_reference_replay","dify_budget"} and (score is None or type(score) not in (float,int) or not math.isfinite(score) or not .70<=score<=1): obs="unknown"
            if provider=="dify_budget" and obs=="empty":obs="unknown"
            if obs!="visible": sku=None
            if type(score) not in (float,int) or not math.isfinite(score) or not 0<=score<=1: score=None
            status="match" if obs=="visible" and sku==expected else "misplaced" if obs=="visible" else "suspected_gap" if obs=="empty" else "unknown"
            results.append({"id":f"{r}-{c}","row":r,"col":c,"expected":expected,"observed":sku,"observation":obs,
                     "status":status,"score":score,"reason":str(candidate.get("reason") or "未得到可靠观察，需人工复核")[:160],
                     "brand_hint":str(candidate.get("brand_hint") or "")[:60],"ocr_text":str(candidate.get("ocr_text") or "")[:300],"evidence":str(candidate.get("evidence") or "")[:240],"box":cell_box(r,c,len(rows),len(row),layout),"reviewed":False,"note":""})
    return results

def review_slot(slot, observation, sku, note, known):
    if observation not in {"visible","empty","unknown"}: raise ValueError("无效复核结果")
    if observation=="visible" and sku not in known: raise ValueError("请从商品目录选择有效 SKU")
    slot=dict(slot)
    slot.update(observation=observation,observed=sku if observation=="visible" else None,
                status=("match" if sku==slot["expected"] else "misplaced") if observation=="visible" else ("confirmed_gap" if observation=="empty" else "unknown"),
                reviewed=True,note=str(note or "")[:240])
    return slot

def metrics(slots,products):
    total=len(slots); counts=collections.Counter(s["status"] for s in slots)
    known={p["sku"]:p for p in products}
    brands=collections.Counter()
    observed_count=0
    for s in slots:
        if s["observation"]=="visible" and s["observed"] in known:
            brands[known[s["observed"]]["brand"]]+=1;observed_count+=1
        elif s["observation"]=="unknown":
            brands["未识别/未确认"]+=1
    denom=sum(brands.values())
    shares=[{"brand":b,"count":n,"percent":round(n/denom*100,1) if denom else 0} for b,n in brands.most_common()]
    reviewed=sum(s["reviewed"] for s in slots)
    return {"total":total,"match":counts["match"],"misplaced":counts["misplaced"],"gaps":counts["suspected_gap"]+counts["confirmed_gap"],
            "confirmed_gaps":counts["confirmed_gap"],"unknown":counts["unknown"],"reviewed":reviewed,"observed":observed_count,
            "compliance":round(counts["match"]/total*100,1) if total else 0,
            "availability":round((counts["match"]+counts["misplaced"])/total*100,1) if total else 0,
            "shares":shares,"share_denominator":denom}

def make_tasks(audit):
    if not all(s["reviewed"] for s in audit["slots"]): raise ValueError("所有货位必须先完成复核")
    tasks=[]
    for s in audit["slots"]:
        if s["status"]=="match": continue
        kind,title,priority={"confirmed_gap":("restock","补货复核","高"),"misplaced":("reset","恢复标准陈列","中"),"unknown":("recheck","现场重新确认","中")}[s["status"]]
        tasks.append({"id":audit["id"]+"-"+s["id"],"audit_id":audit["id"],"store_name":audit["store"]["name"],"slot_id":s["id"],
           "title":title,"type":kind,"priority":priority,"expected":s["expected"],"observed":s["observed"],
           "note":s["note"] or s["reason"],"status":"待处理","created_at":audit.get("created_at","")})
    return tasks

# Separate reference catalog for the AI-generated, photorealistic simulated shelf.
# The three package variants must not be collapsed into one SKU.
PHOTO_CATALOG=[]
for variant,suffix,form in [("罐装汽水","CAN","易拉罐，330ml"),("瓶装饮料","PET","透明 PET 瓶，330ml"),("能量饮料","ENERGY","细长易拉罐，330ml，Energy")]:
    for p in CATALOG:
        pp=dict(p);pp.update(sku=p["brand"].upper()+"-"+suffix,name=p["brand"]+" "+variant+" 330ml",description=p["description"]+"；"+form,price=None)
        PHOTO_CATALOG.append(pp)
def code(brand,variant): return brand+"-"+variant
PHOTO_EXPECTED=[
 [code(x,"CAN") for x in ["MINTA","NOVA","SUNVA","RUBI","LUMA","MINTA","NOVA","SUNVA"]],
 [code(x,"PET") for x in ["MINTA","NOVA","SUNVA","LUMA","RUBI","RUBI","MINTA","NOVA"]],
 [code(x,"ENERGY") for x in ["LUMA","RUBI","NOVA","MINTA","NOVA","SUNVA","LUMA","RUBI"]]]
PHOTO_ACTUAL=[
 [code(x,"CAN") for x in ["MINTA","NOVA","SUNVA","LUMA","RUBI","MINTA","NOVA","SUNVA"]],
 [code(x,"PET") if x else None for x in ["MINTA","NOVA","SUNVA","LUMA",None,"RUBI","MINTA","SUNVA"]],
 [code(x,"ENERGY") if x else None for x in ["LUMA","RUBI",None,"MINTA","NOVA","SUNVA","LUMA","RUBI"]]]
PHOTO_STORE={"id":"demo-sh-01","name":"星桥便利 · 徐汇店","location":"上海 · 虚构示范门店","type":"便利店"}
PHOTO_PLAN={"id":"photo-plan","store_id":PHOTO_STORE["id"],"name":"饮料陈列检查 · 3层8位","rows":PHOTO_EXPECTED}
PHOTO_LAYOUT={"left":.045,"top":.015,"right":.975,"bottom":.99}
def photo_observations():
    return [{"row":r,"col":c,"observation":"visible" if sku else "empty","observed":sku,
             "score":None,"reason":"生成式模拟货架 · 人工样本标注回放，不是在线 AI 推理"}
             for r,row in enumerate(PHOTO_ACTUAL,1) for c,sku in enumerate(row,1)]
