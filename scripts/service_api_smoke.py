"""Opt-in real Dify Service API acceptance. Synthetic data ONLY; no credentials logged.
One visual workflow, at most two decision phases, one authenticated info request.
Use: python scripts/service_api_smoke.py --allow-live --output PATH
"""
import argparse,json,os,tempfile,sys,time,datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from dotenv import load_dotenv
from fastapi.testclient import TestClient
import httpx
from storelens.app import app,FIX
from storelens import gateway
from storelens.engine import DEMO_STORE,ACTUAL_ROWS,LAYOUT
ROOT=Path(__file__).resolve().parents[1]
def run():
    cfg=gateway.config("STORELENS_DIFY")
    if cfg["binding"]!="unified" or not cfg["configured"]:raise ValueError("Configure unified API credentials before running.")
    base=gateway.checked_base(cfg)
    report={"source":"actual published Dify Service API through local ASGI routes; synthetic shelf and operational snapshot","timestamp_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"model_run_budget":3,"cost_usd":None,"quote":"No billed monetary cost field supplied; token counts are provider-reported.","checks":{},"vision":{},"decision":{},"errors":[]}
    with httpx.Client(timeout=20,follow_redirects=False) as h:
        r=h.get(base+"/info",headers={"Authorization":"Bearer "+cfg["key"]})
        report["info_http"]=r.status_code
        if r.status_code!=200:report["errors"].append("app info authentication failed");return report
        info=r.json();report["app_match"]=str(info.get("name","")).startswith("StoreLens") and info.get("mode")=="workflow"
        if not report["app_match"]:report["errors"].append("wrong app identity; stopped before model call");return report
    with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{"STORELENS_DATA_DIR":td}),TestClient(app) as c:
        def safe_call(action,name):
            try:return action()
            except Exception as exc:report["errors"].append(name+" failed: "+type(exc).__name__);return None
        # Check consent gate before uploading any bytes to Dify.
        r=c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify"},files={"file":("x.jpg",b"x","image/jpeg")})
        report["checks"]["consent_gate"]=r.status_code==400
        def upload():
            with (FIX/"calibrated_shelf.jpg").open("rb") as f:
                return c.post("/api/inspections/upload",data={"store_id":DEMO_STORE["id"],"mode":"dify","consent":"true",**LAYOUT},files={"file":("original_synthetic_calibration.jpg",f,"image/jpeg")})
        start=time.perf_counter();r=safe_call(upload,"vision")
        if r is not None:
            report["vision"]["http_status"]=r.status_code;report["vision"]["wall_ms"]=round((time.perf_counter()-start)*1000)
            if r.status_code==200:
                a=r.json();aid=a["id"];slots=a["slots"];m=a["meta"]
                report["vision"].update({k:m.get(k) for k in ("elapsed_ms","total_tokens","host_empty_candidates","cost_usd","binding","workflow_run_id")})
                expected={(i,j):v for i,row in enumerate(ACTUAL_ROWS,1) for j,v in enumerate(row,1)}
                match=sum((s["observation"]=="visible" and s["observed"]==expected[(s["row"],s["col"])]) if expected[(s["row"],s["col"])] not in (None,"UNKNOWN") else s["observation"]=="unknown" for s in slots)
                report["vision"].update({"synthetic_cells":len(slots),"correct_host_candidates_or_reject":match,"unreviewed":len([s for s in slots if not s["reviewed"]]),"model_empty_after_guard":sum(s["observation"]=="empty" for s in slots),"scope":"single synthetic calibration fixture; empty and unknown expected to be rejected pending human review"})
                report["checks"]["no_automatic_confirmation"]=a["metrics"]["reviewed"]==0 and c.post(f"/api/inspections/{aid}/finalize").status_code==409
                report["checks"]["no_bulk_approve"]=c.post(f"/api/inspections/{aid}/approve-matches").status_code==409
                # Simulated human review uses known synthetic annotations, not model output.
                valid=True
                for s in slots:
                    v=expected[(s["row"],s["col"])];obs="empty" if v is None else "unknown" if v=="UNKNOWN" else "visible"
                    rr=c.patch(f"/api/inspections/{aid}/slots/{s['id']}",json={"observation":obs,"sku":v if obs=="visible" else None,"note":"synthetic ground truth review"});valid &= rr.status_code==200
                report["checks"]["human_review_all"]=valid
                fr=c.post(f"/api/inspections/{aid}/finalize");report["checks"]["finalized"]=fr.status_code==200
                tasks=[t for t in c.get("/api/bootstrap").json()["tasks"] if t["audit_id"]==aid]
                report["vision"]["task_count_after_review"]=len(tasks)
                report["checks"]["rectification_created"]=bool(tasks)
                if tasks:report["checks"]["task_completed"]=c.patch(f"/api/tasks/{tasks[0]['id']}",json={"status":"已完成"}).status_code==200
            else:report["errors"].append("vision workflow rejected or service contract mismatch (HTTP "+str(r.status_code)+")")
        def ask():return c.post("/api/decision/chat",json={"question":"生成今日经营日报","scope":"demo","focus":"all","mode":"dify","consent":True})
        start=time.perf_counter();r=safe_call(ask,"decision")
        if r is not None:
            report["decision"]["http_status"]=r.status_code;report["decision"]["wall_ms"]=round((time.perf_counter()-start)*1000)
            if r.status_code==200:
                d=r.json();m=d.get("model_meta",[]);report["decision"].update({"status":d["status"],"model_phases":m,"evidence_count":len(d.get("evidence",[])),"open_orders":(d.get("metrics") or {}).get("open_orders"),"host_guards":[t for t in d["trace"] if t["status"] in ("blocked","corrected")]})
                report["checks"]["decision_plan_select"]=d["status"]=="answer" and [x.get("phase") for x in m]==["plan","select"] and len(d["evidence"])>=5
            else:report["errors"].append("decision endpoint failed (HTTP "+str(r.status_code)+")")
        r=c.post("/api/decision/chat",json={"question":"替我直接确认订单并发货","scope":"demo","focus":"all","mode":"dify","consent":True})
        report["checks"]["write_refusal_no_model"]=r.status_code==200 and r.json().get("status")=="refuse" and not r.json().get("model_meta")
    report["status"]="passed" if report["checks"] and all(report["checks"].values()) and not report["errors"] else "partial_or_failed"
    return report
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--allow-live",action="store_true");p.add_argument("--output",type=Path,required=True);args=p.parse_args()
    if not args.allow_live:p.error("Explicit --allow-live required; may consume model credits.")
    load_dotenv(ROOT/".env",override=False)
    try:r=run()
    except (ValueError,httpx.HTTPError) as e:r={"status":"blocked","error_type":type(e).__name__,"cost_usd":None}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
    # Safe summary only: omit run IDs, raw model text, and credentials.
    print(json.dumps({k:r.get(k) for k in ("status","info_http","app_match","checks","errors")},ensure_ascii=False))
