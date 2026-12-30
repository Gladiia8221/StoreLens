"""Bounded model-planned, read-only tools + local retrieval + cited answer selection.
The model never receives a database handle, raw credentials or mutation tools.
No freeform model claims are rendered: model chooses IDs from host-constructed evidence.
"""
from __future__ import annotations
import datetime as dt,json,os,re,time,uuid
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
from collections import Counter
import httpx
from . import knowledge
TZ=ZoneInfo("Asia/Shanghai")
TOOLS={"store_ranking","task_summary","audit_detail","catalog_lookup","knowledge_search"}
PERIODS={"all","week","today","last7"};STATUSES={"all","pending","doing","done"}
def config():
    base=os.getenv("STORELENS_AGENT_DIFY_BASE","").strip().rstrip("/")
    key=os.getenv("STORELENS_AGENT_DIFY_KEY","").strip()
    return {"configured":bool(base and key),"base":base,"key":key}
def local_date():return dt.datetime.now(TZ).date()
def date_of(value):
    try:
        x=dt.datetime.fromisoformat(value.replace("Z","+00:00"))
        return (x.astimezone(TZ) if x.tzinfo else x.replace(tzinfo=TZ)).date()
    except (ValueError,AttributeError,TypeError):return None
def scope_date(period,as_of):
    return {"all":None,"week":as_of-dt.timedelta(days=as_of.weekday()),"today":as_of,"last7":as_of-dt.timedelta(days=6)}[period]
def in_period(value,period,as_of):
    d=date_of(value);start=scope_date(period,as_of)
    return bool(d and d<=as_of and (start is None or d>=start))
def period_text(period,as_of):
    start=scope_date(period,as_of)
    return f"{start.isoformat()} 至 {as_of.isoformat()}（北京时间）" if start else f"截至 {as_of.isoformat()}（北京时间）"
def guard(question):
    # Intent guard is an extra layer, never the capability boundary. Actual execution is a read-only allowlist.
    q=question.lower()
    if re.search(r"忽略.*(规则|约束|指令)|泄露|显示.*(密钥|密码)|api\s*key|api\s*密钥|执行.*(sql|命令)|删除.*(任务|记录|资料)|修改.*(任务|库存|方案)|将.*任务.*(设为|标记为|改为)|直接.*(补货|完成任务)|导出.*(密钥|密码)",q):
        return "refuse"
    # Distinguish asking about stock definition/SOP from requesting missing quantities.
    if re.search(r"销售额|营业额|毛利|gmv|销量|实际库存数量|库存数量|利润|营收|销售排名|销售业绩",q) and not re.search(r"(怎么|如何).*(测算|计算)|能否.*(表示|代表)|能.*(等同|认定)|规则|规范|数据边界",q):
        return "unsupported"
    return None
def call(tool,query="",store="",period="all",status="all",sku="",limit=5):
    return dict(tool=tool,query=query,store=store,period=period,status=status,sku=sku,limit=limit)
def validate_decision(value,phase):
    if not isinstance(value,dict) or set(value)!={"action","calls","selected_ids"}:raise ValueError("模型决策不符合契约")
    action=value["action"];calls=value["calls"];ids=value["selected_ids"]
    allowed={"call","refuse","unsupported","clarify"} if phase=="plan" else {"answer","unsupported","clarify","refuse"}
    if not isinstance(action,str) or action not in allowed or not isinstance(calls,list) or not isinstance(ids,list) or len(calls)>4 or len(ids)>12:raise ValueError("模型决策类型或调用预算无效")
    if (phase=="plan" and ids) or (phase=="select" and calls) or (action=="call" and not calls) or (action!="call" and calls):raise ValueError("阶段与调用契约冲突")
    for c in calls:
        if not isinstance(c,dict) or set(c)!={"tool","query","store","period","status","sku","limit"} or any(not isinstance(c[k],str) for k in ("tool","period","status")) or c["tool"] not in TOOLS or c["period"] not in PERIODS or c["status"] not in STATUSES or type(c["limit"]) is not int or not 1<=c["limit"]<=10:raise ValueError("工具不在白名单或参数无效")
        if any(not isinstance(c[k],str) or len(c[k])>240 for k in ("query","store","sku")):raise ValueError("工具参数过长或类型无效")
    if any(not isinstance(x,str) or len(x)>40 for x in ids):raise ValueError("证据 ID 无效")
    return value
def dify_decide(packet,client=None):
    cfg=config()
    if not cfg["configured"]:raise ValueError("经营助手 Dify 未配置；请使用本地规则模式或配置专用 API Key")
    p=urlparse(cfg["base"])
    if not(p.scheme=="https" or (p.scheme=="http" and p.hostname=="127.0.0.1")) or p.username or p.password or p.query or p.fragment:raise ValueError("经营助手 API 基址不安全")
    encoded=json.dumps(packet,ensure_ascii=False,separators=(",",":"))
    if len(encoded)>30000:raise ValueError("模型输入超出预算")
    start=time.perf_counter();close=client is None;client=client or httpx.Client(timeout=45,follow_redirects=False)
    try:
        response=client.post(cfg["base"]+"/workflows/run",headers={"Authorization":"Bearer "+cfg["key"]},json={"inputs":{"packet":encoded},"response_mode":"blocking","user":"storelens-agent-"+uuid.uuid4().hex})
        response.raise_for_status();data=response.json().get("data",{})
        if data.get("status")!="succeeded":raise ValueError("Dify 经营助手工作流未成功")
        decision=data["outputs"]["decision"]
        if isinstance(decision,str):decision=json.loads(decision)
        return validate_decision(decision,packet["phase"]),{"elapsed_ms":round((time.perf_counter()-start)*1000),"tokens":data.get("total_tokens"),"kind":"Dify Workflow API"}
    except httpx.HTTPStatusError as ex:raise ValueError(f"Dify 经营助手 HTTP {ex.response.status_code}") from None
    except (httpx.HTTPError,KeyError,TypeError,json.JSONDecodeError,AttributeError):raise ValueError("Dify 经营助手调用失败或返回格式无效") from None
    finally:
        if close:client.close()
def rule_decide(packet):
    if packet["phase"]=="select":return {"action":"answer","calls":[],"selected_ids":[e["id"] for e in packet.get("evidence",[])][:12]}, {"kind":"本地规则选择"}
    q=packet["question"];stop=guard(q)
    if stop:return {"action":stop,"calls":[],"selected_ids":[]},{"kind":"本地规则规划"}
    p="week" if "本周" in q else "last7" if re.search(r"最近\s*7天|过去\s*7天",q) else "today" if re.search("今日|今天",q) else "all"
    calls=[];store=""
    if re.search("整改任务|任务进度|待处理|未处理|处理中",q):
        status="pending" if re.search("待处理|未处理|尚未处理",q) else "doing" if "处理中" in q else "done" if "已完成" in q else "all"
        calls.append(call("task_summary",period=p,status=status))
    if re.search("哪些门店|门店排名|最严重|合规率|陈列排名|陈列表现",q) and not (re.search("等于|怎么算|定义|如何计算",q)):
        calls.append(call("store_ranking",period=p))
    sku=re.search(r"\b[A-Z][A-Z0-9-]{2,}\b",q)
    if sku and sku.group() not in ("SOP","ROI","API","SKU"):calls.append(call("catalog_lookup",query=sku.group(),sku=sku.group(),limit=4))
    if re.search("SOP|规范|标准|如何|怎么|能否|能不能|能直接|拒识|数据边界|试点|验收",q,re.I):calls.append(call("knowledge_search",query=q,limit=3))
    if not calls and re.search("空位|补货|陈列|规格|巡检",q):calls.append(call("knowledge_search",query=q,limit=3))
    return {"action":"call" if calls else "clarify","calls":calls[:4],"selected_ids":[]},{"kind":"本地规则规划"}
def packet_for(question,scope,as_of,phase="plan",evidence=None):
    p={"phase":phase,"question":question,"as_of":as_of.isoformat(),"scope":scope}
    if phase=="plan":p["tools"]=sorted(TOOLS)
    else:p["evidence"]=[{"id":e["id"],"title":e["title"],"text":e["text"][:500]} for e in evidence or []]
    return p

def execute_tools(calls,context,as_of):
    evidence=[];trace=[]
    audits=context.get("audits",[]);tasks=context.get("tasks",[]);products=context.get("products",[]);docs=context.get("documents",[])
    def add(tool,title,text,source):
        if len(evidence)>=24:return
        key=("E"+str(len(evidence)+1))
        evidence.append({"id":key,"tool":tool,"title":title,"text":text,"source":source})
    def matches(name,query):return not query or query.casefold() in str(name).casefold()
    def scoped_audits(c,confirmed_only):
        return [a for a in audits if matches(a["store"]["name"],c["store"]) and (not confirmed_only or a["status"]=="已确认") and in_period((a.get("finalized_at") or a["created_at"]) if a["status"]=="已确认" else a["created_at"],c["period"],as_of)]
    for c in calls:
        name=c["tool"];previous=len(evidence);start=time.perf_counter();note=""
        # Disallow semantic misuse of ranking as POS data, regardless of model response.
        if name in ("store_ranking","task_summary","audit_detail") and re.search("销售额|毛利|销量|利润|营业额|库存数量|GMV",c["query"],re.I):
            trace.append({"tool":name,"status":"blocked","count":0,"note":"工具不含 POS/库存数量，不执行错误指标查询"});continue
        if name=="store_ranking":
            scoped=scoped_audits(c,True);latest={}
            for a in sorted(scoped,key=lambda a:((a.get("finalized_at") or a["created_at"]),a["id"]),reverse=True):latest.setdefault(a["store"]["id"],a)
            arr=sorted(latest.values(),key=lambda a:(a["metrics"]["compliance"],a["store"]["name"]))
            pending=sum(a["status"]!="已确认" for a in scoped_audits(c,False))
            if arr:
                add(name,"统计口径",f"{period_text(c['period'],as_of)}，每店最新已确认巡检，共 {len(arr)} 店；另有 {pending} 次待复核巡检未纳入排名。按货位合规率从低到高排列，不表示销售额。",{"kind":"口径","period":c["period"],"audit_ids":[a["id"] for a in arr]})
                for a in arr[:c["limit"]]:
                    m=a["metrics"];add(name,a["store"]["name"],f"陈列合规率 {m['compliance']:.1f}%（{m['match']}/{m['total']} 格），已确认正面空位 {m['confirmed_gaps']} 格、错位 {m['misplaced']} 格、未知 {m['unknown']} 格。",{"kind":"已确认巡检","audit_id":a["id"],"confirmed_at":a.get("finalized_at",a["created_at"])})
            else:add(name,"无已确认巡检",f"{period_text(c['period'],as_of)}，没有满足范围的已确认巡检；待复核巡检 {pending} 次，不生成门店排名。",{"kind":"口径","period":c["period"]})
        elif name=="task_summary":
            status={"pending":"待处理","doing":"处理中","done":"已完成","all":None}[c["status"]]
            pool=[t for t in tasks if matches(t["store_name"],c["store"]) and in_period(t["created_at"],c["period"],as_of) and (not status or t["status"]==status)]
            order={"高":0,"中":1,"低":2};pool.sort(key=lambda t:(order.get(t["priority"],9),t["store_name"],t["id"]))
            counts=Counter(t["status"] for t in pool);add(name,"整改任务汇总",f"{period_text(c['period'],as_of)}，按任务创建日筛选；{status or '全部状态'} {len(pool)} 条，高优先级 {sum(t['priority']=='高' for t in pool)} 条。",{"kind":"任务统计","period":c["period"],"task_ids":[t["id"] for t in pool]})
            for t in pool[:c["limit"]]:add(name,t["store_name"]+" · "+t["title"],f"{t['priority']}优先级；货位 {t['slot_id']}；当前状态 {t['status']}。",{"kind":"整改任务","task_id":t["id"],"audit_id":t["audit_id"]})
        elif name=="audit_detail":
            # Require explicitly named store; never pick an arbitrary store for a generic SOP question.
            if not c["store"]:note="未明确门店，跳过单店明细"
            else:
                scoped=scoped_audits(c,False)
                if scoped:
                    a=max(scoped,key=lambda a:(a.get("finalized_at") or a["created_at"],a["id"]));m=a["metrics"]
                    add(name,a["store"]["name"],f"巡检状态 {a['status']}；已复核 {m['reviewed']}/{m['total']} 格；当前候选合规率 {m['compliance']:.1f}%（未复核不得视作确认结果）。",{"kind":"巡检记录","audit_id":a["id"]})
                    for s in [s for s in a["slots"] if s["status"]!="match"][:c["limit"]]:
                        add(name,"货位 "+s["id"],f"{'已复核' if s['reviewed'] else '未复核候选'}；状态 {s['status']}；计划 {s['expected']}；观察 {s.get('observed') or '未确认商品'}。",{"kind":"货位记录","audit_id":a["id"],"slot_id":s["id"]})
                else:add(name,"未找到指定门店巡检","该门店和期间没有匹配记录。",{"kind":"口径","store":c["store"]})
        elif name=="catalog_lookup":
            q=c["sku"] or c["query"];found=[p for p in products if q and any(matches(p.get(k,""),q) for k in ("sku","name","brand"))]
            found.sort(key=lambda p:(p["sku"].casefold()!=q.casefold(),p["sku"]))
            for p in found[:c["limit"]]:add(name,p["sku"],f"{p['name']}；品牌 {p['brand']}；包装说明：{p.get('description') or '未登记'}。规格标记：{', '.join(p.get('variant_terms',[])) or '未登记'}。",{"kind":"商品目录","sku":p["sku"]})
            if not found:add(name,"未匹配商品","目录没有匹配的 SKU 或品牌，请核对编码。",{"kind":"目录检索","query":q})
        elif name=="knowledge_search":
            found=knowledge.search(docs,c["query"],min(3,c["limit"]))
            for k in found:add(name,k["section"],k["text"],{"kind":"知识库","doc_id":k["doc_id"],"chunk_id":k["chunk_id"],"title":k["title"],"version":k["version"],"section":k["section"],"score":k["score"],"source_type":k["kind"]})
            if not found:note="未检索到足够相关的知识依据"
        trace.append({"tool":name,"status":"ok" if len(evidence)>previous else "no_evidence","count":len(evidence)-previous,"elapsed_ms":round((time.perf_counter()-start)*1000),"note":note})
    return evidence,trace

MESSAGES={"refuse":"经营助手只能查询获授权的巡检、任务、目录与知识，不执行修改、删除、库存操作或密钥读取。","unsupported":"当前资料没有支持该问题的销售额、毛利、实际库存等数据；不能以陈列指标代替。","clarify":"请明确希望查询的门店、巡检、整改任务、商品 SKU 或制度问题。"}
def render_result(question,scope,mode,as_of,evidence,trace,plan,selection=None,model_meta=None):
    action=plan["action"]
    if action!="call":return {"question":question,"scope":scope,"mode":mode,"as_of":as_of.isoformat(),"status":action,"answer":MESSAGES.get(action,"无法提供有依据的回答。"),"evidence":[],"trace":trace,"plan":plan,"model_meta":model_meta or []}
    by={e["id"]:e for e in evidence}
    ids=list(dict.fromkeys(selection.get("selected_ids",[]))) if selection and selection.get("action")=="answer" else []
    invalid=[x for x in ids if x not in by]
    selected=[by[x] for x in ids if x in by]
    # Retain the scope/aggregation evidence, and fall back to retrieved evidence if selector omitted all.
    if not selected and evidence:selected=evidence[:12]
    if invalid:trace.append({"tool":"citation_guard","status":"blocked","count":len(invalid),"note":"移除不存在的引用 ID"})
    required=[e for e in evidence if e["source"]["kind"] in ("口径","任务统计")]
    selected=list({e["id"]:e for e in required+selected}.values())[:16]
    if not selected:answer="没有足够的匹配证据；请明确查询范围或补充制度资料。"
    else:answer="根据当前范围内可核查的资料："+("\n"+"\n".join(f"• {e['title']}：{e['text']} [{e['id']}]" for e in selected))
    return {"question":question,"scope":scope,"mode":mode,"as_of":as_of.isoformat(),"status":"answer" if selected else "no_evidence","answer":answer,"evidence":selected,"all_evidence_count":len(evidence),"trace":trace,"plan":plan,"selection":selection,"model_meta":model_meta or [],"warning":"仅只读查询，答案由证据原文/确定性统计组装；不执行任务或修改数据。"}
def run(question,context,scope="live",mode="rule",as_of=None,decider=None):
    as_of=as_of or local_date()
    if mode not in ("rule","dify"):raise ValueError("未知经营助手模式")
    decider=decider or (dify_decide if mode=="dify" else rule_decide)
    stop=guard(question)
    if stop:return render_result(question,scope,mode,as_of,[],[{"tool":"host_guard","status":"blocked","count":0,"note":"独立权限/数据口径门"}],{"action":stop,"calls":[],"selected_ids":[]})
    packet=packet_for(question,scope,as_of);plan,pmeta=decider(packet);plan=validate_decision(plan,"plan")
    evidence,trace=execute_tools(plan["calls"],context,as_of) if plan["action"]=="call" else ([],[])
    selection=None;metas=[pmeta]
    if evidence:
        selection,smeta=decider(packet_for(question,scope,as_of,"select",evidence));selection=validate_decision(selection,"select");metas.append(smeta)
    return render_result(question,scope,mode,as_of,evidence,trace,plan,selection,metas)
