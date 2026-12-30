"""V2.3: bounded visual candidate requests. No plan, truth labels or private keys in prompt.
A one-call image preparation budget, not a promise about provider billing.
Reference mode is strictly for pilot packaging IDs, never production SKU audits.
"""
from collections import Counter, defaultdict
from io import BytesIO
import hashlib,json,math,re,time,uuid
import httpx
from PIL import Image, ImageDraw, ImageOps
from . import cropfusion, gateway

MAX_CELLS=24
MAX_CATALOG=32
MAX_IMAGE_BYTES=65536
SMALL_IMAGE_BYTES=32768
MAX_SIDE=768
MIN_SCORE=.70

def grid_bounds(rows,cols):
    cropfusion.bounds(rows,cols)
    if rows*cols>MAX_CELLS: raise ValueError("节省模式每次最多24格；请缩小巡检范围或选择人工复核。")

def image_budget(rows,cols):
    grid_bounds(rows,cols)
    return SMALL_IMAGE_BYTES if rows*cols<=8 else MAX_IMAGE_BYTES

def bounded_jpeg(image,max_bytes=SMALL_IMAGE_BYTES):
    """Keep content/coordinates; aspect-preserving thumbnail, no artificial detail.
    JPEG byte cap avoids unbounded payload. No claim of a model token cap."""
    img=ImageOps.exif_transpose(image).convert("RGB")
    img.thumbnail((MAX_SIDE,MAX_SIDE),Image.Resampling.LANCZOS)
    for scale in (1,.9,.8):
        candidate=img if scale==1 else img.resize((round(img.width*scale),round(img.height*scale)),Image.Resampling.LANCZOS)
        for quality in (84,76,68,60,52):
            b=BytesIO(); candidate.save(b,format="JPEG",quality=quality,optimize=True)
            payload=b.getvalue()
            if len(payload)<=max_bytes:
                return payload,{"width":candidate.width,"height":candidate.height,"bytes":len(payload),"budget_bytes":max_bytes,"jpeg_quality":quality,"payload_sha256":hashlib.sha256(payload).hexdigest()}
    raise ValueError("照片无法在设定上传预算内编码；请缩小范围或人工复核。")

def compact_sheet(image,rows,cols,layout):
    grid_bounds(rows,cols)
    # Portrait crop per slot with isolated small label band. No expected-SKU labels.
    tw=min(175,MAX_SIDE//cols);th=min(185,MAX_SIDE//rows)
    sheet=Image.new("RGB",(tw*cols,th*rows),(245,248,249));d=ImageDraw.Draw(sheet)
    font=cropfusion._font(13);label_h=20
    for r in range(1,rows+1):
        for c in range(1,cols+1):
            x=(c-1)*tw;y=(r-1)*th
            d.rectangle((x,y,x+tw-1,y+th-1),outline=(18,74,91),width=2)
            d.text((x+5,y+3),f"{r}-{c}",fill=(18,45,60),font=font)
            patch=cropfusion.crop_slot(image,r,c,rows,cols,layout)
            patch=ImageOps.contain(patch,(tw-8,th-label_h-5),Image.Resampling.LANCZOS)
            sheet.paste(patch,(x+(tw-patch.width)//2,y+label_h+(th-label_h-patch.height)//2))
    return sheet

def prepare_catalog(products,scope="sku"):
    if scope not in {"sku","packaging_reference"}:raise ValueError("未知测试口径")
    if not isinstance(products,list) or not 1<=len(products)<=MAX_CATALOG:raise ValueError("候选目录必须为1至32项；请先按门店品类限定范围，禁止静默截断。")
    if any(not isinstance(p,dict) or not isinstance(p.get("sku"),str) or not p["sku"].strip() for p in products):raise ValueError("候选目录 SKU 无效")
    if len({p["sku"] for p in products})!=len(products):raise ValueError("候选目录 SKU 重复")
    mapping={}; catalog=[]
    for i,p in enumerate(sorted(products,key=lambda p:p["sku"]),1):
        code=f"R{i:02d}" if scope=="packaging_reference" else f"P{i:02d}"
        if scope=="packaging_reference" and not p["sku"].startswith("REF-"):raise ValueError("包装参考测试只允许 REF- 编号，不是生产 SKU")
        if scope=="sku" and p["sku"].startswith("REF-"):raise ValueError("包装参考编号不得用于 SKU 识别")
        mapping[code]=p["sku"]
        name=str(p.get("name") or "").strip()
        brand=str(p.get("brand") or "").strip()
        desc=str(p.get("description") or "").strip()
        # Explicit actual identity retained, including exact SKU (for SKU mode).
        if scope=="packaging_reference":
            desc=desc.replace("测试编号，非厂家SKU。","").replace("测试编号，非厂家SKU","")
            desc="匹配包装类型（颜色、可见文字、图案），不是厂家条码；"+desc
        else:desc="原商品编号："+p["sku"]+"；"+desc
        # Refuse overlarge records instead of truncating meaningful spec.
        if len(name)>180 or len(brand)>100 or len(desc)>380:raise ValueError("目录描述超预算；请人工精简且保留规格")
        catalog.append({"sku":code,"name":name,"brand":brand,"description":desc})
    encoded=json.dumps(catalog,ensure_ascii=False,separators=(",",":"))
    if len(encoded.encode())>16000:raise ValueError("目录字节数超预算")
    return encoded,mapping

def _index(items,rows,cols):
    out=defaultdict(list);bad=0
    for v in items if isinstance(items,list) else []:
        if not isinstance(v,dict):bad+=1;continue
        r,c=v.get("row"),v.get("col")
        if type(r)!=int or type(c)!=int or not (1<=r<=rows and 1<=c<=cols):bad+=1;continue
        out[r,c].append(v)
    return out,bad

def decode(items,mapping,rows,cols):
    # Cloud candidates still need host validation; never promote raw/unknown or empty.
    by,bad=_index(items,rows,cols)
    reasons=Counter();result=[]
    for r in range(1,rows+1):
        for c in range(1,cols+1):
            vs=by[r,c];v=vs[0] if len(vs)==1 else {};score=v.get("score");key=v.get("observed")
            status=v.get("observation");valid=type(score) in (int,float) and math.isfinite(score) and 0<=score<=1
            if not vs:gate="missing_cell"
            elif len(vs)>1:gate="duplicate_cell"
            elif not valid:gate="invalid_score"
            elif status=="empty":gate="empty_requires_human"
            elif status=="unknown":gate="model_unknown"
            elif status!="visible":gate="invalid_status"
            elif not isinstance(key,str) or key not in mapping:gate="outside_catalog"
            elif score<MIN_SCORE:gate="low_score"
            else:gate="candidate"
            reasons[gate]+=1
            result.append({"row":r,"col":c,"observation":"visible" if gate=="candidate" else "unknown","observed":mapping[key] if gate=="candidate" else None,"score":score if valid else None,"reason":gate+"；"+str(v.get("reason") or "")[:160],"gate":gate})
    return result,{"gate_counts":dict(reasons),"out_of_grid":bad}

def diagnose(raw,filtered,mapping,rows,cols):
    # Distinguish model refusal, invalid ids, low scores, omissions and cloud/host downgrades.
    raw_dec,raw_stats=decode(raw,mapping,rows,cols)
    counts=Counter()
    for a,b in zip(raw_dec,filtered):
        if a["observation"]=="visible" and b["observation"]=="unknown":counts["cloud_or_host_removed_candidate"]+=1
        if a["observation"]=="visible" and b["observation"]=="visible" and a["observed"]!=b["observed"]:counts["candidate_changed"]+=1
    return {"raw_gate_counts":raw_stats["gate_counts"],"raw_out_of_grid":raw_stats["out_of_grid"],**counts}

def request(sheet,rows,cols,products,*,scope="sku",client=None):
    grid_bounds(rows,cols)
    payload,imgmeta=bounded_jpeg(sheet,image_budget(rows,cols))
    catalog,mapping=prepare_catalog(products,scope)
    cfg=gateway.config("STORELENS_DIFY")
    if not cfg["configured"] or cfg["binding"]!="unified":raise ValueError("节省模式需配置统一 Dify API")
    base=gateway.checked_base(cfg);user="storelens-"+uuid.uuid4().hex;headers={"Authorization":"Bearer "+cfg["key"]}
    start=time.perf_counter();close=client is None
    try:
        client=client or httpx.Client(timeout=95,follow_redirects=False)
        r=client.post(base+"/files/upload",headers=headers,data={"user":user},files={"file":("compact.jpg",payload,"image/jpeg")})
        r.raise_for_status();file_id=r.json()["id"]
        if not isinstance(file_id,str) or not file_id:raise ValueError("文件 ID 无效")
        body={"inputs":{"packet":"","shelf_image":{"type":"image","transfer_method":"local_file","upload_file_id":file_id},"catalog_json":catalog,"grid":f"{rows}x{cols}"},"response_mode":"blocking","user":user}
        r=client.post(base+"/workflows/run",headers=headers,json=body);r.raise_for_status()
        data=r.json()["data"];outputs=gateway.response_outputs(data,"result_json",unified=True)
        result=outputs["result_json"]
        if isinstance(result,str):result=json.loads(re.sub(r"^[`~]{3}(?:json)?\s*|\s*[`~]{3}$","",result.strip(),flags=re.I))
        if not isinstance(result,dict) or not isinstance(result.get("observations"),list):raise ValueError("视觉返回结构无效")
        raw=outputs.get("raw_observations",{})
        if isinstance(raw,str):
            try:raw=json.loads(raw)
            except ValueError:raw={}
        raw=raw.get("observations",[]) if isinstance(raw,dict) else []
        candidates,stats=decode(result["observations"],mapping,rows,cols)
        diag=diagnose(raw,candidates,mapping,rows,cols)
        meta={"kind":"Dify V2.3 紧凑候选识别","binding":"unified","scope":scope,"image":imgmeta,"catalog_bytes":len(catalog.encode()),"candidate_count":len(mapping),"call_budget":1,"workflow_calls":1,"elapsed_ms":round((time.perf_counter()-start)*1000),"total_tokens":data.get("total_tokens"),"cost_usd":None,"raw_available":bool(raw),"diagnostics":{**stats,**diag},"warning":"候选必须逐格人工复核；包装参考结果不是实际 SKU，token 由服务报告、费用未知。"}
        # Private model raw records remain separate from public aggregate, only bounded reason fields.
        meta["raw_observations"]=[{k:x.get(k) for k in ("row","col","observation","observed","score","reason")} for x in raw[:MAX_CELLS] if isinstance(x,dict)]
        return candidates,meta
    except httpx.HTTPStatusError as e:raise ValueError(f"统一 Dify API HTTP {e.response.status_code}；不重试、不返回替代数据") from None
    except (httpx.HTTPError,KeyError,TypeError,json.JSONDecodeError,AttributeError):raise ValueError("Dify 请求或输出结构失败；不重试、不返回替代数据") from None
    finally:
        if close and client is not None:client.close()

# Local gallery retrieval is advisory only. Similarity thresholds are development
# heuristics, not calibrated probabilities. A complete gallery is required for
# suggested IDs; this does not certify that an unseen item is absent.
ADVICE_MIN_SIM=.75
ADVICE_MIN_MARGIN=.075

def rank_patches(patches,products,gallery):
    """Same reference descriptor as existing local SKU gallery; no model calls."""
    from . import reference
    start=time.perf_counter();known={p["sku"] for p in products};bank={}
    for sku,images in gallery.items():
        if sku not in known:continue
        feats=[reference.descriptor(x) for x in images[:4]]
        feats=[f for f in feats if f is not None]
        if feats:bank[sku]=feats
    result=[]
    for r,c,img in patches:
        d=reference.descriptor(img)
        scores=sorted([{"sku":sku,"similarity":round(max(reference.similarity(d,v) for v in feats),4)} for sku,feats in bank.items()],key=lambda x:(-x["similarity"],x["sku"])) if d is not None else []
        result.append({"row":r,"col":c,"ranked":scores})
    return result,{"reference_skus":sorted(bank),"reference_images":sum(len(x) for x in bank.values()),"gallery_complete":set(bank)==known,"elapsed_ms":round((time.perf_counter()-start)*1000),"external_calls":0,"algorithm":"HSV spatial histogram intersection"}

def advisory_details(candidates,ranked,stats):
    by={(x["row"],x["col"]):x["ranked"] for x in ranked}
    details=[]
    for a in candidates:
        key=(a["row"],a["col"]); scores=by.get(key,[])
        top=scores[0] if len(scores)>=2 else None;runner=scores[1] if len(scores)>=2 else None
        margin=round(top["similarity"]-runner["similarity"],4) if top and runner else None
        clear=bool(stats.get("gallery_complete") and top and margin>=ADVICE_MIN_MARGIN and top["similarity"]>=ADVICE_MIN_SIM)
        suggestion=top["sku"] if clear and a.get("observation")=="unknown" else None
        decision="local_hint_review_only" if suggestion else "local_low_evidence" if a.get("observation")=="unknown" else "local_model_candidate_review"
        details.append({"row":key[0],"col":key[1],"ranked":scores[:3],"decision":decision,"suggested_sku":suggestion,"margin":margin,"min_similarity":ADVICE_MIN_SIM,"min_margin":ADVICE_MIN_MARGIN,"reference_complete":bool(stats.get("gallery_complete"))})
    return details

def analyze(image,rows,products,layout,gallery,client=None):
    R,C=len(rows),len(rows[0]);grid_bounds(R,C)
    # All product identities independent of plan positions are transmitted.
    # Local reference photos NEVER sent to Dify.
    candidate,meta=request(compact_sheet(image,R,C,layout),R,C,products,scope="sku",client=client)
    patches=[(r,c,cropfusion.crop_slot(image,r,c,R,C,layout)) for r in range(1,R+1) for c in range(1,C+1)]
    ranking,stats=rank_patches(patches,products,gallery)
    meta.update(reference_details=advisory_details(candidate,ranking,stats),reference_stats=stats,
                warning="一次紧凑 Dify 请求；参考图库仅在本机提供人工复核线索。所有候选均未确认，不能自动确认 SKU 或缺货。")
    return candidate,meta

def analyze_local(image,rows,products,layout,gallery):
    """Local-first alternative: no network, no automatic observations."""
    R,C=len(rows),len(rows[0]);grid_bounds(R,C);prepare_catalog(products,scope="sku")
    patches=[(r,c,cropfusion.crop_slot(image,r,c,R,C,layout)) for r in range(1,R+1) for c in range(1,C+1)]
    ranking,stats=rank_patches(patches,products,gallery)
    raw=[{"row":r,"col":c,"observation":"unknown","observed":None,"score":None,"reason":"本地图库只提供复核线索，未进行模型识别"} for r,c,_ in patches]
    return raw,{"kind":"本地图库候选 · 零外部调用","workflow_calls":0,"total_tokens":0,"cost_usd":None,
                "reference_details":advisory_details(raw,ranking,stats),"reference_stats":stats,
                "warning":"未向外部模型上传照片或参考图；相似度只提供候选线索，所有货位须人工复核。"}
