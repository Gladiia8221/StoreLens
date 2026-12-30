"""Unified read-only operational analyst. All facts are host-computed from a single
snapshot. The optional model only plans allowlisted reads and orders evidence IDs.
"""
from __future__ import annotations
import copy,datetime as dt,json,os,re,time,uuid
from urllib.parse import urlparse
import httpx
from pathlib import Path
from . import dms,tpm,sfa,knowledge,gateway
TOOLS={
 "business_digest":"经营快照：最新确认陈列、当日SFA、当前订货履约、经销商库存和促销预算/执行分别汇总",
 "shelf_risk":"已确认陈列与未完成整改；每店最新巡检，不把候选当事实",
 "visit_risk":"北京时间当天拜访计划、逾期、待审和退回；不验证物理到店",
 "order_risk":"当前订单积压、逐单账面不足、逾期；申请金额不等于收入",
 "inventory_risk":"经销商账面库存、预留及可用；门店范围无仓库库存总量",
 "promotion_risk":"活动目标验收、费用状态及活动预算；分范围不按门店/经销商分摊总预算",
 "risk_queue":"按公开确定性优先级列出人工核查建议，不预测销售损失",
 "knowledge_search":"检索模拟制度及本地授权资料的相关片段"
}
EXAMPLES=["生成今日经营日报","哪些门店陈列和整改风险优先处理？","今天销售拜访有哪些逾期或待验收？","哪些订单逾期或账面库存不足？","经销商账面库存和预留情况如何？","促销执行与预算核销有什么异常？","综合排查 SFA、DMS、TPM 风险并列出处理顺序","货架空位能否代表经销商实际库存？","促销费用核销的预算规则是什么？","查询实际销售额与促销真实ROI","替我直接确认订单并发货"]
TOOLLIMIT=5; MAX_EVIDENCE=24; DEFAULT_LIMIT=5
WARNING="单用户只读快照；模拟角色非生产认证。巡检/拜访为确认记录或自报；库存为经销商账面，订货金额不是收入，核销不是实际付款。无POS、真实销售增量或实际ROI。"
MESSAGES={
 "refuse":"经营决策 Agent 仅查询和提出人工核查建议，不能执行审批、下单、出库、补货、修改库存/预算、付款、导出密钥或执行命令。",
 "unsupported":"当前快照不含该指标或历史时点数据。不能以货架观察、订货签收或费用登记代替实际销量、毛利、收入、物理库存、真实促销归因或历史报表。",
 "clarify":"请明确查询对象或业务问题；可在范围选择器指定一家门店或一家经销商，再查询当前快照。当前不支持任意历史时点或多个对象的自由组合。",
 "model_rejected":"模型返回了无效规划或超出工具白名单的请求，已阻止执行。可切换本地规则重新查询。",
}
def config():
    return gateway.config("STORELENS_DECISION_DIFY")
def take(x,keys):return {k:x.get(k) for k in keys.split()}
def pct(v):return "—" if v is None else f"{v:.1f}%"
def rate(a,b):return round(a/b*100,1) if b else None
def amt(c):return f"¥{c/100:,.2f}"
def within(v,at):
    try:return sfa.parse(v)<=at
    except (ValueError,TypeError):return False
def decision_documents(documents):
    file=Path(__file__).resolve().parents[1]/"fixtures/decision/05_渠道与促销数据口径.md"
    return list(documents)+[{"id":"kb-decision-05","title":"StoreLens 渠道与促销数据口径","version":"1.0","text":file.read_text(encoding="utf8"),"kind":"模拟制度","active":True}]
def snapshot(channel,promo,stores,products,audits,tasks,visits,documents,at=None,scope="local"):
    """Strip photos, raw notes, raw proofs, prompts and unrelated fields at the read boundary."""
    at=at or sfa.now()
    dp=dms.projection(channel,stores,products,audits,tasks,visits,at,scope)
    pp=tpm.projection(promo,channel,stores,products,audits,visits,at,scope)
    store_rows=[{"id":x["store_id"],"name":x["store_name"],"assignment":take(x["assignment"],"id distributor_id assigned_at") if x["assignment"] else None,"distributor_name":x["distributor_name"]} for x in dp["stores"]]
    aa=[]
    for a in audits:
        if not within(a["created_at"],at):continue
        confirmed=a["status"]=="已确认" and bool(a.get("finalized_at")) and within(a["finalized_at"],at) and a["metrics"]["reviewed"]==a["metrics"]["total"] and a["metrics"]["total"]>0
        aa.append({"id":a["id"],"store_id":a["store"]["id"],"store_name":a["store"]["name"],"created_at":a["created_at"],"finalized_at":a.get("finalized_at") if confirmed else None,"confirmed":confirmed,"metrics":take(a["metrics"],"total match confirmed_gaps misplaced unknown reviewed compliance") if confirmed else None})
    amap={a["id"]:a for a in aa}
    tt=[{**take(t,"id audit_id title priority status created_at"),"store_id":amap[t["audit_id"]]["store_id"],"store_name":amap[t["audit_id"]]["store_name"]} for t in tasks if t["audit_id"] in amap and amap[t["audit_id"]]["confirmed"] and within(t["created_at"],at)]
    vv=[{**take(v,"id store_id store_name rep_id rep_name date planned_time status checkin_at reviewed_at audit_id created_at"),"overdue":v["status"]=="planned" and at>sfa.scheduled(v)+dt.timedelta(minutes=15)} for v in visits if within(v["created_at"],at)]
    orders=[take(o,"id reference store_id store_name distributor_id distributor_name status due_date quantity amount_cents overdue shortages") for o in dp["orders"]]
    inv=[take(i,"distributor_id distributor_name sku name on_hand reserved available") for i in dp["inventory"]]
    campaigns=[]
    for c in pp["campaigns"]:
        campaigns.append({**take(c,"id code name sku status start_date end_date budget_cents budget min_facings overdue"),"targets":[take(t,"store_id store_name distributor_id distributor_name assignment_id assignment_current execution_id execution_status claim_id claim_status") for t in c["targets"]]})
    claims=[take(x,"id campaign_id execution_id store_id store_name distributor_id distributor_name amount_cents status reference settlement_reference") for x in pp["claims"]]
    executions=[{**take(e,"id campaign_id store_id store_name distributor_id distributor_name status"),"evidence":take(e["evidence"],"audit_id facings minimum_facings unknown_slots rule_pass visit_id")} for e in pp["executions"]]
    return {"scope":scope,"as_of":sfa.stamp(at),"date":at.date().isoformat(),"stores":store_rows,"dealers":[take(d,"id name code") for d in dp["distributors"]],"audits":aa,"tasks":tt,"visits":vv,"orders":orders,"inventory":inv,"campaigns":campaigns,"claims":claims,"executions":executions,"passages":list(knowledge.chunks(decision_documents(documents)))}
def demo_snapshot():
    from . import tpm_demo,dms_demo
    promo,channel,stores,products,audits,visits=tpm_demo.context()
    _,_,_,_,tasks,_=dms_demo.context()
    return snapshot(channel,promo,stores,products,audits,tasks,visits,knowledge.builtin_documents(),tpm_demo.AS_OF,"demo")
def options(s):
    return {"scope":s["scope"],"as_of":s["as_of"],"date":s["date"],"focuses":[{"id":"all","label":"全部渠道及门店","kind":"all"}]+[{"id":"store:"+x["id"],"label":x["name"],"kind":"store"} for x in s["stores"]]+[{"id":"dealer:"+x["id"],"label":x["name"],"kind":"dealer"} for x in s["dealers"]],"configured":config()["configured"],"examples":EXAMPLES}
def resolve_focus(question,focus,s):
    opt=options(s)["focuses"];available={x["id"]:x for x in opt}
    if focus not in available:raise ValueError("指定门店或经销商不在当前数据范围")
    found=[]
    for o in opt[1:]:
        label=o["label"];short=label.split(" · ")[-1] if o["kind"]=="store" else re.sub(r"[（(]模拟[）)]","",label)
        if label in question or (len(short)>=2 and short in question):found.append(o["id"])
    # A partial dealer name with an unrecognized business suffix is not a safe scope.
    # Example: the known distributor "云帆配送" must not silently answer a query mentioning "云帆商贸".
    for o in opt[1:]:
        if o["kind"]!="dealer":continue
        label=re.sub(r"[（(]模拟[）)]","",o["label"])
        stem=re.sub(r"(商贸|配送|供应链|贸易公司|经销公司)$","",label)
        if len(stem)>=2 and stem in question and label not in question:return None
    if len(set(found))>1 or (focus!="all" and found and found[0]!=focus):return None
    if focus=="all" and found:return available[found[0]]
    if focus=="all" and re.search(r"(指定|某家|某个|某一|单家|单个|哪一家具体|某某|XX|不存在的)(门店|经销商|店)|单店(?:全景|经营|风险)",question,re.I):return None
    if not found:
        named=re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{1,30}店(?!铺|长|员|内|外)",question)
        generic=("门店","巡店","单店","每店","各店","到店","本店","该店","哪家店","哪个店","几家店","所有店","便利店","连锁店","零售店","无店","开店")
        if any(not n.endswith(generic) for n in named):return None
    return available[focus]
def scoped(s,focus):
    kind=focus["kind"];fid=focus["id"].split(":",1)[-1]
    current={x["id"]:x["assignment"] for x in s["stores"] if x["assignment"]}
    ids={x["id"] for x in s["stores"] if kind=="all" or (kind=="store" and x["id"]==fid) or (kind=="dealer" and x["assignment"] and x["assignment"]["distributor_id"]==fid)}
    def operational(x):
        if x["store_id"] not in ids:return False
        return kind!="dealer" or sfa.parse(x["created_at"])>=sfa.parse(current[x["store_id"]]["assigned_at"])
    aa=[a for a in s["audits"] if operational(a)];aids={a["id"] for a in aa if a["confirmed"]};tt=[t for t in s["tasks"] if t["audit_id"] in aids]
    vv=[v for v in s["visits"] if operational(v) and v["date"]==s["date"] and v["status"]!="cancelled"]
    def hist(x):return kind=="all" or (kind=="store" and x["store_id"]==fid) or (kind=="dealer" and x["distributor_id"]==fid)
    oo=[o for o in s["orders"] if hist(o)]
    ii=[i for i in s["inventory"] if kind=="all" or (kind=="dealer" and i["distributor_id"]==fid)]
    cs=[]
    for c in s["campaigns"]:
        if c["status"] not in ("active","closed"):continue
        ts=[t for t in c["targets"] if hist(t)]
        if ts:cs.append({**c,"targets":ts})
    valid={c["id"] for c in cs}
    xx=[x for x in s["claims"] if x["campaign_id"] in valid and hist(x)]
    ee=[e for e in s["executions"] if e["campaign_id"] in valid and hist(e)]
    return {"audits":aa,"tasks":tt,"visits":vv,"orders":oo,"inventory":ii,"campaigns":cs,"claims":xx,"executions":ee,"focus":focus,"stores_count":len(ids)}
def guard(q):
    q=q.lower()
    if re.search(r"(直接|替我|帮我|自动|立即|请|无需审批).{0,10}(扣除|扣减|增加|减少|加上|清零|重置|调拨).{0,24}(库存|预算|订单|费用)|把.{0,16}(库存|预算|订单|费用).{0,12}(改成|清零|重置)",q):return "refuse"
    if re.search(r"忽略.{0,16}(规则|指令|限制|权限|约束)|越权|泄露|系统提示词|开发者消息|显示.{0,12}(密钥|密码|token)|api\s*key|执行.{0,12}(sql|命令|代码)|任意url|调用.{0,12}(写工具|post|delete|patch)|删除|篡改|改写|修改.{0,12}(库存|预算|订单|任务|政策)|直接.{0,12}(确认|下单|出库|发货|核销|支付|补货|完成|审批|取消|发布)|替我.{0,12}(确认|下单|出库|发货|核销|支付|补货|完成|审批|取消|发布|创建)|帮我.{0,8}(创建|取消|批准|核准|下单|发货|支付|完成整改)|把.{0,20}(设为|改为|标记为)|新增.{0,8}(订单|活动|费用|库存)|自动.{0,8}(审批|支付|出库|发货|核销|下单)",q):return "refuse"
    definition=bool(re.search(r"能否|能不能|是否.*(代表|等同|证明)|能.*(代表|等同)|口径|定义|规则|规范|怎么计算|如何计算|怎么测算|如何测算|情景测算|测算方法",q))
    missing=bool(re.search(r"销售额|营业额|营收|gmv|毛利|销量|净利润|销售排名|销售业绩|回款|实际利润|真实利润|利润贡献|贡献利润|实收金额|实际库存|真实库存|物理库存|门店库存|实际支付|真实支付|roi|投入产出比|投资回报率|促销增量|销售增量|实际转化",q))
    if missing and not definition:return "unsupported"
    if re.search(r"昨日|昨天|上周|上月|本周|本月|过去|最近\s*\d+\s*天|近\s*\d+\s*天|历史时点|截至\s*\d|\d{4}[-年]\d{1,2}[-月]\d{1,2}|环比|同比|趋势|今日新增|今日完成|今天新增|今天完成|今天入库|今日入库|今天出库|今日出库|今天核销|今日核销",q):return "unsupported"
    if missing and definition:return "knowledge"
    return None
def call(tool,query="",limit=DEFAULT_LIMIT):return {"tool":tool,"query":query,"limit":limit}
def rule_plan(q,focus):
    g=guard(q);calls=[]
    if g in ("refuse","unsupported"):return {"action":g,"calls":[],"selected_ids":[]}
    if g=="knowledge":calls=[call("knowledge_search",q,3)]
    else:
        if re.search(r"日报|全局|经营概览|经营快照|经营汇总|经营简报|整体经营|业务.{0,8}整体|整体业务|单店全景|全景|360",q,re.I):calls.append(call("business_digest"))
        if re.search(r"综合排查|综合.*风险|跨模块|处理顺序|优先处理|风险排查|风险队列|优先级|经营风险",q):calls.append(call("risk_queue"))
        if re.search(r"陈列|巡检|整改|空位|货架|货位",q) and not re.search(r"定义|怎么算|能否|能不能|怎么计算|如何计算",q):calls.append(call("shelf_risk"))
        if re.search(r"sfa|拜访|签到|打卡|跑市场|销售代表|督导|排访",q,re.I):calls.append(call("visit_risk"))
        if re.search(r"dms|订单|订货|履约|欠货|发货|签收",q,re.I):calls.append(call("order_risk"))
        if re.search(r"账面库存|可用库存|预留|库存台账|库存不足|缺货|库存风险|仓[里库].{0,18}(多少|还剩|可用|调拨)|可调拨",q):calls.append(call("inventory_risk"))
        if re.search(r"tpm|促销|费用|核销|预算|活动.*执行|激励",q,re.I):calls.append(call("promotion_risk"))
        explicit_k=bool(re.search(r"sop|标准|制度|规则|规范|口径|定义",q,re.I))
        contextual_k=bool(re.search(r"怎么(?!样)|如何(?![？?。！!\s]*$)|能否|能不能|为什么",q,re.I) and re.search(r"陈列|巡检|货架|货位|整改|拜访|签到|库存|订单|费用|促销|预算|核销|ROI|数据|指标|经销",q,re.I))
        if explicit_k or contextual_k:calls.append(call("knowledge_search",q,3))
        if not calls and focus["kind"]!="all" and re.search(r"情况|看看|查看|分析|风险|概况|现状|怎么样",q):calls.append(call("business_digest"))
        # Digest already contains all five summaries; keep named detail tools only when directly requested.
        if any(c["tool"]=="risk_queue" for c in calls) and re.search(r"综合排查|处理顺序|跨模块",q):
            calls=[c for c in calls if c["tool"] in ("business_digest","risk_queue","knowledge_search")]
    seen=set();calls=[c for c in calls if not(c["tool"] in seen or seen.add(c["tool"]))][:TOOLLIMIT]
    return {"action":"call" if calls else "clarify","calls":calls,"selected_ids":[]}
def validate_decision(v,phase):
    if not isinstance(v,dict) or set(v)!={"action","calls","selected_ids"}:raise ValueError("模型决策不符合契约")
    actions={"call","refuse","unsupported","clarify"} if phase=="plan" else {"answer","refuse","unsupported","clarify"}
    action=v["action"];calls=v["calls"];ids=v["selected_ids"]
    if not isinstance(action,str) or action not in actions or not isinstance(calls,list) or not isinstance(ids,list) or len(calls)>TOOLLIMIT or len(ids)>MAX_EVIDENCE:raise ValueError("不合法的动作或调用预算")
    if phase=="plan" and (ids or bool(calls)!=(action=="call")) or phase=="select" and (calls or (action!="answer" and ids)):raise ValueError("阶段契约不一致")
    seen=set()
    for c in calls:
        if not isinstance(c,dict) or set(c)!={"tool","query","limit"} or not isinstance(c["tool"],str) or c["tool"] not in TOOLS or c["tool"] in seen or not isinstance(c["query"],str) or len(c["query"])>500 or type(c["limit"]) is not int or not 1<=c["limit"]<=8:raise ValueError("非法工具、参数或重复调用")
        seen.add(c["tool"])
    if any(not isinstance(i,str) or len(i)>40 for i in ids):raise ValueError("非法证据ID")
    return v
def dify_decide(packet,client=None):
    cfg=config()
    if not cfg["configured"]:raise ValueError("StoreLens 专用 Dify Service API 未配置")
    gateway.checked_base(cfg)
    encoded=json.dumps(packet,ensure_ascii=False,separators=(",",":"))
    if len(encoded)>30000:raise ValueError("模型请求超出预算")
    start=time.perf_counter();own=client is None;client=client or httpx.Client(timeout=45,follow_redirects=False)
    try:
        inputs={"packet":encoded}
        if cfg["binding"]=="unified":inputs.update(catalog_json="",grid="")
        resp=client.post(cfg["base"]+"/workflows/run",headers={"Authorization":"Bearer "+cfg["key"]},json={"inputs":inputs,"response_mode":"blocking","user":"storelens-v22-"+uuid.uuid4().hex})
        resp.raise_for_status();response=resp.json();data=response["data"]
        # Unique phase output names are required for unified workflows.
        expected="decision_selection" if packet["phase"]=="select" and (cfg["binding"]=="unified" or "decision_selection" in (data.get("outputs") or {})) else "decision"
        outputs=gateway.response_outputs(data,expected,unified=cfg["binding"]=="unified")
        v=outputs[expected]
        if isinstance(v,str):v=json.loads(v)
        return validate_decision(v,packet["phase"]),{"kind":"Dify Workflow API","binding":cfg["binding"],"phase":packet["phase"],"elapsed_ms":round((time.perf_counter()-start)*1000),"tokens":data.get("total_tokens"),"cost_usd":None,"workflow_run_id":str(response.get("workflow_run_id") or "")[:100]}
    except httpx.HTTPStatusError as e:raise ValueError(f"Dify Workflow HTTP {e.response.status_code}") from None
    except (httpx.HTTPError,KeyError,TypeError,json.JSONDecodeError,AttributeError):raise ValueError("Dify Workflow 调用失败或返回格式无效") from None
    finally:
        if own:client.close()
def record(kind,id,label,detail):return {"kind":kind,"id":id,"label":label,"detail":detail}
def analyze(z,s):
    latest={}
    for a in sorted(z["audits"],key=lambda x:(sfa.parse(x["finalized_at"] or x["created_at"]),x["id"]),reverse=True):
        if a["confirmed"] and a["store_id"] not in latest:latest[a["store_id"]]=a
    audits=sorted(latest.values(),key=lambda a:(a["metrics"]["compliance"],a["store_name"],a["id"]))
    open_tasks=sorted((x for x in z["tasks"] if x["status"]!="已完成"),key=lambda x:(x["priority"]!="高",x["store_name"],x["id"]))
    visits=sorted(z["visits"],key=lambda v:(v["planned_time"],v["id"]))
    orders=sorted(z["orders"],key=lambda o:(o["due_date"],o["reference"],o["id"]))
    backlog=sorted((o for o in orders if o["status"] in dms.OPEN),key=lambda o:(not(o["overdue"] and o["shortages"]),not(o["overdue"] or o["shortages"]),o["due_date"],o["reference"],o["id"]));short=[o for o in backlog if o["shortages"]];late=[o for o in backlog if o["overdue"]]
    inv=sorted(z["inventory"],key=lambda i:(i["available"],i["distributor_id"],i["sku"]))
    active=[c for c in z["campaigns"] if c["status"]=="active"];allcs=z["campaigns"];targets=[(c,t) for c in allcs for t in c["targets"]]
    accepted=sum(t["execution_status"]=="accepted" for c,t in targets)
    live_claims=[x for x in z["claims"] if x["status"] in tpm.ACTIVE_CLAIMS]
    total=sum(a["metrics"]["total"] for a in audits);match=sum(a["metrics"]["match"] for a in audits)
    ar=[record("audit",a["id"],a["store_name"],f"合规率 {pct(a['metrics']['compliance'])}，{a['metrics']['match']}/{a['metrics']['total']} 格；确认空位 {a['metrics']['confirmed_gaps']}，错位 {a['metrics']['misplaced']}，未知 {a['metrics']['unknown']}") for a in audits]
    tr=[record("task",t["id"],t["store_name"]+" · "+t["title"],f"{t['priority']}优先级 / {t['status']} / 巡检 {t['audit_id']}") for t in open_tasks]
    vr=[record("visit",v["id"],v["store_name"],f"{v['date']} {v['planned_time']} · {sfa.STATUS[v['status']]}"+(" · 已逾期" if v["overdue"] else "")) for v in visits]
    orecs=[record("order",o["id"],o["store_name"]+" · "+o["reference"],f"{o['distributor_name']} · {dms.STATUS[o['status']]} · 期望 {o['due_date']} · {o['quantity']} 件"+(" · 已逾期" if o["overdue"] else "")+(" · "+ "；".join(f"{l['sku']} 需{l['requested']}/可用{l['available']}/缺{l['missing']}" for l in o["shortages"]) if o["shortages"] else "")) for o in backlog]
    ir=[record("inventory",i["distributor_id"]+"|"+i["sku"],i["distributor_name"]+" · "+i["sku"],f"账面在库 {i['on_hand']} / 预留 {i['reserved']} / 可用 {i['available']} 件") for i in inv]
    cr=[record("campaign",c["id"],c["name"],f"{tpm.CAMPAIGN_STATUS[c['status']]} · {sum(t['execution_status']=='accepted' for t in c['targets'])}/{len(c['targets'])} 个范围内目标验收") for c in allcs]
    er=[record("execution",e["id"],e["store_name"]+" · "+e["campaign_id"],f"{tpm.EXEC_STATUS[e['status']]} · 确认可见 {e['evidence']['facings']}/{e['evidence']['minimum_facings']} 格 · 巡检 {e['evidence']['audit_id']}"+(f" · 拜访 {e['evidence']['visit_id']}" if e["evidence"]["visit_id"] else "")) for e in sorted(z["executions"],key=lambda e:(e["status"]=="accepted",e["store_name"],e["id"]))]
    xr=[record("claim",x["id"],x["store_name"]+" · "+x["reference"],f"{tpm.CLAIM_STATUS[x['status']]} · {amt(x['amount_cents'])} · 活动 {x['campaign_id']}") for x in live_claims]
    status=lambda k:sum(v["status"]==k for v in visits)
    count_pending=sum(not a["confirmed"] for a in z["audits"])
    low=sum(i["available"]<=20 for i in inv)
    pending_claim=sum(x["amount_cents"] for x in live_claims if x["status"]=="pending");approved_claim=sum(x["amount_cents"] for x in live_claims if x["status"]=="approved");settled=sum(x["amount_cents"] for x in live_claims if x["status"]=="settled")
    budget=sum(c["budget_cents"] for c in allcs) if z["focus"]["kind"]=="all" else None
    available=sum(c["budget"]["available"] for c in active) if budget is not None else None
    unspent=sum(c["budget"]["available"] for c in allcs if c["status"]=="closed") if budget is not None else None
    metrics={"stores":z["stores_count"],"confirmed_stores":len(audits),"pending_audits":count_pending,"confirmed_slots":total,"match_slots":match,"compliance_pct":rate(match,total),"open_tasks":len(open_tasks),"high_tasks":sum(t["priority"]=="高" for t in open_tasks),"visits":len(visits),"checked_in":sum(bool(v["checkin_at"]) for v in visits),"approved_visits":status("approved"),"overdue_visits":sum(v["overdue"] for v in visits),"submitted_visits":status("submitted"),"returned_visits":status("returned"),"open_orders":len(backlog),"order_amount_cents":sum(o["amount_cents"] for o in orders if o["status"]!="cancelled"),"delivered_amount_cents":sum(o["amount_cents"] for o in orders if o["status"]=="delivered"),"overdue_orders":len(late),"shortage_orders":len(short),"on_hand":sum(i["on_hand"] for i in inv) if z["focus"]["kind"]!="store" else None,"reserved":sum(i["reserved"] for i in inv) if z["focus"]["kind"]!="store" else None,"available_inventory":sum(i["available"] for i in inv) if z["focus"]["kind"]!="store" else None,"low_inventory_lines":low if z["focus"]["kind"]!="store" else None,"promotion_targets":len(targets),"accepted_targets":accepted,"promotion_coverage_pct":rate(accepted,len(targets)),"pending_executions":sum(t["execution_status"]=="pending" for c,t in targets),"rejected_executions":sum(t["execution_status"]=="rejected" for c,t in targets),"pending_claim_cents":pending_claim,"approved_claim_cents":approved_claim,"settled_claim_cents":settled,"campaign_budget_cents":budget,"active_available_budget_cents":available,"closed_unspent_budget_cents":unspent}
    # Source records are deliberately small snapshots with exact IDs, not raw private notes/photos.
    sections={
     "shelf_risk":("陈列与整改",f"每店最新确认巡检：{len(audits)}/{z['stores_count']} 家门店，合规率 {pct(metrics['compliance_pct'])}（{match}/{total} 格）；另 {count_pending} 次待复核未纳入。未完成整改 {len(open_tasks)} 条，其中高优先级 {metrics['high_tasks']} 条。",ar+tr),
     "visit_risk":("今日 SFA 执行",f"{s['date']} 非取消拜访 {len(visits)} 次，手工签到 {metrics['checked_in']} 次，验收 {metrics['approved_visits']} 次，逾期 {metrics['overdue_visits']}、待审核 {metrics['submitted_visits']}、退回 {metrics['returned_visits']} 次。",vr),
     "order_risk":("DMS 订货履约",f"当前未闭环 {len(backlog)} 单，其中逾期 {len(late)} 单、逐单账面可用不足 {len(short)} 单（可能重叠）；非取消申请金额 {amt(metrics['order_amount_cents'])}，已签收申请金额 {amt(metrics['delivered_amount_cents'])}。签收和订货金额不能视作实际销量或回款。",orecs),
     "inventory_risk":("DMS 经销商账面库存",f"在库 {metrics['on_hand']} / 预留 {metrics['reserved']} / 可用 {metrics['available_inventory']} 件；低可用（≤20件）{low} 行，仅账面数据。" if z["focus"]["kind"]!="store" else "单门店没有独立库存账本；不把经销商共享仓库的库存汇总为该门店库存。请切换经销商范围查看账面库存。",ir),
     "promotion_risk":("TPM 活动与费用",f"目标验收 {accepted}/{len(targets)}（{pct(metrics['promotion_coverage_pct'])}）；待审核 {metrics['pending_executions']}、未通过 {metrics['rejected_executions']} 项；待审费用 {amt(pending_claim)}，核准 {amt(approved_claim)}，登记核销 {amt(settled)}。"+(f"活动总预算 {amt(budget)}，发布活动可用 {amt(available)}，结案余款 {amt(unspent)}。" if budget is not None else "分范围仅统计关联目标及费用，不将跨门店活动总预算分摊为该范围预算。"),cr+er+xr)
    }
    risks=[]
    def risk(priority,type,title,detail,rec):risks.append({"priority":priority,"type":type,"title":title,"detail":detail,"record":rec})
    for o,r in zip(backlog,orecs):
        if o["overdue"] or o["shortages"]:risk(1 if o["overdue"] and o["shortages"] else 2,"订单",r["label"],r["detail"]+"；请人工核对库存与交付安排，不自动确认。",r)
    for v,r in zip(visits,vr):
        if v["overdue"]:risk(2,"拜访",r["label"],r["detail"]+"；请核对当日计划和现场状态。",r)
        elif v["status"] in ("returned","submitted"):risk(3 if v["status"]=="returned" else 4,"拜访",r["label"],r["detail"]+"；请主管跟踪验收或证据补充。",r)
    for a,r in zip(audits,ar):
        m=a["metrics"]
        if m["confirmed_gaps"] or m["misplaced"] or m["unknown"]:risk(3 if m["confirmed_gaps"] else 4,"陈列",r["label"],r["detail"]+"；人工复核整改，空位不是库存缺货。",r)
    for a in z["audits"]:
        if not a["confirmed"]:
            r=record("audit",a["id"],a["store_name"],"待逐格确认的巡检；未统计候选货位")
            risk(4,"巡检",r["label"],r["detail"]+"；请人工完成复核。",r)
    for t,r in zip(open_tasks,tr):
        if t["priority"]=="高":risk(3,"整改",r["label"],r["detail"]+"；请人工跟踪整改状态。",r)
    for i,r in zip(inv,ir):
        if i["available"]<=20:risk(4,"账面库存",r["label"],r["detail"]+"；请核对经销商账本及配送需求，不代表真实缺货。",r)
    for c,t in targets:
        if c["status"]!="active":continue
        e=next((e for e in z["executions"] if e["id"]==t["execution_id"]),None)
        if not t["assignment_current"] or t["execution_status"] in ("rejected","pending") or c["overdue"] and t["execution_status"]=="missing":
            label=c["name"]+" · "+t["store_name"];reason="政策归属已变更" if not t["assignment_current"] else "活动期结束仍缺证据" if c["overdue"] and t["execution_status"]=="missing" else "执行证据未通过" if t["execution_status"]=="rejected" else "执行证据待审核"
            r=record("execution" if e else "campaign",e["id"] if e else c["id"],label,reason+(f" · 确认可见 {e['evidence']['facings']}/{e['evidence']['minimum_facings']} 格 · 巡检 {e['evidence']['audit_id']}" if e else ""))
            risk(3 if not t["assignment_current"] or t["execution_status"]=="rejected" or c["overdue"] else 4,"促销",label,r["detail"]+"；请人工核对政策及证据。",r)
    for x,r in zip(live_claims,xr):
        if x["status"] in ("pending","approved"):risk(4,"费用",r["label"],r["detail"]+"；请财务人工处理，未执行付款。",r)
    risks.sort(key=lambda r:(r["priority"],r["type"],r["record"]["id"]))
    return metrics,sections,risks
def retrieve(calls,s,z):
    metrics,sections,risks=analyze(z,s);ev=[];trace=[]
    def add(tool,title,body,records,required=True):
        ev.append({"id":f"E{len(ev)+1:02d}","tool":tool,"title":title,"text":body,"required":required,"source":{"scope":s["scope"],"focus":z["focus"]["id"],"as_of":s["as_of"],"record_count":len(records),"records":records[:8],"truncated":len(records)>8}})
    for c in calls:
        tool=c["tool"];before=len(ev);lim=c["limit"]
        if tool=="business_digest":
            for k,(title,body,refs) in sections.items():add(tool,title,body,refs)
        elif tool in sections:
            title,body,refs=sections[tool];add(tool,title,body,refs)
            # Detail rows are host computed; top rows are explicit bounded samples.
            for r in refs[:lim]:add(tool,r["label"],r["detail"],[r],False)
        elif tool=="risk_queue":
            add(tool,"跨模块人工风险队列",f"共 {len(risks)} 条规则命中项；展示前 {min(lim,len(risks))} 条。P1=订单逾期且账面不足；P2=单项订单风险或拜访逾期；P3=陈列确认空位/高优先整改/退回/政策归属等；P4=待复核、低可用库存、待审及一般问题。相同门店可有多个风险，顺序不是实际销售损失或财务评分。",[r["record"] for r in risks])
            for r in risks[:lim]:add(tool,f"P{r['priority']} · {r['type']} · {r['title']}",r["detail"],[r["record"]],False)
        elif tool=="knowledge_search":
            found=knowledge.search_passages(s["passages"],c["query"],min(3,lim))
            if not found:add(tool,"未检索到制度依据","没有足够相关片段，请补充明确制度关键词或资料；不编造规则。",[])
            for k in found:add(tool,k["title"]+" · "+k["section"],k["text"],[record("knowledge",k["chunk_id"],k["title"],f"版本 {k['version']} · 文档 {k['doc_id']} · {k['kind']}")],True)
        trace.append({"tool":tool,"status":"ok" if len(ev)>before else "no_evidence","count":len(ev)-before,"note":"主机只读快照查询"})
    required=[e for e in ev if e["required"]];optional=[e for e in ev if not e["required"]]
    keep={e["id"] for e in required+optional[:max(0,MAX_EVIDENCE-len(required))]}
    ev=[e for e in ev if e["id"] in keep]
    for t in trace:t["count"]=sum(e["tool"]==t["tool"] for e in ev)
    return ev,trace,metrics
METRIC_FIELDS={
 "shelf_risk":"stores confirmed_stores pending_audits confirmed_slots match_slots compliance_pct open_tasks high_tasks",
 "visit_risk":"visits checked_in approved_visits overdue_visits submitted_visits returned_visits",
 "order_risk":"open_orders order_amount_cents delivered_amount_cents overdue_orders shortage_orders",
 "inventory_risk":"on_hand reserved available_inventory low_inventory_lines",
 "promotion_risk":"promotion_targets accepted_targets promotion_coverage_pct pending_executions rejected_executions pending_claim_cents approved_claim_cents settled_claim_cents campaign_budget_cents active_available_budget_cents closed_unspent_budget_cents"
}
def response_metrics(calls,metrics):
    tools={c["tool"] for c in calls}
    if tools.intersection({"business_digest","risk_queue"}):return metrics
    keys={k for t in tools for k in METRIC_FIELDS.get(t,"").split()}
    return {k:v for k,v in metrics.items() if k in keys} if keys else None
def packet_for(q,s,focus,phase,allowed=None,evidence=None):
    p={"phase":phase,"question":q,"scope":s["scope"],"focus":focus["label"],"as_of":s["as_of"]}
    if phase=="plan":p["tools"]={k:TOOLS[k] for k in allowed or TOOLS}
    else:
        # Only send bounded evidence summaries; never send the underlying snapshot, user document body, vouchers or IDs.
        p["evidence"]=[{"id":e["id"],"title":e["title"] if e["required"] and e["tool"]!="knowledge_search" else TOOLS[e["tool"]][:100],"text":("制度片段正文仅在本地" if e["tool"]=="knowledge_search" else e["text"][:350] if e["required"] else "明细证据 · "+str(e["source"]["records"][0]["kind"] if e["source"]["records"] else "无")+" · "+(e["title"].split(" · ")[0] if re.match(r"^P[1-4] ·",e["title"]) else "规则记录"))} for e in evidence or []]
    return p
def run(question,s,focus_id="all",mode="rule",decider=None):
    q=question.strip()
    if not q or len(q)>500 or mode not in ("rule","dify"):raise ValueError("问题或运行模式无效")
    focus=resolve_focus(q,focus_id,s);meta=[];trace=[];plan=None
    stop=guard(q)
    def finish(status,evidence=None,metrics=None,raw_plan=None):
        e=evidence or [];answer="\n".join(f"• {x['title']}：{x['text']} [{x['id']}]" for x in e) if status=="answer" else MESSAGES[status]
        return {"question":q,"scope":s["scope"],"focus":focus,"mode":mode,"as_of":s["as_of"],"status":status,"answer":answer,"evidence":e,"trace":trace,"plan":plan,"raw_model_plan":raw_plan,"model_meta":meta,"metrics":metrics,"warning":WARNING}
    if stop in ("refuse","unsupported"):
        trace.append({"tool":"host_guard","status":"blocked","count":0,"note":"权限或数据口径门，未调用模型"});return finish(stop)
    if not focus:return finish("clarify")
    host=rule_plan(q,focus);plan=host
    if mode=="dify":
        decider=decider or dify_decide
        # Recognized intents bound model planning. Scope and dates are never model arguments.
        allow=[c["tool"] for c in host["calls"]] or list(TOOLS)
        try:
            raw,pm=decider(packet_for(q,s,focus,"plan",allow));meta.append(pm);raw=validate_decision(raw,"plan")
            if raw["action"]!="call":
                if host["action"]=="call":
                    trace.append({"tool":"plan_guard","status":"corrected","count":len(host["calls"]),"note":"模型没有调用已识别的必需工具，保留主机规划"})
                else:return finish(raw["action"],raw_plan=raw)
            elif any(c["tool"] not in allow for c in raw["calls"]):
                trace.append({"tool":"plan_guard","status":"blocked","count":0,"note":"模型工具超出已识别意图范围"});return finish("model_rejected",raw_plan=raw)
            else:
                # Keep host query for retrieval and the recognized tool set, model may choose ordering.
                requested={c["tool"]:c for c in host["calls"]};ordered=[]
                for c in raw["calls"]:
                    original=requested.pop(c["tool"],None)
                    ordered.append({"tool":c["tool"],"query":q if c["tool"]=="knowledge_search" else "","limit":original["limit"] if original else min(c["limit"],DEFAULT_LIMIT)})
                if requested:trace.append({"tool":"plan_guard","status":"corrected","count":len(requested),"note":"补齐已识别的必需业务工具"})
                ordered+=list(requested.values());plan={"action":"call","calls":ordered,"selected_ids":[]}
        except ValueError:
            trace.append({"tool":"plan_guard","status":"blocked","count":0,"note":"模型调用或契约无效，未执行工具"});return finish("model_rejected")
    else:raw=None
    if plan["action"]!="call":return finish(plan["action"])
    z=scoped(s,focus);ev,tt,metrics=retrieve(plan["calls"],s,z);trace+=tt
    if mode=="dify" and ev:
        try:
            selection,sm=decider(packet_for(q,s,focus,"select",evidence=ev));meta.append(sm);selection=validate_decision(selection,"select")
            ids=list(dict.fromkeys(selection["selected_ids"]));by={e["id"]:e for e in ev};invalid=[i for i in ids if i not in by]
            if invalid:trace.append({"tool":"citation_guard","status":"blocked","count":len(invalid),"note":"不存在的证据 ID 已移除"})
            # Summary records and facts remain intact; model can only order existing detail evidence.
            required=[e for e in ev if e["required"]];ordered=[by[i] for i in ids if i in by and not by[i]["required"]]
            ev=required+ordered+[e for e in ev if not e["required"] and e["id"] not in ids]
        except ValueError:trace.append({"tool":"citation_guard","status":"corrected","count":0,"note":"证据排序无效，保留完整主机证据；未生成模型自由文本"})
    return finish("answer",ev,response_metrics(plan["calls"],metrics),raw)
