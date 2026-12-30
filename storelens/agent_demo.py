"""Fixed fictional dataset; never writes to the user's database."""
import datetime as dt,json
from pathlib import Path
from . import engine,knowledge
AS_OF=dt.date(2026,12,30)
def context():
    manifest=json.loads((Path(__file__).resolve().parents[1]/"benchmark/reference/variant_photo_manifest.json").read_text())
    products=manifest["catalog"];rows=manifest["plan"];audits=[];tasks=[]
    for id,store,day,match,confirmed in [
        ("old","湖滨店",25,5,True),("prev","湖滨店",28,6,True),("a1","湖滨店",29,7,True),
        ("a2","徐汇店",29,9,True),("a3","规格验证店",30,10,True),("pending","湖滨店",30,3,False)]:
        raw=[]
        for r,row in enumerate(rows,1):
            for c,sku in enumerate(row,1):
                i=(r-1)*6+c-1;other=next(p["sku"] for p in products if p["sku"]!=sku)
                obs="visible" if i<match or (i-match)%3==1 else "empty" if (i-match)%3==0 else "unknown"
                raw.append(dict(row=r,col=c,observation=obs,observed=sku if i<match else other if obs=="visible" else None,score=None,reason="原创模拟经营记录"))
        slots=engine.normalize_observations(raw,rows,products,"manual",manifest["layout"])
        if confirmed:
            for s in slots:
                s["reviewed"]=True;s["note"]="模拟人工确认"
                if s["status"]=="suspected_gap":s["status"]="confirmed_gap"
        stamp=f"2026-12-{day:02d}T10:00:00+08:00"
        a=dict(id="agent-demo-"+id,store={"id":"demo-"+store,"name":"星桥便利 · "+store},created_at=stamp,status="已确认" if confirmed else "待复核",slots=slots,products=products,metrics=engine.metrics(slots,products))
        if confirmed:
            a["finalized_at"]=stamp
            for i,t in enumerate(engine.make_tasks(a)):
                t["status"]=["待处理","处理中","已完成","待处理"][i%4];tasks.append(t)
        audits.append(a)
    return dict(audits=audits,tasks=tasks,products=products,documents=knowledge.builtin_documents())
