"""Dify Workflow service adapter; requires explicit configuration and upload consent.
Use a published workflow's custom single-file input, not legacy global attachments.
"""
import base64,json,os,re,time,uuid
from urllib.parse import urlparse
import httpx
from .vision import annotate
from . import cropfusion, gateway
from io import BytesIO

def config():
    return gateway.config("STORELENS_DIFY")

def analyze(image,rows,products,layout,client=None,input_mode="grid"):
    cfg=config()
    if not cfg["configured"]:raise ValueError("Dify 工作流未配置，请设置本地环境变量。")
    gateway.checked_base(cfg)
    user="storelens-"+uuid.uuid4().hex
    headers={"Authorization":"Bearer "+cfg["key"]}
    if input_mode not in ("grid","contact"):raise ValueError("未知 Dify 图片输入方式")
    if input_mode=="contact":
        buf=BytesIO();cropfusion.contact_sheet(image,len(rows),len(rows[0]),layout).save(buf,format="JPEG",quality=90)
        payload=buf.getvalue()
    else:payload=base64.b64decode(annotate(image,rows,layout).split(",",1)[1])
    catalog=[{k:p.get(k) for k in ("sku","name","brand","description")} for p in products]
    start=time.perf_counter()
    close=client is None;client=client or httpx.Client(timeout=95,follow_redirects=False)
    try:
        resp=client.post(cfg["base"]+"/files/upload",headers=headers,data={"user":user},files={"file":("shelf.jpg",payload,"image/jpeg")})
        resp.raise_for_status();fileid=resp.json()["id"]
        if not isinstance(fileid,str) or not fileid:raise ValueError("Dify 未返回有效文件 ID")
        body={"inputs":{"shelf_image":{"type":"image","transfer_method":"local_file","upload_file_id":fileid},
                         "catalog_json":json.dumps(catalog,ensure_ascii=False),"grid":f"{len(rows)}x{len(rows[0])}"},
              "response_mode":"blocking","user":user}
        if cfg["binding"]=="unified":body["inputs"]["packet"]=""
        resp=client.post(cfg["base"]+"/workflows/run",headers=headers,json=body)
        resp.raise_for_status();response=resp.json();data=response.get("data",response)
        outputs=gateway.response_outputs(data,"result_json",unified=cfg["binding"]=="unified")
        output=outputs["result_json"]
        if isinstance(output,str):
            output=json.loads(re.sub(r"^[`~]{3}(?:json)?\s*|\s*[`~]{3}$","",output.strip(),flags=re.I))
        if not isinstance(output,dict) or not isinstance(output.get("observations"),list):
            raise ValueError("Dify 输出不符合 observations 接口契约")
        raw=data["outputs"].get("raw_observations",{})
        # Keep bounded raw evidence for the reviewer without response headers or credentials.
        raw_items=raw.get("observations",[]) if isinstance(raw,dict) else []
        raw_items=[{k:v.get(k) for k in ("row","col","observation","observed","score","reason")} for v in raw_items[:144] if isinstance(v,dict)] if isinstance(raw_items,list) else []
        result=output["observations"]
        extra={}
        if input_mode=="contact":
            evidence,stats=cropfusion.local_evidence(image,len(rows),len(rows[0]),products,layout)
            extra={"pre_fusion_observations":result,"local_evidence":evidence,"evidence_stats":stats}
            result=cropfusion.fuse(result,evidence,len(rows),len(rows[0]),products)
        # The cloud guard is not a trust boundary: retain candidates, but never accept model empty.
        rejected=sum(x.get("observation")=="empty" for x in result if isinstance(x,dict))
        result=[{**x,"observation":"unknown","observed":None,"reason":"模型空位候选，待人工确认"} if isinstance(x,dict) and x.get("observation")=="empty" and cfg["binding"]=="unified" else x for x in result]
        return result,{"input_mode":input_mode,"binding":cfg["binding"],"host_empty_candidates":rejected,**extra,"raw_observations":raw_items,"validation_summary":output.get("validation_summary",{}),"kind":"Dify Workflow 实际请求","elapsed_ms":round((time.perf_counter()-start)*1000),"total_tokens":data.get("total_tokens"),"cost_usd":None,"workflow_run_id":str(response.get("workflow_run_id") or "")[:100],"warning":"Dify 输出候选须人工复核；模型自评非校准概率。"}
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"Dify API HTTP {exc.response.status_code}，未生成替代结果") from None
    except (httpx.HTTPError,KeyError,TypeError,json.JSONDecodeError,AttributeError):
        raise ValueError("Dify 请求失败或输出格式错误，请检查 API、工作流参数及模型") from None
    finally:
        if close:client.close()
