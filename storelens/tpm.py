"""TPM: deterministic campaigns, reviewed display evidence and budget reservation.
No sales or payment inference from photos, orders or manually entered settlement records.
"""
from __future__ import annotations
import copy,re,math,datetime as dt
from . import dms,sfa
KEYS=("campaigns","executions","claims")
OPS="tpm-ops"; REVIEW="tpm-review"; FINANCE="tpm-finance"
ACTIVE_CLAIMS={"pending","approved","settled"}
CAMPAIGN_STATUS={"draft":"草稿","active":"已发布","closed":"已结案","cancelled":"已取消"}
EXEC_STATUS={"pending":"待审核","accepted":"已验收","rejected":"未通过"}
CLAIM_STATUS={"pending":"待财务审核","approved":"已核准待核销","settled":"已登记核销","rejected":"已退回"}
MAX_MONEY=10**10
class Conflict(ValueError):pass
def empty():return {k:[] for k in KEYS}
def text(v,minlen=1,maxlen=500):return dms.text(v,minlen,maxlen)
def num(v,lo,hi):return dms.number(v,lo,hi)
def find(rows,id,label):return dms.find(rows,id,label)
def require(ok,message):
    if not ok:raise ValueError(message)
def conflict(ok,message):
    if not ok:raise Conflict(message)
def actor_is(actor,expected):require(actor==expected,"操作身份与当前角色不匹配")
def log(o,action,actor,at,note,reference=None):dms.history(o,action,actor,at,note,reference)
def revision(o,p,at):
    conflict(type(p.get("revision")) is int and p["revision"]==o["revision"],"记录已变化，请刷新")
    require(sfa.parse(o["history"][-1]["at"])<=at,"操作时间早于上次事件")
def targets(c,sid):return find([{"id":x["store_id"],**x} for x in c["targets"]],sid,"活动目标门店")
def day_in(c,t):return c["start_date"]<=t.date().isoformat()<=c["end_date"]
def one_decimal(value):return math.copysign(math.floor(abs(value)*10+0.5)/10,value)
def budget(c,claims):
    counts={k:sum(x["amount_cents"] for x in claims if x["campaign_id"]==c["id"] and x["status"]==k) for k in ("pending","approved","settled")}
    total=sum(counts.values())
    return {**counts,"committed":total,"available":c["budget_cents"]-total,"budget":c["budget_cents"]}
def audit_evidence(a,c,t,at):
    require(a["store"]["id"]==t["store_id"],"巡检不属于该目标门店")
    slots=a.get("slots",[])
    require(a["status"]=="已确认" and bool(slots) and all(x.get("reviewed") is True for x in slots),"必须选择已逐格确认的巡检，AI候选不能直接作为验收依据")
    created=sfa.parse(a["created_at"]);final=sfa.parse(a.get("finalized_at"))
    require(day_in(c,created) and day_in(c,final) and sfa.parse(c["activated_at"])<=created<=final<=at,"巡检须在活动发布后的活动期内创建并确认")
    require(sfa.parse(t["assigned_at"])<=created,"巡检早于渠道归属生效")
    require(any(p["sku"]==c["sku"] for p in a.get("products",[])),"巡检目录不包含活动 SKU")
    visible=[x["id"] for x in slots if x.get("observation")=="visible" and x.get("observed")==c["sku"]]
    unknown=sum(x.get("observation")=="unknown" for x in slots)
    return {"audit_id":a["id"],"source":a["source"],"created_at":a["created_at"],"finalized_at":a["finalized_at"],"visible_slots":visible,"facings":len(visible),"total_slots":len(slots),"unknown_slots":unknown,"minimum_facings":c["min_facings"],"rule_pass":len(visible)>=c["min_facings"]}
def command(previous,op,p,channel,stores,products,audits,visits,at=None,idgen=dms.new_id):
    at=at or sfa.now();s=copy.deepcopy(previous);actor=p.get("actor_id")
    assignments=dms.current_assignments(channel)
    if op=="campaign":
        actor_is(actor,OPS)
        code=text(p.get("code"),2,24).upper();require(bool(re.fullmatch(r"[A-Z0-9_-]+",code)),"活动编码仅允许字母数字及 -_")
        conflict(not any(x["code"]==code for x in s["campaigns"]),"活动编码已存在")
        sku=p.get("sku");prod=next((x for x in products if x["sku"]==sku),None);require(prod is not None,"活动 SKU 不在目录")
        start=sfa.day(p.get("start_date"));end=sfa.day(p.get("end_date"))
        require(at.date()<=start<=end<=at.date()+dt.timedelta(days=180),"活动日期须在今天至未来180天，结束不早于开始")
        amount=num(p.get("budget_cents"),1,MAX_MONEY);cap=num(p.get("store_cap_cents"),1,amount)
        facings=num(p.get("min_facings"),1,72)
        ids=p.get("store_ids");require(isinstance(ids,list) and 1<=len(ids)<=100 and all(isinstance(i,str) for i in ids) and len(set(ids))==len(ids),"请选择1–100家不重复的目标门店")
        ts=[]
        for sid in ids:
            store=find(stores,sid,"门店");a=assignments.get(sid);require(a is not None,"目标门店必须已绑定经销商")
            dealer=find(channel["distributors"],a["distributor_id"],"经销商")
            ts.append({"store_id":sid,"store_name":store["name"],"assignment_id":a["id"],"assigned_at":a["assigned_at"],"distributor_id":dealer["id"],"distributor_name":dealer["name"]})
        r={"id":idgen("campaign"),"code":code,"name":text(p.get("name"),2,100),"sku":sku,"product_name":prod["name"],"start_date":start.isoformat(),"end_date":end.isoformat(),"budget_cents":amount,"store_cap_cents":cap,"min_facings":facings,"policy":text(p.get("policy"),5,500),"targets":ts,"status":"draft","created_at":sfa.stamp(at),"activated_at":None,"closed_at":None,"revision":0,"history":[],"origin":"local"}
        log(r,"create",actor,at,r["policy"]);s["campaigns"].append(r)
    elif op=="campaign_action":
        actor_is(actor,OPS);r=find(s["campaigns"],p.get("campaign_id"),"活动");revision(r,p,at);act=p.get("action");note=text(p.get("note",""),5,500)
        if act=="activate":
            conflict(r["status"]=="draft","只有草稿可以发布")
            require(at.date()<=sfa.day(r["end_date"]),"活动已过期")
            for t in r["targets"]:
                conflict(assignments.get(t["store_id"],{}).get("id")==t["assignment_id"],"目标门店归属已变化，请取消草稿并重新建档")
            ids={t["store_id"] for t in r["targets"]}
            for other in s["campaigns"]:
                conflict(not (other["id"]!=r["id"] and other["status"] in ("active","closed") and other["sku"]==r["sku"] and other["start_date"]<=r["end_date"] and other["end_date"]>=r["start_date"] and ids.intersection(t["store_id"] for t in other["targets"])),"同门店、同SKU活动期重叠，禁止重复政策")
            r.update(status="active",activated_at=sfa.stamp(at))
        elif act=="cancel":
            conflict(r["status"]=="draft","仅草稿可以取消");r["status"]="cancelled"
        elif act=="close":
            conflict(r["status"]=="active","仅已发布活动可以结案")
            conflict(at.date()>sfa.day(r["end_date"]),"须等活动结束后结案")
            conflict(not any(e["campaign_id"]==r["id"] and e["status"]=="pending" for e in s["executions"]),"仍有待审核执行证据")
            conflict(not any(x["campaign_id"]==r["id"] and x["status"] in ("pending","approved") for x in s["claims"]),"仍有未处理费用申请或待核销费用")
            r.update(status="closed",closed_at=sfa.stamp(at))
        else:raise ValueError("未知活动操作")
        log(r,act,actor,at,note)
    elif op=="execution":
        sfa.actor_for(actor,"rep")
        c=find(s["campaigns"],p.get("campaign_id"),"活动");t=targets(c,p.get("store_id"))
        conflict(c["status"]=="active","只有已发布活动可提交执行证据")
        conflict(assignments.get(t["store_id"],{}).get("id")==t["assignment_id"],"目标门店归属已变化，不能在旧政策下提交新证据")
        conflict(not any(e["campaign_id"]==c["id"] and e["store_id"]==t["store_id"] and e["status"] in ("pending","accepted") for e in s["executions"]),"该门店已有待审或已验收证据")
        a=find(audits,p.get("audit_id"),"巡检")
        conflict(not any(e["campaign_id"]==c["id"] and e["evidence"]["audit_id"]==a["id"] for e in s["executions"]),"同一活动不可重复提交同一巡检，退回后请补充新巡检")
        ev=audit_evidence(a,c,t,at)
        vid=p.get("visit_id")
        if vid:
            v=find(visits,vid,"拜访")
            require(v["status"]=="approved" and v["audit_id"]==a["id"] and v["store_id"]==t["store_id"] and v["rep_id"]==actor and sfa.parse(v["reviewed_at"])<=at,"关联拜访须由本人执行、已主管验收且关联本次巡检")
        ev["visit_id"]=vid or None
        r={"id":idgen("execution"),"campaign_id":c["id"],"store_id":t["store_id"],"store_name":t["store_name"],"distributor_id":t["distributor_id"],"distributor_name":t["distributor_name"],"assignment_id":t["assignment_id"],"evidence":ev,"status":"pending","submitted_by":actor,"created_at":sfa.stamp(at),"revision":0,"history":[],"origin":"local"}
        log(r,"submit",actor,at,text(p.get("note"),5,500));s["executions"].append(r)
    elif op=="execution_action":
        actor_is(actor,REVIEW);r=find(s["executions"],p.get("execution_id"),"执行证据");revision(r,p,at)
        c=find(s["campaigns"],r["campaign_id"],"活动");conflict(c["status"]=="active" and r["status"]=="pending","仅已发布活动的待审证据可审核")
        note=text(p.get("note"),5,500);act=p.get("action")
        if act=="accept":
            conflict(r["evidence"]["rule_pass"],"确认货位不足，不能通过陈列政策验收")
            r["status"]="accepted"
        elif act=="reject":r["status"]="rejected"
        else:raise ValueError("未知证据操作")
        log(r,act,actor,at,note)
    elif op=="claim":
        c=find(s["campaigns"],p.get("campaign_id"),"活动");e=find(s["executions"],p.get("execution_id"),"执行证据")
        actor_is(actor,dms.warehouse(e["distributor_id"]))
        conflict(c["status"]=="active" and e["campaign_id"]==c["id"] and e["status"]=="accepted","费用申请必须关联该已发布活动的已验收执行证据")
        conflict(not any(x["campaign_id"]==c["id"] and x["store_id"]==e["store_id"] and x["status"] in ACTIVE_CLAIMS for x in s["claims"]),"每活动每店只允许一笔有效费用申请")
        amount=num(p.get("amount_cents"),1,c["store_cap_cents"])
        conflict(amount<=budget(c,s["claims"])["available"],"活动预算余额不足，未占用任何费用")
        ref=dms.ref(p.get("reference"));conflict(not any(x["reference"].casefold()==ref.casefold() for x in s["claims"]),"费用凭证号已使用")
        r={"id":idgen("claim"),"campaign_id":c["id"],"execution_id":e["id"],"store_id":e["store_id"],"store_name":e["store_name"],"distributor_id":e["distributor_id"],"distributor_name":e["distributor_name"],"amount_cents":amount,"reference":ref,"settlement_reference":None,"status":"pending","created_at":sfa.stamp(at),"revision":0,"history":[],"origin":"local"}
        log(r,"submit_claim",actor,at,text(p.get("note"),5,500),ref);s["claims"].append(r)
    elif op=="claim_action":
        actor_is(actor,FINANCE);r=find(s["claims"],p.get("claim_id"),"费用申请");revision(r,p,at)
        c=find(s["campaigns"],r["campaign_id"],"活动");conflict(c["status"]=="active","活动已结束不可处理费用")
        act=p.get("action");note=text(p.get("note"),5,500);ref=None
        if act=="approve":
            conflict(r["status"]=="pending","仅待财务审核申请可核准");r["status"]="approved"
        elif act=="reject":
            conflict(r["status"] in ("pending","approved"),"仅未核销申请可退回释放预算");r["status"]="rejected"
        elif act=="settle":
            conflict(r["status"]=="approved","仅已核准申请可登记核销")
            ref=dms.ref(p.get("reference"));conflict(not any((x.get("settlement_reference") or "").casefold()==ref.casefold() for x in s["claims"]),"核销凭证号已使用")
            r.update(status="settled",settlement_reference=ref)
        else:raise ValueError("未知费用操作")
        log(r,act,actor,at,note,ref)
    else:raise ValueError("未知 TPM 操作")
    return s,copy.deepcopy(r)
def reconcile(s):
    """Validate budget pools and link integrity after every command."""
    issues=[];seen_refs=set();seen_settlements=set();live=set();campaigns={c["id"]:c for c in s["campaigns"]};executions={e["id"]:e for e in s["executions"]}
    for c in campaigns.values():
        if budget(c,s["claims"])["available"]<0:issues.append(c["id"]+":超预算")
    for x in s["claims"]:
        c=campaigns.get(x["campaign_id"]);e=executions.get(x["execution_id"]);key=(x["campaign_id"],x["store_id"])
        if not c or not e or e["campaign_id"]!=x["campaign_id"] or e["store_id"]!=x["store_id"] or e["distributor_id"]!=x["distributor_id"] or e["status"]!="accepted" or not 0<x["amount_cents"]<=c["store_cap_cents"]:issues.append(x["id"]+":费用证据或金额不一致")
        ref=x["reference"].casefold()
        if ref in seen_refs:issues.append(x["id"]+":重复费用凭证")
        seen_refs.add(ref)
        if x["status"] in ACTIVE_CLAIMS:
            if key in live:issues.append(x["id"]+":重复有效费用")
            live.add(key)
        if x["status"]=="settled":
            ref=(x.get("settlement_reference") or "").casefold()
            if not ref or ref in seen_settlements:issues.append(x["id"]+":核销凭证无效")
            seen_settlements.add(ref)
    return {"ok":not issues,"campaigns_checked":len(campaigns),"claims_checked":len(s["claims"]),"issues":issues}
def scenario(p):
    """Equal-duration, manually entered what-if inputs. Not measured causal uplift."""
    baseline=num(p.get("baseline_units"),0,10000000);promo=num(p.get("promotion_units"),0,10000000)
    margin=num(p.get("contribution_cents_per_unit"),0,1000000);spend=num(p.get("spend_cents"),0,MAX_MONEY);other=num(p.get("other_cost_cents"),0,MAX_MONEY)
    delta=promo-baseline;gross=delta*margin;cost=spend+other;net=gross-cost
    return {"baseline_units":baseline,"promotion_units":promo,"incremental_units":delta,"incremental_contribution_cents":gross,"total_cost_cents":cost,"net_incremental_contribution_cents":net,"roi_pct":one_decimal(net/cost*100) if cost else None,"break_even_incremental_units":(cost+margin-1)//margin if margin else None,"warning":"纯情景测算；基准和活动期须同天数、可比门店及同SKU，增量仅是输入差值，未控制季节性、价格和客流；不是实际归因ROI。"}
def projection(s,channel,stores,products,audits,visits,at=None,scope="local"):
    at=at or sfa.now();current=dms.current_assignments(channel);cs=[]
    for c in s["campaigns"]:
        ee=[e for e in s["executions"] if e["campaign_id"]==c["id"]];xx=[x for x in s["claims"] if x["campaign_id"]==c["id"]]
        ts=[]
        for t in c["targets"]:
            es=[e for e in ee if e["store_id"]==t["store_id"]];last=next((e for e in es if e["status"] in ("pending","accepted")),None) or max(es,key=lambda e:sfa.parse(e["created_at"]),default=None)
            xs=[x for x in xx if x["store_id"]==t["store_id"]];live=next((x for x in xs if x["status"] in ACTIVE_CLAIMS),None);options=[]
            valid=current.get(t["store_id"],{}).get("id")==t["assignment_id"]
            if valid and c["status"]=="active" and not any(e["status"] in ("pending","accepted") for e in es):
                for a in audits:
                    if any(e["evidence"]["audit_id"]==a["id"] for e in ee):continue
                    try:ev=audit_evidence(a,c,t,at)
                    except (ValueError,KeyError,TypeError):continue
                    ev["visits"]=[{"id":v["id"],"rep_id":v["rep_id"]} for v in visits if v["status"]=="approved" and v["audit_id"]==a["id"] and v["store_id"]==t["store_id"] and sfa.parse(v["reviewed_at"])<=at]
                    options.append(ev)
            ts.append({**t,"assignment_current":valid,"execution_id":last["id"] if last else None,"execution_status":last["status"] if last else "missing","claim_id":live["id"] if live else None,"claim_status":live["status"] if live else "none","eligible_audits":options})
        accepted=sum(t["execution_status"]=="accepted" for t in ts)
        cs.append({**c,"targets":ts,"budget":budget(c,xx),"accepted_stores":accepted,"coverage_pct":one_decimal(100*accepted/len(ts)),"pending_executions":sum(t["execution_status"]=="pending" for t in ts),"overdue":c["status"]=="active" and at.date()>sfa.day(c["end_date"])})
    active=[c for c in cs if c["status"] in ("active","closed")]
    total=sum(len(c["targets"]) for c in active);accepted=sum(c["accepted_stores"] for c in active)
    summary={"campaigns":len(cs),"active_campaigns":sum(c["status"]=="active" for c in cs),"closed_campaigns":sum(c["status"]=="closed" for c in cs),"draft_campaigns":sum(c["status"]=="draft" for c in cs),"target_store_campaigns":total,"accepted_store_campaigns":accepted,"coverage_pct":one_decimal(100*accepted/total) if total else None,"budget_cents":sum(c["budget_cents"] for c in active),"pending_cents":sum(c["budget"]["pending"] for c in active),"approved_cents":sum(c["budget"]["approved"] for c in active),"settled_cents":sum(c["budget"]["settled"] for c in active),"available_cents":sum(c["budget"]["available"] for c in active if c["status"]=="active"),"closed_unspent_cents":sum(c["budget"]["available"] for c in active if c["status"]=="closed"),"pending_executions":sum(c["pending_executions"] for c in active),"pending_claims":sum(x["status"]=="pending" for x in s["claims"])}
    ds={x["id"]:x for x in channel["distributors"]}
    return {"scope":scope,"as_of":sfa.stamp(at),"campaigns":sorted(cs,key=lambda c:c["created_at"],reverse=True),"executions":sorted(s["executions"],key=lambda e:e["created_at"],reverse=True),"claims":sorted(s["claims"],key=lambda x:x["created_at"],reverse=True),"stores":[{"id":st["id"],"name":st["name"],"distributor_name":ds[current[st["id"]]["distributor_id"]]["name"]} for st in stores if st["id"] in current],"products":[{"sku":p["sku"],"name":p["name"]} for p in products],"distributors":channel["distributors"],"summary":summary,"reconciliation":reconcile(s),"warning":"仅已确认巡检的目标 SKU 正面货位作为陈列证据；不判断促销价格、物料真实性、实际销量或真实费用支付。预算占用含待审、核准、已登记核销。角色与凭证均为本地模拟；预算与陈列不改变 DMS 库存。"}
