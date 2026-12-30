"""Deterministic, clearly fictional DMS sample. All orders and movements use the same command engine."""
import datetime as dt
from . import dms,sfa,sfa_demo,agent_demo
AS_OF=sfa.parse("2026-12-30T13:00:00+08:00")
def context():
    visits,audits,tasks,stores=sfa_demo.context();products=agent_demo.context()["products"]
    s=dms.empty();counter=0
    def ids(prefix):
        nonlocal counter
        counter+=1;return f"dms-demo-{prefix}-{counter:03d}"
    def execute(op,p,t):
        nonlocal s
        s,r=dms.command(s,op,p,stores,products,sfa.parse(t),ids);return r
    a=execute("distributor",{"actor_id":dms.OPS,"code":"HQ-W","name":"华青商贸（模拟）","region":"示范西区","note":"饮料渠道配送"},"2026-12-29T07:00:00+08:00")
    b=execute("distributor",{"actor_id":dms.OPS,"code":"YF-E","name":"云帆配送（模拟）","region":"示范东区","note":"便利店渠道配送"},"2026-12-29T07:01:00+08:00")
    for i in [0,1,2,7,3,4,5]:
        did=a["id"] if i in [0,1,2,7] else b["id"]
        execute("assignment",{"actor_id":dms.OPS,"store_id":stores[i]["id"],"distributor_id":did,"reason":"原创模拟渠道门店归属"},"2026-12-29T07:05:00+08:00")
    for j,(dist,sku,qty) in enumerate([(a,"NOVA-330",120),(a,"MINTA-330",80),(a,"NOVA-ENERGY-330",30),(b,"NOVA-330",90),(b,"SUNVA-330",65)],1):
        execute("stock",{"actor_id":dms.warehouse(dist["id"]),"distributor_id":dist["id"],"sku":sku,"kind":"receipt","quantity":qty,"reference":f"IN-1229-{j}","note":"原创模拟经销商入库记录"},"2026-12-29T08:00:00+08:00")
    specs=[(0,[("NOVA-330",30,450),("MINTA-330",12,550)],"delivered","2026-12-30"),
           (1,[("NOVA-330",25,450),("NOVA-ENERGY-330",12,650)],"confirmed","2026-12-30"),
           (7,[("NOVA-ENERGY-330",40,650)],"pending","2026-12-30"),
           (2,[("MINTA-330",10,550)],"cancelled","2026-12-30"),
           (3,[("NOVA-330",40,450)],"shipped","2026-12-30"),
           (4,[("SUNVA-330",30,500)],"confirmed","2026-12-30"),
           (5,[("SUNVA-330",80,500)],"pending","2026-12-29")]
    for j,(i,lines,status,due) in enumerate(specs,1):
        # The overdue application is truly created the prior day.
        t="2026-12-29T09:00:00+08:00" if j==7 else f"2026-12-30T{7+j//2:02d}:{10+j*4%50:02d}:00+08:00"
        o=execute("order",{"actor_id":dms.receiver(stores[i]["id"]),"store_id":stores[i]["id"],"reference":f"SO-1230-{j:02d}","due_date":due,"note":"原创模拟订货申请","lines":[{"sku":sku,"quantity":qty,"unit_price_cents":price} for sku,qty,price in lines]},t)
        def act(action,num,actor,ref=""):
            nonlocal o
            o=execute("action",{"actor_id":actor,"order_id":o["id"],"revision":o["revision"],"action":action,"reference":ref,"note":"原创模拟订单操作凭证"},sfa.stamp(sfa.parse(t)+dt.timedelta(minutes=num)))
        if status!="pending":
            act("confirm",1,dms.warehouse(o["distributor_id"]))
        if status in ("shipped","delivered"):
            act("ship",2,dms.warehouse(o["distributor_id"]),f"SHIP-{j:02d}")
        if status=="delivered":act("deliver",3,dms.receiver(o["store_id"]),f"REC-{j:02d}")
        if status=="cancelled":act("cancel",2,dms.receiver(o["store_id"]))
    for d in s["distributors"]:d["origin"]="synthetic"
    for o in s["orders"]:o["origin"]="synthetic"
    return s,stores,products,audits,tasks,visits
def dataset():
    s,stores,p,a,t,v=context()
    return dms.projection(s,stores,p,a,t,v,AS_OF,"demo")
