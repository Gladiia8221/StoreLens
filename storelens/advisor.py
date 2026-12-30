"""Read-only tool-style orchestration. No LLM calls, external actions or automatic tasks."""
from collections import Counter,defaultdict

def recommendations(audit):
    slots=audit["slots"];unreviewed=[s for s in slots if not s["reviewed"]]
    reviewed=[s for s in slots if s["reviewed"]]
    groups=defaultdict(list)
    for s in slots:
        # Unreviewed observations are not confirmed business facts.
        if not s["reviewed"]:
            if s["status"]!="match":groups["review_exception"].append(s["id"])
            else:groups["review_match"].append(s["id"])
        elif s["status"]=="unknown":groups["recheck"].append(s["id"])
        elif s["status"]=="confirmed_gap":groups["restock_check"].append(s["id"])
        elif s["status"]=="misplaced":groups["reset"].append(s["id"])
    policy=[
       ("review_exception","高","优先逐格复核异常候选","查看照片、SKU 证据及 OCR；不要将疑似空位视为库存缺货。"),
       ("restock_check","高","核查已确认正面空位","检查实物后方、库存和补货安排；未查询库存系统。"),
       ("reset","中","核查并恢复标准陈列","核对计划与实际商品，确认陈列调整是否获批。"),
       ("recheck","中","现场重新核查未知项","补拍商品标签、规格或条码，不猜测 SKU。"),
       ("review_match","低","完成剩余匹配候选复核","逐格核实模型候选，全部复核后方可完成巡检。")]
    return {"mode":"rule_based_read_only","audit_id":audit["id"],"status":audit["status"],"reviewed":len(reviewed),"total":len(slots),
        "recommendations":[{"type":key,"priority":priority,"title":title,"action":action,"slots":groups[key],"count":len(groups[key])} for key,priority,title,action in policy if groups[key]],
        "warning":"建议由规则助手读取当前巡检生成，不调用 LLM；不会创建任务、修改库存或执行补货。"}

def portfolio(audits,tasks):
    # Use newest confirmed inspection per store, avoiding double counting repeat inspections.
    confirmed=[a for a in audits if a["status"]=="已确认"]
    latest={}
    for a in sorted(confirmed,key=lambda a:(a.get("finalized_at") or a["created_at"],a["id"]),reverse=True):
        latest.setdefault(a["store"]["id"],a)
    output=[]
    for a in latest.values():
        m=a["metrics"];output.append({"store":a["store"]["name"],"audit_id":a["id"],"total":m["total"],"match":m["match"],"gaps":m["confirmed_gaps"],"misplaced":m["misplaced"],"unknown":m["unknown"],"compliance":m["compliance"],"confirmed_at":a.get("finalized_at",a["created_at"])})
    total=sum(x["total"] for x in output);match=sum(x["match"] for x in output)
    task_counts=Counter(t["status"] for t in tasks)
    return {"stores":output,"confirmed_stores":len(output),"confirmed_audits":len(confirmed),"pending_audits":sum(a["status"]!="已确认" for a in audits),
       "total_slots":total,"match":match,"compliance":round(match/total*100,1) if total else None,"gaps":sum(x["gaps"] for x in output),
       "misplaced":sum(x["misplaced"] for x in output),"unknown":sum(x["unknown"] for x in output),"tasks":dict(task_counts),
       "warning":"仅统计每店最新已确认巡检；不以重复巡检累加货位。正面空位不是库存缺货，不含销量、价格、收入或 ROI。"}
