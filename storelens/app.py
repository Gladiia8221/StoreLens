from __future__ import annotations
import os,uuid,datetime,json,io,re,copy,csv,html
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException,UploadFile,File,Form,Query,Request
from fastapi.responses import FileResponse,Response,JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel,Field,StrictBool,StrictInt,ConfigDict
from PIL import Image,ImageOps,UnidentifiedImageError
from . import db,vision,localvision,dify,reference,advisor,gateway,vision_budget,auth,layout as layout_engine
from .eval_cases import cases
from . import agent, agent_demo, knowledge, pilot, sfa, sfa_demo, dms, dms_demo, tpm, tpm_demo, decision
from typing import Literal
from .engine import *

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/"fixtures"
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")
def ident():return uuid.uuid4().hex[:12]
def problem(msg,status=400):raise HTTPException(status_code=status,detail=msg)
def require(d,kind,i):
    o=db.get(d,kind,i)
    if not o:problem("记录不存在",404)
    return o
def public_config():
    cfg=vision.config();enabled=auth.allow_model();integration=gateway.public_status() if enabled else {"binding":"disabled","vision_configured":False,"decision_configured":False,"status":"disabled_in_enterprise"};return {"configured":bool(cfg["configured"] and enabled),"ocr_available":localvision.ocr_available(),"dify_configured":bool(dify.config()["configured"] and enabled),"agent_configured":bool(agent.config()["configured"] and enabled),"model":cfg["model"] if enabled else "","api_status":"已配置，尚需实际调用验证" if cfg["configured"] and enabled else "未配置或企业模式禁用","dify_integration":integration}
def summary(a):
    return {k:a[k] for k in ["id","created_at","store","plan","source","status","photo","metrics","provider"]}
def persist(d,a):
    a["metrics"]=metrics(a["slots"],a["products"])
    db.upsert(d,"audit",a["id"],a)
def audit_obj(store,plan,products,photo,source,provider,raw,layout,meta):
    return {"id":ident(),"created_at":now(),"store":store,"plan":plan,"products":products,"photo":photo,"source":source,"provider":provider,
        "status":"待复核","slots":normalize_observations(raw,plan["rows"],products,provider,layout),"meta":meta,"layout":layout}
def demo(d,kind):
    if kind=="photo":
        a=audit_obj(PHOTO_STORE,PHOTO_PLAN,PHOTO_CATALOG,"/fixtures/simulated_store.png","生成式模拟照片 · 标注回放","fixture_replay",photo_observations(),PHOTO_LAYOUT,{"kind":"人工标注回放","warning":"由生成图片构造的场景，不是实地拍摄或线上视觉推理"})
    elif kind=="calibration":
        import time
        start=time.perf_counter();obs=color_observations(Image.open(FIX/"calibrated_shelf.jpg"),PLAN_ROWS,CATALOG)
        a=audit_obj(DEMO_STORE,DEMO_PLAN,CATALOG,"/fixtures/calibrated_shelf.jpg","原创合成样本 · 实时 HSV 基线","calibration",obs,LAYOUT,{"kind":"CPU HSV 实时运算","elapsed_ms":round((time.perf_counter()-start)*1000),"warning":"仅支持受控合成货架；不适用于通用实拍照片"})
    elif kind in {"reference-photo","reference-controlled"}:
        key="variant_"+kind[10:];folder=ROOT/"benchmark"/"reference"
        case=json.loads((folder/(key+"_manifest.json")).read_text(encoding="utf8"))
        replay=json.loads((folder/(key+"_advisory.json")).read_text(encoding="utf8"))
        gallery=json.loads((folder/"gallery.json").read_text(encoding="utf8"))
        products=[{**p,"references":["/fixtures/"+f for f in gallery.get(p["sku"],[])],"reference":"/fixtures/"+gallery[p["sku"]][0]} if p["sku"] in gallery else p for p in case["catalog"]]
        name="同品牌多规格 · "+("生成照片" if key=="variant_photo" else "受控渲染")
        store={**PHOTO_STORE,"name":"星桥便利 · "+name,"id":"reference-sim-"+key}
        plan={"id":kind,"store_id":store["id"],"name":name,"rows":case["plan"]}
        a=audit_obj(store,plan,products,"/fixtures/"+case["file"],"原创模拟样本 · Dify + 参考图库实测回放","dify_reference_replay",replay["observations"],case["layout"],
            {"kind":"Dify 裁切 + OCR + 参考图库辅助复核","warning":"回放实测候选，未运行新模型；相似度非概率，未知候选不自动转为可见；须逐格复核。",**{k:v for k,v in replay.items() if k!="observations"}})
    elif kind in {"crop-clearcase","crop-controlled"}:
        key=kind[5:];folder=ROOT/"benchmark"/"crop"
        case=json.loads((folder/(key+"_manifest.json")).read_text(encoding="utf8"))
        replay=json.loads((folder/(key+"_fused.json")).read_text(encoding="utf8"))
        name="模拟货架 · 同品牌多规格" if key=="clearcase" else "受控渲染 · 深色商品"
        store={**PHOTO_STORE,"name":"星桥便利 · "+name,"id":"crop-sim-"+key}
        plan={"id":kind,"store_id":store["id"],"name":name,"rows":case["plan"]}
        a=audit_obj(store,plan,case["catalog"],"/fixtures/"+case["file"],"原创模拟样本 · Dify 裁切实测 + 本地拒识回放","dify_fused_replay",replay["observations"],case["layout"],
            {"kind":"gpt-4o-mini 裁切实测 + 本地 OCR/外观拒识","warning":"已保存模型输出及本地校验回放，不发起模型请求；非真实门店。拒识不代表缺货，全部格位须人工复核。",**{k:replay[k] for k in ("pre_fusion_observations","local_evidence","evidence_stats")}})
    elif kind in {"dify-warm","dify-cool"}:
        key=kind[5:];case=cases()[key]
        store={**PHOTO_STORE,"name":"星桥便利 · "+case["name"],"id":"dify-sim-"+key}
        plan={"id":kind,"store_id":store["id"],"name":case["name"],"rows":case["rows"]}
        raw=json.loads((ROOT/"benchmark"/"dify"/(key+"_v2_result.json")).read_text(encoding="utf8"))
        checked=json.loads(raw["result_json"])
        a=audit_obj(store,plan,case["products"],"/fixtures/"+case["file"],"模拟货架 · Dify 控制台实测回放","dify_replay",checked["observations"],case["layout"],
            {"kind":"gpt-4o-mini · 已保存控制台结果","warning":"本次为真实模型测试结果回放，不发起新推理；模拟照片非真实门店。实测发现高置信错判及错误空位，必须逐格人工复核。","validation_summary":checked["validation_summary"],"raw_observations":raw["raw_observations"]["observations"]})
    elif kind.startswith("vision-") and kind[7:] in cases():
        key=kind[7:];case=cases()[key]
        products=case["products"];store={**PHOTO_STORE,"name":"星桥便利 · "+case["name"],"id":"sim-"+key}
        plan={"id":"vision-"+key,"store_id":store["id"],"name":case["name"],"rows":case["rows"]}
        raw,meta=localvision.analyze_local(Image.open(FIX/case["file"]),plan["rows"],products,case["layout"],closed_scope=True)
        a=audit_obj(store,plan,products,"/fixtures/"+case["file"],"模拟货架 · "+meta["kind"]+" 实时运算",meta["provider"],raw,case["layout"],meta)
    else:problem("未知样本")
    persist(d,a);d.commit();return a
def seed_current_tenant():
    with db.connect() as d:
        db.seed(d)
        for doc in knowledge.builtin_documents():
            if not db.get(d,"knowledge",doc["id"]):db.upsert(d,"knowledge",doc["id"],doc)
        d.commit()
        if not db.all_(d,"audit"):demo(d,"photo")
@asynccontextmanager
async def lifespan(app):
    if not auth.enabled():seed_current_tenant()
    yield
app=FastAPI(title="StoreLens Retail Audit",version="3.0.0",lifespan=lifespan)
@app.middleware("http")
async def enterprise_security(request:Request,call_next):
    path=request.url.path;method=request.method
    if not auth.enabled() or not path.startswith("/api/"):
        return await call_next(request)
    # Every private resource and write is tenant-scoped, including images.
    public={"/api/health","/api/auth/status","/api/auth/login"}
    if path in public:
        return await call_next(request)
    p=auth.principal(request.cookies.get(auth.COOKIE))
    if not p:return JSONResponse({"detail":"请先登录企业工作台"},401)
    if not auth.permitted(p["role"],method,path):
        auth.audit(p,method,path,403);return JSONResponse({"detail":"当前角色无此操作权限"},403)
    if method not in {"GET","HEAD","OPTIONS"}:
        import hmac
        if not hmac.compare_digest(request.headers.get("X-StoreLens-CSRF",""),p["csrf"]):
            auth.audit(p,method,path,403);return JSONResponse({"detail":"CSRF 校验失败"},403)
    request.state.principal=p
    token=db._tenant_root.set(auth.tenant_root(p["tenant"]))
    try:
        # Seed per tenant exactly as the standalone synthetic demo, never from another tenant.
        with db.connect() as d:exists=db.get(d,"meta","seed")
        if not exists:seed_current_tenant()
        response=await call_next(request)
        if method not in {"GET","HEAD","OPTIONS"}:auth.audit(p,method,path,response.status_code)
        response.headers["Cache-Control"]="no-store"
        return response
    finally:db._tenant_root.reset(token)
class LoginInput(BaseModel):
    tenant:str=Field(min_length=2,max_length=48)
    username:str=Field(min_length=2,max_length=48)
    password:str=Field(min_length=1,max_length=128)
@app.get("/api/auth/status")
def auth_status(request:Request):
    if not auth.enabled():return {"enabled":False}
    p=auth.principal(request.cookies.get(auth.COOKIE))
    return JSONResponse({"enabled":True,"authenticated":bool(p),"principal":p},headers={"Cache-Control":"no-store"})
@app.post("/api/auth/login")
def auth_login(req:LoginInput,request:Request):
    if not auth.enabled():problem("企业模式未启用",404)
    if request.headers.get("X-StoreLens-Login")!="1":problem("登录请求校验失败",403)
    p=auth.login(req.tenant,req.username,req.password)
    if not p:problem("账户或密码无效，或尝试次数超限",401)
    token=p.pop("token");result=JSONResponse({"enabled":True,"authenticated":True,"principal":p},headers={"Cache-Control":"no-store"})
    result.set_cookie(auth.COOKIE,token,max_age=auth.LIFETIME,httponly=True,samesite="strict",secure=request.url.scheme=="https",path="/")
    auth.audit(p,"POST","/api/auth/login",200)
    return result
@app.post("/api/auth/logout")
def auth_logout(request:Request):
    if not auth.enabled():problem("企业模式未启用",404)
    auth.logout(request.cookies.get(auth.COOKIE));r=JSONResponse({"ok":True});r.delete_cookie(auth.COOKIE,path="/");return r
@app.get("/api/auth/events")
def auth_events(request:Request):
    if not auth.enabled():problem("企业模式未启用",404)
    return {"events":auth.events(request.state.principal["tenant"])}
app.mount("/assets",StaticFiles(directory=ROOT/"static"),name="assets")
app.mount("/fixtures",StaticFiles(directory=FIX),name="fixtures")
@app.get("/")
def home():return FileResponse(ROOT/"static"/"index.html")
@app.get("/api/health")
def health():return {"ok":True,"version":app.version,"enterprise":True} if auth.enabled() else {"ok":True,"version":app.version,"vision":public_config()}
@app.get("/api/integration/status")
def integration_status():return gateway.public_status() if auth.allow_model() else {"binding":"disabled","vision_configured":False,"decision_configured":False,"status":"disabled_in_enterprise"}
@app.get("/api/evaluation")
def evaluation():
    path=ROOT/"benchmark"/"report.json"
    if not path.is_file():problem("评测报告未生成",404)
    result=json.loads(path.read_text(encoding="utf8"))
    result["dify"]=json.loads((ROOT/"benchmark"/"dify"/"report.json").read_text(encoding="utf8"))
    result["crop"]=json.loads((ROOT/"benchmark"/"crop"/"report.json").read_text(encoding="utf8"))
    result["reference"]=json.loads((ROOT/"benchmark"/"reference"/"report.json").read_text(encoding="utf8"))
    result["agent"]=json.loads((ROOT/"benchmark/agent/report.json").read_text(encoding="utf8"))
    result["stress_eval"]=json.loads((ROOT/"benchmark/eval_v24/report.json").read_text(encoding="utf8"))
    result["budget_eval"]=json.loads((ROOT/"benchmark/eval_v24/budget_summary.json").read_text(encoding="utf8"))
    return result
@app.get("/api/bootstrap")
def bootstrap():
    with db.connect() as d:
        return {"catalog":db.all_(d,"catalog"),"stores":db.all_(d,"store"),"plans":db.all_(d,"plan"),"audits":[summary(x) for x in db.all_(d,"audit")],"tasks":db.all_(d,"task"),"config":public_config()}
@app.get("/api/inspections/{id}")
def inspection(id:str):
    with db.connect() as d:return require(d,"audit",id)
@app.post("/api/inspections/demo/{kind}")
def new_demo(kind:str):
    with db.connect() as d:return demo(d,kind)

def valid_layout(left,top,right,bottom):
    if not (0<=left<right<=1 and 0<=top<bottom<=1 and right-left>=.25 and bottom-top>=.25):problem("照片裁切边界无效")
    return {"left":left,"top":top,"right":right,"bottom":bottom}
def safe_image(raw,min_w=300,min_h=200):
    if len(raw)>8*1024*1024:problem("图片最大 8 MB",413)
    try:
        image=Image.open(io.BytesIO(raw))
        if image.format not in {"JPEG","PNG","WEBP"}:raise ValueError()
        if image.width*image.height>24_000_000:problem("图片像素过大",413)
        image.load();image=ImageOps.exif_transpose(image).convert("RGB");image.thumbnail((2400,2400))
        if image.width<min_w or image.height<min_h:problem("图片分辨率太低")
        return image
    except HTTPException:raise
    except (OSError,ValueError,Image.DecompressionBombError):problem("请上传有效 JPG/PNG/WebP 图片")
def load_gallery(products):
    out={}
    for p in products:
        files=p.get("references") or ([p["reference"]] if p.get("reference") else [])
        for link in files[:4]:
            if not isinstance(link,str):continue
            if re.fullmatch(r"/api/images/[0-9a-f]{12}\.jpg",link):path=db.root()/"images"/link.split("/")[-1]
            elif re.fullmatch(r"/fixtures/(?:[A-Z0-9_-]+\.jpg|v14/refs/[A-Z0-9_-]+\.jpg)",link):path=FIX/link.removeprefix("/fixtures/")
            else:continue
            if path.is_file():
                try:
                    with Image.open(path) as im:out.setdefault(p["sku"],[]).append(im.convert("RGB"))
                except OSError:continue
    return out

@app.post("/api/layout/suggest")
async def suggest_layout(file:UploadFile=File(...),store_id:str=Form(...),left:float=Form(.035),top:float=Form(.04),right:float=Form(.965),bottom:float=Form(.96)):
    prior=valid_layout(left,top,right,bottom);image=safe_image(await file.read(8*1024*1024+1))
    with db.connect() as d:plan=require(d,"plan",store_id)
    return await run_in_threadpool(layout_engine.suggest,image,len(plan["rows"]),len(plan["rows"][0]),prior)

@app.get("/api/inspections/{id}/recommendations")
def recommendations(id:str):
    with db.connect() as d:return advisor.recommendations(require(d,"audit",id))

@app.get("/api/analytics")
def analytics():
    with db.connect() as d:return advisor.portfolio(db.all_(d,"audit"),db.all_(d,"task"))

@app.post("/api/inspections/upload")
async def upload(file:UploadFile=File(...),store_id:str=Form(...),mode:str=Form("manual"),left:float=Form(.035),top:float=Form(.04),right:float=Form(.965),bottom:float=Form(.96),consent:bool=Form(False)):
    if mode not in {"manual","vision","local","local_reference","dify","dify_crop","dify_reference","dify_budget"}:problem("无效识别方式")
    if mode in {"vision","dify","dify_crop","dify_reference","dify_budget"} and not auth.allow_model():problem("企业模式默认禁用外部模型；管理员需显式配置",403)
    if mode in {"vision","dify","dify_crop","dify_reference","dify_budget"} and not consent:problem("请确认允许将照片发送给已配置的视觉模型服务")
    layout=valid_layout(left,top,right,bottom)
    image=safe_image(await file.read(8*1024*1024+1))
    with db.connect() as d:
        store=require(d,"store",store_id);plan=require(d,"plan",store_id);catalog=db.all_(d,"catalog")
        # Catalog contains all registered SKUs, but limit reference to expected products plus up to 20 other candidates.
        used={s for row in plan["rows"] for s in row}
        if store.get("catalog_scope"):
            catalog=[p for p in catalog if p["sku"] in set(store["catalog_scope"])|used]
        products=[p for p in catalog if p["sku"] in used]+[p for p in catalog if p["sku"] not in used][:20]
        if mode=="vision":
            refs=[]
            for p in products:
                link=p.get("reference") or ""
                if link.startswith("/api/images/") and re.fullmatch(r"[0-9a-f]{12}\.jpg",link.split("/")[-1]):
                    path=db.root()/"images"/link.split("/")[-1]
                    if path.is_file():refs.append((p["sku"],Image.open(path).copy()))
                elif link.startswith("/fixtures/") and re.fullmatch(r"[A-Z]+-330\.jpg",link.split("/")[-1]):
                    path=FIX/link.split("/")[-1]
                    if path.is_file():refs.append((p["sku"],Image.open(path).copy()))
                if len(refs)>=8:break
            try: raw,meta=await run_in_threadpool(vision.analyze,image,plan["rows"],products,layout,reference_images=refs)
            except ValueError as e:problem(str(e),503)
            source="上传照片 · 实际视觉 API";provider="vision_api"
        elif mode in {"dify_budget","local_reference"}:
            # Use all store-scoped candidates with deterministic alias ordering. Never
            # silently remove alternatives or leak plan positions to the model.
            try:
                if any(len(row)!=len(plan["rows"][0]) for row in plan["rows"]):raise ValueError("网格行列不一致")
                vision_budget.grid_bounds(len(plan["rows"]),len(plan["rows"][0]))
                vision_budget.prepare_catalog(catalog)
                products=catalog
                refs=load_gallery(products)
                raw,meta=await run_in_threadpool(vision_budget.analyze_local if mode=="local_reference" else vision_budget.analyze,image,plan["rows"],products,layout,refs)
            except ValueError as e:problem(str(e),503)
            source="上传照片 · 本地图库候选（无外部调用）" if mode=="local_reference" else "上传照片 · Dify 预算模式 + 本地图库线索";provider=mode
        elif mode in {"dify","dify_crop","dify_reference"}:
            try:raw,meta=await run_in_threadpool(dify.analyze,image,plan["rows"],products,layout,input_mode="contact" if mode in {"dify_crop","dify_reference"} else "grid")
            except ValueError as e:problem(str(e),503)
            source="上传照片 · Dify 裁切 + OCR/外观拒识" if mode in {"dify_crop","dify_reference"} else "上传照片 · Dify Workflow 实际请求";provider="dify_fused" if mode in {"dify_crop","dify_reference"} else "dify_api"
            if mode=="dify_reference":
                # Keep all variants of catalog candidate families in the local check.
                # Existing selection limit may omit a related variant; refuse confirmation when incomplete.
                transmitted={p["sku"] for p in products}
                candidate_brands={p["brand"].casefold() for p in products}
                family_products=[p for p in catalog if p["brand"].casefold() in candidate_brands]
                refs=load_gallery(family_products)
                rank,stats=await run_in_threadpool(reference.rank,image,len(plan["rows"]),len(plan["rows"][0]),family_products,layout,refs)
                prior=raw
                raw,details=reference.refine(prior,rank,meta.get("local_evidence",[]),family_products,stats["reference_skus"],policy="advisory")
                # Outside the transmitted candidate catalog may be displayed as a reference-only hint,
                # but never accepted as an automated SKU. Use full family catalog for human review.
                for a,detailed in zip(raw,details):
                    if a.get("observation")=="visible" and a.get("observed") not in transmitted:
                        a.update(observation="unknown",observed=None,reason="参考候选未在本次模型目录内，只能由人工确认")
                        detailed["decision"]="suggest_for_human"
                products=family_products
                meta.update(pre_reference_observations=prior,reference_details=details,reference_stats=stats,kind="Dify + 参考图库辅助复核",warning="独立图库相似度非概率。未知保持未确认；须逐格人工核实。")
                source="上传照片 · Dify + 参考图库辅助复核";provider="dify_reference"
        elif mode=="local":
            products=catalog
            raw,meta=await run_in_threadpool(localvision.analyze_local,image,plan["rows"],products,layout)
            provider=meta["provider"];source="上传照片 · "+meta["kind"]+" 实时运算"
        else:raw=[];meta={"kind":"人工标注模式","warning":"未运行视觉模型"};source="上传照片 · 人工录入";provider="manual"
        filename=ident()+".jpg";image.save(db.root()/"images"/filename,quality=90)
        a=audit_obj(store,plan,products,"/api/images/"+filename,source,provider,raw,layout,meta)
        persist(d,a);d.commit();return a
@app.get("/api/images/{name}")
def private_image(name:str):
    if not re.fullmatch("[0-9a-f]{12}\\.jpg",name):problem("图片不存在",404)
    p=db.root()/"images"/name
    if not p.is_file():problem("图片不存在",404)
    return FileResponse(p,media_type="image/jpeg")
class Review(BaseModel):
    observation:str
    sku:str|None=None
    note:str=Field("",max_length=240)
@app.patch("/api/inspections/{id}/slots/{slot_id}")
def patch_slot(id:str,slot_id:str,review:Review):
    with db.connect() as d:
        d.execute("BEGIN IMMEDIATE")
        a=require(d,"audit",id)
        if a["status"]=="已确认":problem("已确认巡检不可修改",409)
        for i,s in enumerate(a["slots"]):
            if s["id"]==slot_id:
                try:a["slots"][i]=review_slot(s,review.observation,review.sku,review.note,{p["sku"] for p in a["products"]})
                except ValueError as e:problem(str(e))
                persist(d,a);d.commit();return a
        problem("货位不存在",404)
@app.post("/api/inspections/{id}/approve-matches")
def approve_matches(id:str):
    with db.connect() as d:
        d.execute("BEGIN IMMEDIATE");a=require(d,"audit",id)
        if a["status"]=="已确认":problem("已确认巡检不可修改",409)
        if a["provider"] in {"dify_api","dify_replay","dify_fused","dify_fused_replay","dify_reference","dify_reference_replay","dify_budget","local_reference"}:problem("识别候选含错判风险，必须逐格人工复核",409)
        for s in a["slots"]:
            if s["status"]=="match" and not s["reviewed"]:s["reviewed"]=True;s["note"]="人工批量确认匹配项"
        persist(d,a);d.commit();return a
@app.post("/api/inspections/{id}/finalize")
def finalize(id:str):
    with db.connect() as d:
        d.execute("BEGIN IMMEDIATE");a=require(d,"audit",id)
        if a["status"]=="已确认":return a
        try:tasks=make_tasks(a)
        except ValueError as e:problem(str(e),409)
        a["status"]="已确认";a["finalized_at"]=now();persist(d,a)
        for t in tasks:db.upsert(d,"task",t["id"],t)
        d.commit();return a
class TaskUpdate(BaseModel):
    status:str
@app.patch("/api/tasks/{id}")
def task_update(id:str,body:TaskUpdate):
    if body.status not in {"待处理","处理中","已完成"}:problem("无效任务状态")
    with db.connect() as d:
        t=require(d,"task",id);t["status"]=body.status;t["updated_at"]=now();db.upsert(d,"task",id,t);d.commit();return t
class Product(BaseModel):
    sku:str=Field(min_length=1,max_length=50)
    name:str=Field(min_length=1,max_length=100)
    brand:str=Field(min_length=1,max_length=60)
    color:str
    price:float|None=None
    description:str=Field("",max_length=250)
    variant_terms:list[str]=Field(default_factory=list,max_length=8)
@app.post("/api/catalog")
def add_product(body:Product):
    p=body.model_dump()
    if any(not re.fullmatch(r"[A-Za-z0-9 -]{1,40}",t) or not t.strip() for t in p["variant_terms"]):problem("规格标记须为可见英文或数字短词（最多 8 项）")
    if not re.fullmatch(r"[A-Za-z0-9_-]+",p["sku"]) or not re.fullmatch(r"#[0-9a-fA-F]{6}",p["color"]):problem("SKU 仅允许字母数字 _ -，颜色需为十六进制")
    if p["price"] is not None and (not math.isfinite(p["price"]) or p["price"]<0):problem("无效参考价格")
    with db.connect() as d:
        current=db.get(d,"catalog",p["sku"])
        if current and current.get("reference"):p["reference"]=current["reference"];p["references"]=current.get("references") or [current["reference"]]
        db.upsert(d,"catalog",p["sku"],p);d.commit();return p
@app.post("/api/catalog/{sku}/reference")
async def product_reference(sku:str,file:UploadFile=File(...),append:bool=Form(False)):
    image=safe_image(await file.read(8*1024*1024+1),128,128)
    image.thumbnail((850,850))
    with db.connect() as d:
        p=require(d,"catalog",sku);refs=list(p.get("references") or ([p["reference"]] if p.get("reference") else []))
        if append and len(refs)>=4:problem("每个 SKU 最多四张参考图；可替换图库")
        filename=ident()+".jpg";image.save(db.root()/"images"/filename,quality=90)
        link="/api/images/"+filename;refs=refs+[link] if append else [link]
        p["reference"]=refs[0];p["references"]=refs;db.upsert(d,"catalog",sku,p);d.commit();return p
class Store(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    location:str=Field("",max_length=100)
    type:str=Field("便利店",max_length=40)
@app.post("/api/stores")
def add_store(body:Store):
    s={"id":ident(),**body.model_dump()}
    with db.connect() as d:db.upsert(d,"store",s["id"],s);d.commit();return s
class Plan(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    rows:list[list[str]]
@app.put("/api/plans/{store_id}")
def put_plan(store_id:str,body:Plan):
    with db.connect() as d:
        require(d,"store",store_id)
        try:validate_rows(body.rows,{p["sku"] for p in db.all_(d,"catalog")})
        except ValueError as e:problem(str(e))
        p={"id":ident(),"store_id":store_id,"name":body.name,"rows":body.rows};db.upsert(d,"plan",store_id,p);d.commit();return p
@app.get("/api/inspections/{id}/report")
def report(id:str):
    with db.connect() as d:
        a=require(d,"audit",id)
        out=io.StringIO();w=csv.writer(out)
        # Prevent CSV formula injection from user-provided notes/names.
        def esc(v):
            v=str(v or "");return "'"+v if v.startswith(("=","+","-","@","\t","\r")) else v
        w.writerow(["巡检编号","门店","数据来源","巡检状态","货位","预期 SKU","观察 SKU","结论","人工复核","备注"])
        for s in a["slots"]:w.writerow([a["id"],esc(a["store"]["name"]),a["source"],a["status"],s["id"],esc(s["expected"]),esc(s["observed"]),s["status"],"是" if s["reviewed"] else "否",esc(s["note"] or s["reason"])])
        return Response("\ufeff"+out.getvalue(),media_type="text/csv;charset=utf-8",headers={"Content-Disposition":f"attachment; filename=StoreLens-{a['id']}.csv"})


class AgentRequest(BaseModel):
    question:str=Field(min_length=1,max_length=500)
    scope:Literal["demo","live"]="demo"
    mode:Literal["rule","dify"]="rule"
    consent:bool=False

@app.get("/api/agent/replays")
def agent_replays():
    return {"cases":json.loads((ROOT/"benchmark/agent/replays.json").read_text(encoding="utf8")),"report":json.loads((ROOT/"benchmark/agent/report.json").read_text(encoding="utf8"))}

@app.post("/api/agent/chat")
def agent_chat(req:AgentRequest):
    if not req.question.strip():problem("请输入问题")
    if req.mode=="dify" and not auth.allow_model():problem("企业模式默认禁用外部模型；管理员需显式配置",403)
    if req.mode=="dify" and not req.consent:problem("请确认允许将问题与有限业务证据发送给 Dify")
    if req.mode=="dify" and not agent.config()["configured"]:problem("经营助手 Dify API 未配置，请使用规则模式或实测回放",503)
    if req.scope=="demo":context=agent_demo.context();asof=agent_demo.AS_OF
    else:
        with db.connect() as d:
            context={k:db.all_(d,v) for k,v in [("audits","audit"),("tasks","task"),("products","catalog"),("documents","knowledge")]}
        asof=agent.local_date()
    try:return agent.run(req.question.strip(),context,req.scope,req.mode,asof)
    except ValueError as e:problem(str(e),400)

class KnowledgeRequest(BaseModel):
    title:str=Field(min_length=1,max_length=100)
    version:str=Field(min_length=1,max_length=30)
    text:str=Field(min_length=20,max_length=30000)

@app.get("/api/knowledge")
def knowledge_documents():
    with db.connect() as d:docs=db.all_(d,"knowledge")
    return {"documents":docs,"chunks":len(list(knowledge.chunks(docs)))}

@app.post("/api/knowledge")
def create_knowledge(req:KnowledgeRequest):
    with db.connect() as d:
        if len(db.all_(d,"knowledge"))>=50:problem("本地知识库最多50份文件")
        try:doc=knowledge.from_text(req.title,req.version,req.text,"kb-user-"+ident())
        except ValueError as e:problem(str(e))
        db.upsert(d,"knowledge",doc["id"],doc)
    return doc

@app.get("/api/knowledge/search")
def knowledge_search(query:str=Query(min_length=1,max_length=500)):
    with db.connect() as d:return {"results":knowledge.search(db.all_(d,"knowledge"),query,3)}

@app.post("/api/pilot")
def pilot_calculate(values:dict):
    try:return pilot.calculate(values)
    except ValueError as e:problem(str(e))


class VisitCreate(BaseModel):
    model_config=ConfigDict(extra="forbid")
    actor_id:str=Field(max_length=40)
    rep_id:str=Field(max_length=40)
    store_id:str=Field(max_length=100)
    date:str=Field(min_length=10,max_length=10)
    planned_time:str=Field(min_length=5,max_length=5)
    objective:str=Field(min_length=2,max_length=200)

class VisitAction(BaseModel):
    model_config=ConfigDict(extra="forbid")
    action:Literal["checkin","submit","approve","return","cancel"]
    actor_id:str=Field(max_length=40)
    revision:StrictInt=Field(ge=1)
    attested:StrictBool=False
    audit_id:str|None=Field(default=None,max_length=100)
    communicated:StrictBool=False
    promotion:str|None=Field(default=None,max_length=20)
    note:str=Field(default="",max_length=500)
    followup:str=Field(default="",max_length=500)
    reason:str=Field(default="",max_length=500)

@app.get("/api/sfa")
def sfa_dashboard(scope:Literal["demo","local"]="demo",date:str|None=Query(default=None,max_length=10)):
    if scope=="demo":
        if date and date!=sfa_demo.DATE:problem("模拟验收场景固定为 2026-12-30")
        return sfa_demo.dataset()
    at=sfa.now()
    try:d=sfa.day(date or at.date().isoformat()).isoformat()
    except ValueError as e:problem(str(e))
    with db.connect() as con:
        stores=[s for s in db.all_(con,"store") if db.get(con,"plan",s["id"])]
        return sfa.view_data(db.all_(con,"visit"),db.all_(con,"audit"),db.all_(con,"task"),stores,d,at,"local")

@app.post("/api/sfa/visits")
def sfa_create(req:VisitCreate):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if not db.get(con,"plan",req.store_id):problem("门店需先配置标准陈列方案")
        try:v=sfa.create(req.model_dump(),db.all_(con,"store"),db.all_(con,"visit"))
        except sfa.Conflict as e:problem(str(e),409)
        except ValueError as e:problem(str(e))
        db.upsert(con,"visit",v["id"],v)
        return v

@app.post("/api/sfa/visits/{id}/actions")
def sfa_action(id:str,req:VisitAction):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        v=require(con,"visit",id)
        try:updated=sfa.transition(v,req.model_dump(),db.all_(con,"visit"),db.all_(con,"audit"))
        except sfa.Conflict as e:problem(str(e),409)
        except ValueError as e:problem(str(e))
        db.upsert(con,"visit",id,updated)
        return updated


# DMS: scoped read model, explicit transactional mutations. Actor strings are local simulations.
DMS_KINDS={"distributors":"dms_distributor","assignments":"dms_assignment","orders":"dms_order","ledger":"dms_ledger"}
def load_dms(con):return {key:db.all_(con,kind) for key,kind in DMS_KINDS.items()}
def run_dms(op,data):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        old=load_dms(con)
        try:
            state,result=dms.command(old,op,data,db.all_(con,"store"),db.all_(con,"catalog"))
            if not dms.reconcile(state)["ok"]:raise ValueError("账本对账失败，未提交任何修改")
        except dms.Conflict as e:problem(str(e),409)
        except ValueError as e:problem(str(e))
        for k,kind in DMS_KINDS.items():
            before={x["id"]:x for x in old[k]}
            for x in state[k]:
                if before.get(x["id"])!=x:db.upsert(con,kind,x["id"],x)
        return result

class DmsRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    actor_id:str=Field(max_length=140)
class DmsDistributor(DmsRequest):
    code:str=Field(min_length=2,max_length=24)
    name:str=Field(min_length=2,max_length=100)
    region:str=Field(min_length=2,max_length=100)
    note:str=Field(default="",max_length=500)
class DmsAssignment(DmsRequest):
    store_id:str=Field(max_length=100)
    distributor_id:str=Field(max_length=100)
    reason:str=Field(min_length=5,max_length=500)
class DmsStock(DmsRequest):
    distributor_id:str=Field(max_length=100)
    sku:str=Field(max_length=100)
    kind:Literal["receipt","adjust"]
    quantity:StrictInt=Field(ge=-1000000,le=1000000)
    reference:str=Field(min_length=2,max_length=80)
    note:str=Field(min_length=5,max_length=500)
class DmsLine(BaseModel):
    model_config=ConfigDict(extra="forbid")
    sku:str=Field(max_length=100)
    quantity:StrictInt=Field(ge=1,le=1000000)
    unit_price_cents:StrictInt=Field(ge=0,le=10000000)
class DmsOrder(DmsRequest):
    store_id:str=Field(max_length=100)
    reference:str=Field(min_length=2,max_length=80)
    due_date:str=Field(min_length=10,max_length=10)
    note:str=Field(default="",max_length=500)
    lines:list[DmsLine]=Field(min_length=1,max_length=20)
class DmsAction(DmsRequest):
    revision:StrictInt=Field(ge=1)
    action:Literal["confirm","ship","deliver","cancel"]
    reference:str=Field(default="",max_length=80)
    note:str=Field(default="",max_length=500)
@app.get("/api/dms")
def dms_dashboard(scope:Literal["demo","local"]="demo"):
    if scope=="demo":return dms_demo.dataset()
    with db.connect() as con:
        con.execute("BEGIN")
        return dms.projection(load_dms(con),db.all_(con,"store"),db.all_(con,"catalog"),db.all_(con,"audit"),db.all_(con,"task"),db.all_(con,"visit"),scope="local")
@app.post("/api/dms/distributors")
def dms_create_distributor(req:DmsDistributor):return run_dms("distributor",req.model_dump())
@app.post("/api/dms/assignments")
def dms_create_assignment(req:DmsAssignment):return run_dms("assignment",req.model_dump())
@app.post("/api/dms/stock")
def dms_create_stock(req:DmsStock):return run_dms("stock",req.model_dump())
@app.post("/api/dms/orders")
def dms_create_order(req:DmsOrder):return run_dms("order",req.model_dump())
@app.post("/api/dms/orders/{id}/actions")
def dms_order_action(id:str,req:DmsAction):return run_dms("action",{"order_id":id,**req.model_dump()})

TPM_KINDS={"campaigns":"tpm_campaign","executions":"tpm_execution","claims":"tpm_claim"}
def load_tpm(con):return {key:db.all_(con,kind) for key,kind in TPM_KINDS.items()}
def tpm_context(con):return (load_dms(con),db.all_(con,"store"),db.all_(con,"catalog"),db.all_(con,"audit"),db.all_(con,"visit"))
def run_tpm(op,p):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE");old=load_tpm(con)
        try:
            state,result=tpm.command(old,op,p,*tpm_context(con))
            if not tpm.reconcile(state)["ok"]:raise ValueError("费用预算/证据对账失败，未提交任何修改")
        except tpm.Conflict as e:problem(str(e),409)
        except ValueError as e:problem(str(e))
        for key,kind in TPM_KINDS.items():
            before={x["id"]:x for x in old[key]}
            for x in state[key]:
                if before.get(x["id"])!=x:db.upsert(con,kind,x["id"],x)
        return result

class TpmCampaign(DmsRequest):
    code:str=Field(min_length=2,max_length=24)
    name:str=Field(min_length=2,max_length=100)
    sku:str=Field(max_length=100)
    start_date:str=Field(min_length=10,max_length=10)
    end_date:str=Field(min_length=10,max_length=10)
    budget_cents:StrictInt=Field(ge=1,le=tpm.MAX_MONEY)
    store_cap_cents:StrictInt=Field(ge=1,le=tpm.MAX_MONEY)
    min_facings:StrictInt=Field(ge=1,le=72)
    store_ids:list[str]=Field(min_length=1,max_length=100)
    policy:str=Field(min_length=5,max_length=500)
class TpmCampaignAction(DmsRequest):
    revision:StrictInt=Field(ge=1)
    action:Literal["activate","cancel","close"]
    note:str=Field(min_length=5,max_length=500)
class TpmExecution(DmsRequest):
    campaign_id:str=Field(max_length=100)
    store_id:str=Field(max_length=100)
    audit_id:str=Field(max_length=100)
    visit_id:str|None=Field(default=None,max_length=100)
    note:str=Field(min_length=5,max_length=500)
class TpmExecutionAction(DmsRequest):
    revision:StrictInt=Field(ge=1)
    action:Literal["accept","reject"]
    note:str=Field(min_length=5,max_length=500)
class TpmClaim(DmsRequest):
    campaign_id:str=Field(max_length=100)
    execution_id:str=Field(max_length=100)
    amount_cents:StrictInt=Field(ge=1,le=tpm.MAX_MONEY)
    reference:str=Field(min_length=2,max_length=80)
    note:str=Field(min_length=5,max_length=500)
class TpmClaimAction(DmsRequest):
    revision:StrictInt=Field(ge=1)
    action:Literal["approve","reject","settle"]
    note:str=Field(min_length=5,max_length=500)
    reference:str=Field(default="",max_length=80)
class TpmScenario(BaseModel):
    model_config=ConfigDict(extra="forbid")
    baseline_units:StrictInt=Field(ge=0,le=10000000)
    promotion_units:StrictInt=Field(ge=0,le=10000000)
    contribution_cents_per_unit:StrictInt=Field(ge=0,le=1000000)
    spend_cents:StrictInt=Field(ge=0,le=tpm.MAX_MONEY)
    other_cost_cents:StrictInt=Field(ge=0,le=tpm.MAX_MONEY)
@app.get("/api/tpm")
def tpm_dashboard(scope:Literal["demo","local"]="demo"):
    if scope=="demo":return tpm_demo.dataset()
    with db.connect() as con:
        con.execute("BEGIN");return tpm.projection(load_tpm(con),*tpm_context(con),scope="local")
@app.post("/api/tpm/campaigns")
def tpm_campaign(req:TpmCampaign):return run_tpm("campaign",req.model_dump())
@app.post("/api/tpm/campaigns/{id}/actions")
def tpm_campaign_action(id:str,req:TpmCampaignAction):return run_tpm("campaign_action",{"campaign_id":id,**req.model_dump()})
@app.post("/api/tpm/executions")
def tpm_execution(req:TpmExecution):return run_tpm("execution",req.model_dump())
@app.post("/api/tpm/executions/{id}/actions")
def tpm_execution_action(id:str,req:TpmExecutionAction):return run_tpm("execution_action",{"execution_id":id,**req.model_dump()})
@app.post("/api/tpm/claims")
def tpm_claim(req:TpmClaim):return run_tpm("claim",req.model_dump())
@app.post("/api/tpm/claims/{id}/actions")
def tpm_claim_action(id:str,req:TpmClaimAction):return run_tpm("claim_action",{"claim_id":id,**req.model_dump()})
@app.post("/api/tpm/scenario")
def tpm_scenario(req:TpmScenario):return tpm.scenario(req.model_dump())

class DecisionRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    question:str=Field(min_length=1,max_length=500)
    scope:Literal["demo","local"]="demo"
    focus:str=Field(default="all",max_length=150)
    mode:Literal["rule","dify"]="rule"
    consent:StrictBool=False
def decision_snapshot(scope):
    if scope=="demo":return decision.demo_snapshot()
    with db.connect() as con:
        con.execute("BEGIN")
        at=sfa.now()
        return decision.snapshot(load_dms(con),load_tpm(con),db.all_(con,"store"),db.all_(con,"catalog"),db.all_(con,"audit"),db.all_(con,"task"),db.all_(con,"visit"),db.all_(con,"knowledge"),at,scope)
@app.get("/api/decision/options")
def decision_options(scope:Literal["demo","local"]="demo"):
    return decision.options(decision_snapshot(scope))
@app.post("/api/decision/chat")
def decision_chat(req:DecisionRequest):
    if not req.question.strip():problem("请输入业务问题")
    if req.mode=="dify" and not auth.allow_model():problem("企业模式默认禁用外部模型；管理员需显式配置",403)
    if req.mode=="dify" and not req.consent:problem("请确认允许将问题与有限经营证据摘要发送给专用 Dify 工作流")
    if req.mode=="dify" and not decision.config()["configured"]:problem("统一 Dify API 未配置；可使用本地规则模式",503)
    try:return decision.run(req.question,decision_snapshot(req.scope),req.focus,req.mode)
    except ValueError as e:problem(str(e),400)
