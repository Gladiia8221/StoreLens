"""Local sales-force automation: deterministic visit state machine, evidence gates and KPI calculations."""
from __future__ import annotations
import copy,datetime as dt,re,uuid
from zoneinfo import ZoneInfo
from collections import Counter
TZ=ZoneInfo("Asia/Shanghai")
PEOPLE=[
 {"id":"rep-chen","name":"陈晓（模拟）","role":"rep","region":"西区（示范）"},
 {"id":"rep-lin","name":"林悦（模拟）","role":"rep","region":"东区（示范）"},
 {"id":"mgr-west","name":"王主管（模拟）","role":"manager","region":"西区（示范）"},
 {"id":"mgr-east","name":"周主管（模拟）","role":"manager","region":"东区（示范）"},
]
STATUS={"planned":"待拜访","in_progress":"执行中","submitted":"待主管验收","returned":"退回补充","approved":"已验收","cancelled":"已取消"}
PROMO={"checked":"已现场查看","none":"未发现活动","pending":"待核查"}
class Conflict(ValueError):pass
def now():return dt.datetime.now(TZ)
def parse(value):
    try:
        x=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        if x.tzinfo is None:raise ValueError()
        return x.astimezone(TZ)
    except (ValueError,TypeError,AttributeError):raise ValueError("时间必须为带时区的 ISO 时间")
def stamp(x):return x.astimezone(TZ).isoformat(timespec="microseconds")
def day(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):raise ValueError("日期格式应为 YYYY-MM-DD")
    try:return dt.date.fromisoformat(value)
    except ValueError:raise ValueError("无效拜访日期")
def scheduled(v):return dt.datetime.combine(day(v["date"]),dt.time.fromisoformat(v["planned_time"]),TZ)
def actor_for(id,role):
    p=next((x for x in PEOPLE if x["id"]==id and x["role"]==role),None)
    if not p:raise ValueError("操作身份不匹配")
    return p
def clean(value,maxlen,minlen=0):
    if not isinstance(value,str):raise ValueError("备注类型无效")
    v=value.strip()
    if not minlen<=len(v)<=maxlen:raise ValueError(f"文本长度须为 {minlen}–{maxlen} 字符")
    return v
def changed(v,action,actor,at,details):
    v["revision"]+=1
    v["history"].append({"action":action,"actor_id":actor["id"],"actor_name":actor["name"],"at":stamp(at),"details":details})
    return v
def create(payload,stores,visits,at=None,id=None):
    at=at or now()
    owner=actor_for(payload.get("rep_id"),"rep");manager=actor_for(payload.get("actor_id"),"manager")
    if owner["region"]!=manager["region"]:raise ValueError("只能为本片区销售人员安排计划")
    date=day(payload.get("date"))
    if date<at.date() or date>at.date()+dt.timedelta(days=90):raise ValueError("只允许创建今天至未来 90 天的拜访")
    t=payload.get("planned_time")
    if not isinstance(t,str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",t):raise ValueError("预计到店时间无效")
    store=next((s for s in stores if s["id"]==payload.get("store_id")),None)
    if not store:raise ValueError("门店不存在")
    if any(v["date"]==date.isoformat() and v["store_id"]==store["id"] and v["status"]!="cancelled" for v in visits):raise Conflict("同一门店同日已有未取消拜访")
    if any(v["date"]==date.isoformat() and v["rep_id"]==owner["id"] and v["planned_time"]==t and v["status"]!="cancelled" for v in visits):raise Conflict("该销售同一时间已有安排")
    v={"id":id or "visit-"+uuid.uuid4().hex[:12],"store_id":store["id"],"store_name":store["name"],"rep_id":owner["id"],"rep_name":owner["name"],"region":owner["region"],"date":date.isoformat(),"planned_time":t,"objective":clean(payload.get("objective",""),200,2),"status":"planned","revision":0,"created_at":stamp(at),"checkin_at":None,"checkout_at":None,"submitted_at":None,"reviewed_at":None,"audit_id":None,"execution":None,"history":[],"origin":"local"}
    return changed(v,"create",manager,at,{"objective":v["objective"]})
def linked_audit_ids(v):
    return {aid for aid in [v.get("audit_id"),*(e.get("details",{}).get("audit_id") for e in v["history"] if e["action"]=="submit")] if aid}
def is_used(aid,visits,except_id):
    return any(v["id"]!=except_id and (v.get("audit_id")==aid or any(e.get("details",{}).get("audit_id")==aid for e in v["history"])) for v in visits)
def eligible(a,v,visits):
    try:
        return bool(v["checkin_at"] and a["id"] and a["store"]["id"]==v["store_id"] and a["status"]=="已确认" and a["metrics"]["reviewed"]==a["metrics"]["total"] and a["metrics"]["total"]>0 and parse(a["created_at"])>=parse(v["checkin_at"]) and parse(a["finalized_at"])>=parse(a["created_at"]) and not is_used(a["id"],visits,v["id"]))
    except (KeyError,ValueError,TypeError):return False
def transition(visit,payload,visits,audits,at=None):
    at=at or now();v=copy.deepcopy(visit)
    if type(payload.get("revision")) is not int or payload["revision"]!=v["revision"]:raise Conflict("记录已变化，请刷新后重试")
    act=payload.get("action")
    if not isinstance(act,str) or act not in {"checkin","submit","approve","return","cancel"}:raise ValueError("不支持的拜访操作")
    role="rep" if act in {"checkin","submit"} else "manager";actor=actor_for(payload.get("actor_id"),role)
    if (role=="rep" and actor["id"]!=v["rep_id"]) or actor["region"]!=v["region"]:raise ValueError("操作身份不属于该拜访")
    if at<parse(v["history"][-1]["at"]):raise ValueError("操作时间早于上次事件")
    if act=="checkin":
        if v["status"]!="planned":raise Conflict("只有待拜访可签到")
        if at.date()!=day(v["date"]):raise ValueError("只能在计划日期签到（北京时间）")
        if payload.get("attested") is not True:raise ValueError("请确认手工到店声明；系统不采集定位")
        if any(x["id"]!=v["id"] and x["rep_id"]==v["rep_id"] and x["status"]=="in_progress" for x in visits):raise Conflict("该销售已有执行中拜访，请先提交")
        v.update(status="in_progress",checkin_at=stamp(at))
        return changed(v,act,actor,at,{"method":"manual_self_report","location_verified":False})
    if act=="submit":
        if v["status"] not in {"in_progress","returned"}:raise Conflict("只有执行中或退回补充的拜访可以提交")
        a=next((a for a in audits if a["id"]==payload.get("audit_id")),None)
        if not a or not eligible(a,v,visits) or parse(a["finalized_at"])>at:raise ValueError("请选择本次签到后创建且已逐格确认的同门店巡检；不得复用其他拜访的证据")
        if payload.get("communicated") is not True:raise ValueError("请确认已记录门店沟通")
        promo=payload.get("promotion")
        if not isinstance(promo,str) or promo not in PROMO:raise ValueError("请选择促销现场观察状态")
        note=clean(payload.get("note",""),500,5);follow=clean(payload.get("followup",""),500)
        m=a["metrics"]
        if (m["confirmed_gaps"]+m["misplaced"]+m["unknown"]>0 or promo=="pending") and len(follow)<5:raise ValueError("存在陈列异常或待核查活动，请填写至少 5 字的后续处理安排")
        v.update(status="submitted",audit_id=a["id"],checkout_at=v["checkout_at"] or stamp(at),submitted_at=stamp(at),reviewed_at=None,execution={"communicated":True,"promotion":promo,"note":note,"followup":follow,"audit_source":a["source"],"audit_metrics":{k:m[k] for k in ("total","match","confirmed_gaps","misplaced","unknown","compliance")}})
        return changed(v,act,actor,at,{"audit_id":a["id"],"execution":copy.deepcopy(v["execution"]),"first_checkout_at":v["checkout_at"]})
    if act in {"approve","return"}:
        if v["status"]!="submitted":raise Conflict("只有待主管验收的拜访可以审核")
        reason=clean(payload.get("reason",""),500,5 if act=="return" else 0)
        # Audit remains immutable once confirmed; still re-check availability and ownership.
        a=next((a for a in audits if a["id"]==v["audit_id"]),None)
        if not a or not eligible(a,v,visits):raise ValueError("关联巡检证据不可用")
        v.update(status="approved" if act=="approve" else "returned",reviewed_at=stamp(at))
        return changed(v,act,actor,at,{"reason":reason,"audit_id":a["id"]})
    if v["status"]!="planned":raise Conflict("只有待拜访计划可以取消")
    reason=clean(payload.get("reason",""),500,5);v["status"]="cancelled"
    return changed(v,act,actor,at,{"reason":reason})
def summary(visits,tasks,at):
    active=[v for v in visits if v["status"]!="cancelled"];checked=[v for v in active if v["checkin_at"]];out=[v for v in checked if v["checkout_at"]]
    approved=sum(v["status"]=="approved" for v in active);ontime=sum(parse(v["checkin_at"])<=scheduled(v)+dt.timedelta(minutes=15) for v in checked)
    duration=[(parse(v["checkout_at"])-parse(v["checkin_at"])).total_seconds()/60 for v in out]
    ids=set().union(*(linked_audit_ids(v) for v in active));linked={t["id"]:t for t in tasks if t["audit_id"] in ids}
    pct=lambda a,b:round(a/b*100,1) if b else None
    return {"planned":len(active),"cancelled":len(visits)-len(active),"checked_in":len(checked),"submitted_ever":len(out),"approved":approved,"overdue":sum(v["status"]=="planned" and at>scheduled(v)+dt.timedelta(minutes=15) for v in active),"awaiting_review":sum(v["status"]=="submitted" for v in active),"returned":sum(v["status"]=="returned" for v in active),"in_progress":sum(v["status"]=="in_progress" for v in active),"coverage_stores":len({v["store_id"] for v in checked}),"planned_stores":len({v["store_id"] for v in active}),"visit_rate":pct(len(checked),len(active)),"acceptance_rate":pct(approved,len(active)),"on_time":ontime,"on_time_rate":pct(ontime,len(checked)),"avg_minutes":round(sum(duration)/len(duration),1) if duration else None,"duration_count":len(duration),"linked_tasks":len(linked),"open_tasks":sum(t["status"]!="已完成" for t in linked.values())}
def recommend(visits,audits,tasks,stores,date,at):
    scheduled_stores={v["store_id"] for v in visits if v["date"]==date and v["status"]!="cancelled"}
    out=[]
    for store in stores:
        if store["id"] in scheduled_stores:continue
        pool=[a for a in audits if a["store"]["id"]==store["id"] and parse(a["created_at"])<=at]
        confirmed=[a for a in pool if a["status"]=="已确认" and a.get("finalized_at") and parse(a["finalized_at"])<=at]
        last=max(confirmed,key=lambda a:parse(a["finalized_at"]),default=None)
        aid={a["id"] for a in pool};op=[t for t in tasks if t["status"]!="已完成" and t["audit_id"] in aid]
        m=last["metrics"] if last else {};high=sum(t["priority"]=="高" for t in op)
        gaps=m.get("confirmed_gaps",0);misplaced=m.get("misplaced",0);unknown=m.get("unknown",0)
        score=3*high+len(op)+2*gaps+misplaced+unknown+(2 if not last else 0)
        out.append({"store_id":store["id"],"store_name":store["name"],"score":score,"open_tasks":len(op),"high_tasks":high,"gaps":gaps,"misplaced":misplaced,"unknown":unknown,"latest_confirmed_audit_id":last["id"] if last else None,"latest_confirmed_at":last["finalized_at"] if last else None,"task_ids":[t["id"] for t in op],"reason":"无已确认巡检，需现场建立基线" if not last else "依据最新已确认陈列异常和当前未完成任务（不代表销售或库存）"})
    return sorted(out,key=lambda x:(-x["score"],x["store_name"]))[:20]

def view_data(visits,audits,tasks,stores,date,at,scope):
    records=sorted((v for v in visits if v["date"]==date),key=lambda v:(v["planned_time"],v["id"]))
    rows=[]
    for v in records:
        row=copy.deepcopy(v);a=next((a for a in audits if a["id"]==v["audit_id"]),None)
        row["evidence"]=None if not a else {"id":a["id"],"source":a["source"],"metrics":a["metrics"],"status":a["status"],"confirmed_at":a.get("finalized_at"),"tasks":[t for t in tasks if t["audit_id"]==a["id"]]}
        row["historical_tasks"]=[t for t in tasks if t["audit_id"] in linked_audit_ids(v) and t["audit_id"]!=v["audit_id"]]
        row["eligible_audits"]=[{"id":a["id"],"source":a["source"],"created_at":a["created_at"],"compliance":a["metrics"]["compliance"]} for a in audits if v["status"] in {"in_progress","returned"} and eligible(a,v,visits) and parse(a["finalized_at"])<=at]
        rows.append(row)
    return {"scope":scope,"date":date,"as_of":stamp(at),"people":PEOPLE,"stores":stores,"visits":rows,"summary":summary(records,tasks,at),"recommendations":recommend(visits,audits,tasks,stores,date,at),"by_rep":[{"rep_id":p["id"],"name":p["name"],"region":p["region"],**summary([v for v in records if v["rep_id"]==p["id"]],tasks,at)} for p in PEOPLE if p["role"]=="rep"],"warning":"签到为操作身份的手工声明，不采集 GPS 或验证物理到店；验收为主管工作流模拟，未实现企业认证。整改任务未完成可继续跟踪，拜访验收不等于整改闭环。"}
