"""Fixed fictional TPM scenario generated via the same transactional command engine."""
from . import tpm,dms,dms_demo,sfa
AS_OF=dms_demo.AS_OF
def context():
    channel,stores,products,audits,tasks,visits=dms_demo.context()
    s=tpm.empty();counter=0
    def ids(prefix):
        nonlocal counter
        counter+=1;return f"tpm-demo-{prefix}-{counter:03d}"
    def run(op,p,t):
        nonlocal s
        s,r=tpm.command(s,op,p,channel,stores,products,audits,visits,sfa.parse(t),ids);return r
    def stamp(date,time):return f"{date}T{time}:00+08:00"
    def campaign(code,name,sku,targets,budget,cap,facings,start,end,at,publish=True):
        c=run("campaign",{"actor_id":tpm.OPS,"code":code,"name":name,"sku":sku,"store_ids":[stores[i-1]["id"] for i in targets],"budget_cents":budget,"store_cap_cents":cap,"min_facings":facings,"start_date":start,"end_date":end,"policy":"每店按已确认照片中目标SKU可见货位验收，费用须审核。"},at)
        if publish:c=run("campaign_action",{"actor_id":tpm.OPS,"campaign_id":c["id"],"revision":c["revision"],"action":"activate","note":"模拟活动政策审批发布"},at)
        return c
    def execute(c,i,aid,actor,at,review=None,vid=None):
        e=run("execution",{"actor_id":actor,"campaign_id":c["id"],"store_id":stores[i-1]["id"],"audit_id":aid,"visit_id":vid,"note":"原创模拟门店陈列执行记录"},at)
        if review:e=run("execution_action",{"actor_id":tpm.REVIEW,"execution_id":e["id"],"revision":e["revision"],"action":review,"note":"模拟主管确认货位证据" if review=="accept" else "实际可见货位不足政策要求"},at)
        return e
    def claim(c,e,amount,ref,at,status):
        x=run("claim",{"actor_id":dms.warehouse(e["distributor_id"]),"campaign_id":c["id"],"execution_id":e["id"],"amount_cents":amount,"reference":ref,"note":"原创模拟陈列费用凭证"},at)
        if status in ("approved","settled"):x=run("claim_action",{"actor_id":tpm.FINANCE,"claim_id":x["id"],"revision":x["revision"],"action":"approve","note":"模拟财务核对申请与证据后核准"},at)
        if status=="settled":x=run("claim_action",{"actor_id":tpm.FINANCE,"claim_id":x["id"],"revision":x["revision"],"action":"settle","note":"模拟登记核销记录（非真实支付）","reference":"SET-"+ref},at)
        return x
    c=campaign("TPM-1229","年末单店陈列试点","NOVA-330",[8],35000,35000,4,"2026-12-29","2026-12-29",stamp("2026-12-29","07:10"))
    e=execute(c,8,"sfa-demo-prior-8","rep-chen",stamp("2026-12-29","10:00"),"accept")
    claim(c,e,20000,"CLAIM-1229",stamp("2026-12-29","11:00"),"settled")
    run("campaign_action",{"actor_id":tpm.OPS,"campaign_id":c["id"],"revision":c["revision"],"action":"close","note":"活动期已结束，模拟核销全部处理完成"},stamp("2026-12-30","07:00"))
    a=campaign("TPM-NOVA","跨年可乐陈列激励","NOVA-330",[1,2,3,4],180000,80000,4,"2026-12-30","2027-01-05",stamp("2026-12-30","07:15"))
    b=campaign("TPM-MINTA","气泡水终端曝光计划","MINTA-330",[1,4,5],100000,50000,2,"2026-12-30","2027-01-03",stamp("2026-12-30","07:16"))
    ea=execute(a,1,"sfa-demo-audit-1","rep-chen",stamp("2026-12-30","09:20"),"accept","sfa-demo-visit-1")
    execute(a,2,"sfa-demo-audit-2","rep-chen",stamp("2026-12-30","11:30"),"reject")
    execute(a,4,"sfa-demo-audit-4","rep-lin",stamp("2026-12-30","09:30"))
    eb1=execute(b,1,"sfa-demo-audit-1","rep-chen",stamp("2026-12-30","09:25"),"accept","sfa-demo-visit-1")
    eb4=execute(b,4,"sfa-demo-audit-4","rep-lin",stamp("2026-12-30","09:35"),"accept")
    claim(a,ea,60000,"CLAIM-N01",stamp("2026-12-30","10:00"),"settled")
    claim(b,eb1,30000,"CLAIM-M01",stamp("2026-12-30","10:01"),"pending")
    claim(b,eb4,40000,"CLAIM-M04",stamp("2026-12-30","10:02"),"approved")
    campaign("TPM-JAN","一月新品陈列草案","NOVA-ENERGY-330",[1,3,5],120000,40000,2,"2027-01-06","2027-01-12",stamp("2026-12-30","12:20"),False)
    for k in tpm.KEYS:
        for item in s[k]:item["origin"]="synthetic"
    return s,channel,stores,products,audits,visits
def dataset():
    return tpm.projection(*context(),AS_OF,"demo")
