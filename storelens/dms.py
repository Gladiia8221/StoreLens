"""DMS local prototype. Only explicit, transactional commands can change the ledger.
Order demand, dealer inventory, delivery acknowledgement and shelf observations remain separate.
"""
from __future__ import annotations
import copy,re,uuid,datetime as dt
from collections import Counter
from . import sfa

STATE_KEYS=("distributors","assignments","orders","ledger")
STATUS={"pending":"待确认","confirmed":"已预留","shipped":"已出库","delivered":"已签收","cancelled":"已取消"}
MOVES={"receipt":"收货入库","adjust":"盘点调整","reserve":"订单预留","release":"取消释放","ship":"订单出库"}
OPEN={"pending","confirmed","shipped"}
OPS="dms-ops"
class Conflict(ValueError):pass
def empty():return {k:[] for k in STATE_KEYS}
def new_id(prefix):return prefix+"-"+uuid.uuid4().hex[:12]
def warehouse(id):return "warehouse:"+id
def receiver(id):return "store:"+id
def find(rows,id,label):
    x=next((x for x in rows if x["id"]==id),None)
    if x is None:raise ValueError(label+"不存在")
    return x
def text(v,minlen=1,maxlen=200):return sfa.clean(v,maxlen,minlen)
def number(v,lo,hi):
    if type(v) is not int or not lo<=v<=hi:raise ValueError(f"数量/金额必须为 {lo}–{hi} 的整数")
    return v
def ref(v):return text(v,2,80)
def current_assignments(s):
    result={}
    for a in sorted(s["assignments"],key=lambda x:x["seq"]):result[a["store_id"]]=a
    return result
def seq(rows):return max([x["seq"] for x in rows],default=0)+1
def balance_map(s):
    result={}
    for l in sorted(s["ledger"],key=lambda a:a["seq"]):
        k=(l["distributor_id"],l["sku"]);b=result.setdefault(k,{"on_hand":0,"reserved":0})
        b["on_hand"]+=l["delta_on_hand"];b["reserved"]+=l["delta_reserved"]
        if not 0<=b["reserved"]<=b["on_hand"]<=10**9:raise ValueError("库存流水不满足约束")
    return result
def get_balance(s,id,sku):
    b=balance_map(s).get((id,sku),{"on_hand":0,"reserved":0})
    return {**b,"available":b["on_hand"]-b["reserved"]}
def movement(s,id,sku,kind,physical,reserved,actor,reference,note,at,idgen,order_id=None):
    b=get_balance(s,id,sku);after={"on_hand":b["on_hand"]+physical,"reserved":b["reserved"]+reserved}
    if not 0<=after["reserved"]<=after["on_hand"]<=10**9:raise Conflict("可用库存不足或调整会侵占已预留库存")
    after["available"]=after["on_hand"]-after["reserved"]
    l={"id":idgen("move"),"seq":seq(s["ledger"]),"distributor_id":id,"sku":sku,"kind":kind,"delta_on_hand":physical,"delta_reserved":reserved,"before":b,"after":after,"actor_id":actor,"reference":reference,"note":note,"order_id":order_id,"at":sfa.stamp(at)}
    s["ledger"].append(l);return l
def history(o,action,actor,at,note,reference=None):
    o["revision"]+=1;o["history"].append({"action":action,"actor_id":actor,"at":sfa.stamp(at),"note":note,"reference":reference})
def command(previous,op,p,stores,products,at=None,idgen=new_id):
    """Pure command: either return a fully valid new snapshot or raise without modifying caller."""
    at=at or sfa.now();s=copy.deepcopy(previous);actor=p.get("actor_id")
    product_map={x["sku"]:x for x in products}
    if op=="distributor":
        if actor!=OPS:raise ValueError("仅渠道运营模拟身份可建档")
        code=text(p.get("code"),2,24).upper()
        if not re.fullmatch(r"[A-Z0-9_-]+",code):raise ValueError("经销商编码仅允许字母数字及 -_")
        name=text(p.get("name"),2,100);region=text(p.get("region"),2,100)
        if any(x["code"]==code for x in s["distributors"]):raise Conflict("经销商编码已存在")
        result={"id":idgen("dist"),"code":code,"name":name,"region":region,"note":text(p.get("note",""),0,500),"created_at":sfa.stamp(at),"actor_id":actor,"origin":"local"}
        s["distributors"].append(result)
    elif op=="assignment":
        if actor!=OPS:raise ValueError("仅渠道运营模拟身份可维护门店归属")
        d=find(s["distributors"],p.get("distributor_id"),"经销商");store=find(stores,p.get("store_id"),"门店")
        old=current_assignments(s).get(store["id"])
        if old and sfa.parse(old["assigned_at"])>at:raise ValueError("归属生效时间不能倒退")
        if old and old["distributor_id"]==d["id"]:raise Conflict("门店已经属于该经销商")
        if any(o["store_id"]==store["id"] and o["status"] in OPEN for o in s["orders"]):raise Conflict("门店仍有未结束订单，先完成或取消后再变更归属")
        result={"id":idgen("assign"),"seq":seq(s["assignments"]),"store_id":store["id"],"store_name":store["name"],"distributor_id":d["id"],"previous_distributor_id":old["distributor_id"] if old else None,"reason":text(p.get("reason"),5,500),"assigned_at":sfa.stamp(at),"actor_id":actor}
        s["assignments"].append(result)
    elif op=="stock":
        d=find(s["distributors"],p.get("distributor_id"),"经销商")
        if actor!=warehouse(d["id"]):raise ValueError("仅对应经销商仓管模拟身份可登记库存")
        sku=p.get("sku")
        if not isinstance(sku,str) or sku not in product_map:raise ValueError("SKU 不在目录")
        kind=p.get("kind")
        if kind not in ("receipt","adjust"):raise ValueError("未知库存流水类型")
        qty=number(p.get("quantity"),1 if kind=="receipt" else -1000000,1000000)
        if qty==0:raise ValueError("调整数量不能为零")
        reference=ref(p.get("reference"));note=text(p.get("note"),5,500)
        if any(l["distributor_id"]==d["id"] and l["kind"] in ("receipt","adjust") and l["reference"].casefold()==reference.casefold() for l in s["ledger"]):raise Conflict("库存业务单号已登记")
        result=movement(s,d["id"],sku,kind,qty,0,actor,reference,note,at,idgen)
    elif op=="order":
        store=find(stores,p.get("store_id"),"门店")
        if actor!=receiver(store["id"]):raise ValueError("仅对应门店收货模拟身份可提出订货申请")
        a=current_assignments(s).get(store["id"])
        if not a:raise ValueError("门店需先绑定经销商")
        d=find(s["distributors"],a["distributor_id"],"经销商")
        reference=ref(p.get("reference"))
        if any(o["distributor_id"]==d["id"] and o["reference"].casefold()==reference.casefold() for o in s["orders"]):raise Conflict("订货申请单号已存在")
        due=sfa.day(p.get("due_date"))
        if due<at.date() or due>at.date()+dt.timedelta(days=90):raise ValueError("期望送达日须在今天至未来 90 天")
        lines=p.get("lines")
        if not isinstance(lines,list) or not 1<=len(lines)<=20:raise ValueError("订单须包含 1–20 行商品")
        seen=set();out=[]
        for line in lines:
            if not isinstance(line,dict):raise ValueError("商品行无效")
            sku=line.get("sku")
            if not isinstance(sku,str) or sku not in product_map or sku in seen:raise ValueError("SKU 不存在或重复")
            seen.add(sku);qty=number(line.get("quantity"),1,1000000);price=number(line.get("unit_price_cents"),0,10000000)
            out.append({"sku":sku,"name":product_map[sku]["name"],"quantity":qty,"unit_price_cents":price,"amount_cents":qty*price})
        amount=sum(x["amount_cents"] for x in out)
        if amount>10**12 or sum(o["amount_cents"] for o in s["orders"])+amount>9*10**15:raise ValueError("超过本地产品金额安全计算上限")
        result={"id":idgen("order"),"reference":reference,"distributor_id":d["id"],"distributor_name":d["name"],"store_id":store["id"],"store_name":store["name"],"assignment_id":a["id"],"due_date":due.isoformat(),"lines":out,"quantity":sum(x["quantity"] for x in out),"amount_cents":sum(x["amount_cents"] for x in out),"status":"pending","revision":0,"created_at":sfa.stamp(at),"confirmed_at":None,"shipped_at":None,"delivered_at":None,"history":[],"origin":"local"}
        history(result,"create",actor,at,text(p.get("note",""),0,500),reference);s["orders"].append(result)
    elif op=="action":
        result=find(s["orders"],p.get("order_id"),"订单")
        if type(p.get("revision")) is not int or p["revision"]!=result["revision"]:raise Conflict("订单已变化，请刷新")
        action=p.get("action")
        if action not in ("confirm","ship","deliver","cancel"):raise ValueError("未知订单操作")
        if sfa.parse(result["history"][-1]["at"])>at:raise ValueError("操作时间早于上次事件")
        did=result["distributor_id"];sid=result["store_id"];status=result["status"]
        if action in ("confirm","ship") and actor!=warehouse(did):raise ValueError("仅本订单经销商仓管可确认或出库")
        if action=="deliver" and actor!=receiver(sid):raise ValueError("仅本订单门店收货身份可签收")
        if action=="cancel" and actor not in (warehouse(did),receiver(sid),OPS):raise ValueError("身份不匹配")
        note=text(p.get("note",""),5 if action in ("ship","deliver","cancel") else 0,500)
        reference=ref(p.get("reference")) if action in ("ship","deliver") else result["reference"]
        if action=="confirm":
            if status!="pending":raise Conflict("仅待确认订单可预留")
            # Check all lines before posting any reservation.
            if any(get_balance(s,did,l["sku"])["available"]<l["quantity"] for l in result["lines"]):raise Conflict("经销商账面可用库存不足，未预留任何商品")
            for l in result["lines"]:movement(s,did,l["sku"],"reserve",0,l["quantity"],actor,reference,note,at,idgen,result["id"])
            result.update(status="confirmed",confirmed_at=sfa.stamp(at))
        elif action=="ship":
            if status!="confirmed":raise Conflict("仅已预留订单可出库")
            if any(o["distributor_id"]==did and o["id"]!=result["id"] and any(h["action"]=="ship" and h["reference"].casefold()==reference.casefold() for h in o["history"]) for o in s["orders"]):raise Conflict("出库凭证号已使用")
            for l in result["lines"]:movement(s,did,l["sku"],"ship",-l["quantity"],-l["quantity"],actor,reference,note,at,idgen,result["id"])
            result.update(status="shipped",shipped_at=sfa.stamp(at))
        elif action=="deliver":
            if status!="shipped":raise Conflict("仅已出库订单可签收")
            if any(o["store_id"]==sid and o["id"]!=result["id"] and any(h["action"]=="deliver" and h["reference"].casefold()==reference.casefold() for h in o["history"]) for o in s["orders"]):raise Conflict("签收凭证号已使用")
            result.update(status="delivered",delivered_at=sfa.stamp(at))
        else:
            if status not in ("pending","confirmed"):raise Conflict("出库后不能直接取消，退货流程不在本版范围")
            if status=="confirmed":
                for l in result["lines"]:movement(s,did,l["sku"],"release",0,-l["quantity"],actor,reference,note,at,idgen,result["id"])
            result["status"]="cancelled"
        history(result,action,actor,at,note,reference)
    else:raise ValueError("未知 DMS 操作")
    return s,copy.deepcopy(result)
def reconcile(s):
    """Independent ledger replay and live reservation reconciliation; no data edits."""
    bm={};issues=[];seen=set();expected={}
    for l in sorted(s["ledger"],key=lambda a:a["seq"]):
        k=(l["distributor_id"],l["sku"]);b=bm.setdefault(k,{"on_hand":0,"reserved":0,"available":0})
        if l["seq"] in seen or l["before"]!=b:issues.append(l["id"]+":流水前值或序号不一致")
        seen.add(l["seq"])
        b["on_hand"]+=l["delta_on_hand"];b["reserved"]+=l["delta_reserved"];b["available"]=b["on_hand"]-b["reserved"]
        if l["after"]!=b or not 0<=b["reserved"]<=b["on_hand"]<=10**9:issues.append(l["id"]+":流水后值不一致")
    for o in s["orders"]:
        if o["status"]=="confirmed":
            for l in o["lines"]:
                k=(o["distributor_id"],l["sku"]);expected[k]=expected.get(k,0)+l["quantity"]
    for k in set(bm)|set(expected):
        if bm.get(k,{}).get("reserved",0)!=expected.get(k,0):issues.append(":".join(k)+":预留与待出库订单不一致")
    return {"ok":not issues,"movements_checked":len(s["ledger"]),"balance_lines":len(bm),"issues":issues}
def as_of_record(a,at):
    try:return sfa.parse(a["created_at"])<=at
    except (KeyError,ValueError):return False
def projection(s,stores,products,audits,tasks,visits,at=None,scope="local"):
    at=at or sfa.now();assign=current_assignments(s);bm=balance_map(s);pm={p["sku"]:p for p in products};dm={d["id"]:d for d in s["distributors"]}
    rows=[]
    for key,store in sorted(((x["id"],x) for x in stores),key=lambda x:x[1]["name"]):
        a=assign.get(key);dealer=dm.get(a["distributor_id"]) if a else None;eligible=[];av=[];open_tasks=[]
        if a:
            start=sfa.parse(a["assigned_at"])
            eligible=[x for x in audits if x["store"]["id"]==key and x["status"]=="已确认" and x.get("finalized_at") and as_of_record(x,at) and start<=sfa.parse(x["created_at"]) and sfa.parse(x["finalized_at"])<=at]
            ids={x["id"] for x in eligible};open_tasks=[t for t in tasks if t["audit_id"] in ids and t["status"]!="已完成"]
            av=[v for v in visits if v["store_id"]==key and v["status"]!="cancelled" and start<=sfa.parse(v["created_at"])<=at]
        latest=max(eligible,key=lambda x:sfa.parse(x["finalized_at"]),default=None)
        rows.append({"store_id":key,"store_name":store["name"],"assignment":a,"distributor_name":dealer["name"] if dealer else None,"confirmed_audit":None if not latest else {"id":latest["id"],"source":latest["source"],"metrics":latest["metrics"],"at":latest["finalized_at"]},"open_tasks":[{"id":t["id"],"audit_id":t["audit_id"],"priority":t["priority"],"title":t["title"],"status":t["status"]} for t in open_tasks],"visits":len(av),"approved_visits":sum(v["status"]=="approved" for v in av),"visit_ids":[v["id"] for v in av]})
    inventory=[]
    for (did,sku),b in sorted(bm.items()):
        inventory.append({"distributor_id":did,"distributor_name":dm[did]["name"],"sku":sku,"name":pm.get(sku,{}).get("name",sku),**b,"available":b["on_hand"]-b["reserved"]})
    orders=[]
    for o in sorted(s["orders"],key=lambda x:sfa.parse(x["created_at"]),reverse=True):
        o=copy.deepcopy(o);short=[]
        if o["status"]=="pending":
            for l in o["lines"]:
                k=(o["distributor_id"],l["sku"]);b=bm.get(k,{"on_hand":0,"reserved":0});available=b["on_hand"]-b["reserved"]
                if available<l["quantity"]:short.append({"sku":l["sku"],"requested":l["quantity"],"available":available,"missing":l["quantity"]-available,"ledger_exists":k in bm})
        o["shortages"]=short;o["overdue"]=o["status"] in OPEN and sfa.day(o["due_date"])<at.date();orders.append(o)
    def metrics(oo,ii,ss):
        live=[o for o in oo if o["status"]!="cancelled"];counts=Counter(o["status"] for o in oo);backlog=[o for o in live if o["status"] in OPEN]
        return {"assigned_stores":len(ss),"orders":len(oo),"non_cancelled_orders":len(live),"pending":counts["pending"],"confirmed":counts["confirmed"],"shipped":counts["shipped"],"delivered":counts["delivered"],"cancelled":counts["cancelled"],"open_orders":len(backlog),"overdue_orders":sum(o["overdue"] for o in backlog),"shortage_orders":sum(bool(o["shortages"]) for o in backlog),"order_amount_cents":sum(o["amount_cents"] for o in live),"delivered_amount_cents":sum(o["amount_cents"] for o in live if o["status"]=="delivered"),"delivery_rate":round(counts["delivered"]/len(live)*100,1) if live else None,"on_hand":sum(i["on_hand"] for i in ii),"reserved":sum(i["reserved"] for i in ii),"available":sum(i["available"] for i in ii),"low_inventory_lines":sum(i["available"]<=20 for i in ii),"confirmed_stores":sum(bool(x["confirmed_audit"]) for x in ss),"open_shelf_tasks":sum(len(x["open_tasks"]) for x in ss),"visits":sum(x["visits"] for x in ss),"approved_visits":sum(x["approved_visits"] for x in ss)}
    assigned=[x for x in rows if x["assignment"]]
    dealers=[{**d,"metrics":metrics([o for o in orders if o["distributor_id"]==d["id"]],[i for i in inventory if i["distributor_id"]==d["id"]],[x for x in assigned if x["assignment"]["distributor_id"]==d["id"]])} for d in s["distributors"]]
    summary={"distributors":len(dealers),"unassigned_stores":len(rows)-len(assigned),**metrics(orders,inventory,assigned)}
    return {"scope":scope,"as_of":sfa.stamp(at),"distributors":dealers,"stores":rows,"assignments":sorted(s["assignments"],key=lambda x:x["seq"],reverse=True),"inventory":inventory,"orders":orders,"ledger":sorted(s["ledger"],key=lambda x:x["seq"],reverse=True),"products":[{"sku":p["sku"],"name":p["name"]} for p in products],"summary":summary,"reconciliation":reconcile(s),"warning":"经销商库存由手工业务流水计算，不代表实际物理库存或门店库存；订单金额是申请价×件数，不是收入、GMV或回款。订单签收为人员自报。门店证据仅按当前归属生效后确认的巡检与拜访汇总，订单按历史归属保留。"}
