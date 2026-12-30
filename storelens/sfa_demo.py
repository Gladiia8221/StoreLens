"""Fixed, read-only synthetic SFA scenario; no database writes."""
import copy,datetime as dt
from . import sfa,agent_demo,engine
DATE="2026-12-30"; AS_OF=sfa.parse(DATE+"T13:00:00+08:00")
def time(t):return sfa.parse(DATE+"T"+t+":00+08:00")
def context():
    stores=[{"id":"sfa-demo-"+str(i),"name":"星桥便利 · "+n,"type":"便利店","location":"虚构门店"} for i,n in enumerate(["湖滨店","徐汇店","虹桥店","规格验证店","滨江店","东岸店","云桥店","明珠店","枫林店"],1)]
    old=agent_demo.context()["audits"];templates=[a for a in old if a["status"]=="已确认"][-3:]
    visits=[];audits=[];tasks=[]
    for i,(rep,plan,objective,check,submit,review) in enumerate([
      ("chen","08:30","标准陈列巡检与昨日问题复核","08:36","08:57","approve"),
      ("chen","10:00","重点规格复核与活动物料沟通","10:24","10:45","return"),
      ("chen","14:00","与店长沟通下期陈列计划",None,None,None),
      ("lin","09:00","新规格陈列与标签核对","08:58","09:20",None),
      ("lin","11:00","门店正面货架巡检","11:18",None,None),
      ("lin","11:30","拜访门店并记录活动线索",None,None,None),
      ("lin","15:00","门店常规巡检",None,None,"cancel"),
    ],1):
        repid="rep-"+rep;mgr="mgr-west" if rep=="chen" else "mgr-east";v=sfa.create({"rep_id":repid,"actor_id":mgr,"date":DATE,"planned_time":plan,"store_id":stores[i-1]["id"],"objective":objective},stores,visits,time("07:30"),"sfa-demo-visit-"+str(i));v["origin"]="synthetic"
        if check:
            v=sfa.transition(v,{"action":"checkin","actor_id":repid,"revision":v["revision"],"attested":True},visits,audits,time(check))
        if submit:
            a=copy.deepcopy(templates[(i-1)%3]);a["id"]="sfa-demo-audit-"+str(i);a["store"]=stores[i-1];a["created_at"]=sfa.stamp(time(check)+dt.timedelta(minutes=1));a["finalized_at"]=sfa.stamp(time(submit)-dt.timedelta(minutes=1));a["source"]="原创模拟已确认巡检（非真实照片）";audits.append(a)
            for j,t in enumerate(engine.make_tasks(a)):
                t["status"]="已完成" if j==0 and review=="approve" else "待处理";tasks.append(t)
            v=sfa.transition(v,{"action":"submit","actor_id":repid,"revision":v["revision"],"audit_id":a["id"],"communicated":True,"promotion":"pending" if review=="return" else "none","note":"模拟记录：完成货位核对并和门店负责人沟通。","followup":"模拟：现场核查异常货位，后续跟踪整改证据。"},visits,audits,time(submit))
        if review in {"approve","return"}:
            v=sfa.transition(v,{"action":review,"actor_id":mgr,"revision":v["revision"],"reason":"模拟验收：证据齐全，整改任务继续跟踪。" if review=="approve" else "活动物料信息还需补充核对。"},visits,audits,time("09:12" if review=="approve" else "11:15"))
        if review=="cancel":v=sfa.transition(v,{"action":"cancel","actor_id":mgr,"revision":v["revision"],"reason":"模拟门店临时调整，取消当日计划。"},visits,audits,time("12:20"))
        visits.append(v)
    # Distinct historical audit from an unplanned store provides a real risk-ranking fixture.
    prior=copy.deepcopy(templates[0]);prior["id"]="sfa-demo-prior-8";prior["store"]=stores[7]
    prior["created_at"]="2026-12-29T09:10:00+08:00";prior["finalized_at"]="2026-12-29T09:30:00+08:00";prior["source"]="原创模拟历史已确认巡检"
    audits.append(prior);tasks.extend(engine.make_tasks(prior))
    return visits,audits,tasks,stores
def dataset():
    v,a,t,s=context();return sfa.view_data(v,a,t,s,DATE,AS_OF,"demo")
