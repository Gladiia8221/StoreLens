"""Build the standalone offline portfolio demo from actual backend fixtures."""
from pathlib import Path
import os,tempfile,json,base64,mimetypes
from fastapi.testclient import TestClient
from storelens.app import app,FIX
from storelens import decision
ROOT=Path(__file__).resolve().parent
def build(output):
    output=Path(output)
    with tempfile.TemporaryDirectory() as td:
        old=os.environ.get("STORELENS_DATA_DIR");os.environ["STORELENS_DATA_DIR"]=td
        try:
            with TestClient(app) as client:
                boot=client.get("/api/bootstrap").json()
                photo=client.get("/api/inspections/"+boot["audits"][0]["id"]).json()
                calibration=client.post("/api/inspections/demo/calibration").json()
                calibration["source"]="原创合成样本 · HSV 基线实测回放（离线）"
                calibration["meta"]["kind"]="后端 CPU HSV 实测结果回放"
                calibration["meta"]["warning"]="离线文件回放已计算的基线结果，不在浏览器运行视觉模型；仅支持受控合成样本。"
                templates={"photo":photo,"calibration":calibration}
                for kind in ["vision-warm","vision-cool","vision-multi"]:
                    sample=client.post("/api/inspections/demo/"+kind).json()
                    sample["source"]+=" · 实测回放（离线）"
                    sample["meta"]["warning"]+=" 离线仅回放，不执行 OCR。"
                    templates[kind]=sample
                for kind in ["dify-warm","dify-cool"]:
                    sample=client.post("/api/inspections/demo/"+kind).json()
                    assert sample["provider"]=="dify_replay"
                    templates[kind]=sample
                for kind in ["crop-clearcase","crop-controlled"]:
                    sample=client.post("/api/inspections/demo/"+kind).json()
                    assert sample["provider"]=="dify_fused_replay"
                    templates[kind]=sample
                for kind in ["reference-photo","reference-controlled"]:
                    sample=client.post("/api/inspections/demo/"+kind).json()
                    assert sample["provider"]=="dify_reference_replay"
                    templates[kind]=sample
                assets={}
                for filename in ["simulated_store.png","calibrated_shelf.jpg","eval/warm.png","eval/cool.png","v13/clearcase.png","v13/controlled.jpg","v14/variant_shelf.png","v14/variant_controlled.jpg"]+[p.relative_to(FIX).as_posix() for p in (FIX/"v14/refs").glob("*.jpg")]+[x.name for x in FIX.glob("*-330.jpg")]:
                    data=(FIX/filename).read_bytes();mime=mimetypes.guess_type(filename)[0]
                    assets["/fixtures/"+filename]=f"data:{mime};base64,"+base64.b64encode(data).decode()
                offline={"db":{"catalog":boot["catalog"],"stores":boot["stores"],"plans":boot["plans"],"full":[photo],"tasks":[],"templates":templates,"visits":[],"dms":{"distributors":[],"assignments":[],"orders":[],"ledger":[]},"tpm":{"campaigns":[],"executions":[],"claims":[]}},"images":assets,"evaluation":client.get("/api/evaluation").json(),"agent":client.get("/api/agent/replays").json(),"knowledge":client.get("/api/knowledge").json(),"sfa":client.get("/api/sfa").json(),"dms":client.get("/api/dms").json(),"tpm":client.get("/api/tpm").json(),"decision":decision.demo_snapshot(),"decision_options":client.get("/api/decision/options").json()}
                html=(ROOT/"static/index.html").read_text(encoding="utf8")
                # The offline artifact intentionally cannot request any network resource.
                html=html.replace('<meta charset="utf-8">', """<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">""")
                html=html.replace('<link rel="stylesheet" href="/assets/style.css">','<style>'+(ROOT/"static/style.css").read_text(encoding="utf8")+'</style>')
                payload=json.dumps(offline,ensure_ascii=False,separators=(",",":")).replace("</","<\\/")
                html=html.replace('<script src="/assets/app.js"></script>','<script>window.STORELENS_OFFLINE='+payload+';\n'+(ROOT/"static/app.js").read_text(encoding="utf8").replace("</script","<\\/script")+'</script>')
                output.write_text(html,encoding="utf8")
        finally:
            if old is None:os.environ.pop("STORELENS_DATA_DIR",None)
            else:os.environ["STORELENS_DATA_DIR"]=old
    return output
if __name__=="__main__":
    import sys
    print(build(sys.argv[1] if len(sys.argv)>1 else ROOT/"StoreLens_V3.0_离线体验.html"))
