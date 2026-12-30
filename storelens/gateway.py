"""Server-side configuration for one published StoreLens workflow.
No browser or log ever needs the credential. A partial unified pair fails closed.
Legacy visual/decision bindings remain usable only when no unified override exists.
"""
import os
from urllib.parse import urlsplit

def config(legacy):
    ubase=os.getenv("STORELENS_UNIFIED_DIFY_BASE","").strip().rstrip("/")
    ukey=os.getenv("STORELENS_UNIFIED_DIFY_KEY","").strip()
    # An example BASE without a key is intentional: if set, do not accidentally
    # switch to a stale legacy credential when the unified key is missing.
    unified=bool(ubase or ukey)
    base,key=(ubase,ukey) if unified else (
        os.getenv(legacy+"_BASE","").strip().rstrip("/"),
        os.getenv(legacy+"_KEY","").strip())
    return {"configured":bool(base and key),"base":base,"key":key,
            "binding":"unified" if unified else "legacy"}

def checked_base(cfg):
    try:
        u=urlsplit(cfg["base"])
        if not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError()
        if not (u.scheme=="https" or (u.scheme=="http" and u.hostname=="127.0.0.1")):
            raise ValueError()
        if not u.path.endswith("/v1"):
            raise ValueError()
        return cfg["base"]
    except (ValueError,TypeError,KeyError):
        raise ValueError("Dify API 基址必须是 HTTPS（或本机 HTTP）的 /v1 地址") from None

def response_outputs(data,expected,*,unified=False):
    if not isinstance(data,dict) or data.get("status")!="succeeded":
        raise ValueError("Dify 工作流未成功完成，未生成替代结果")
    outputs=data.get("outputs")
    if not isinstance(outputs,dict) or outputs.get("status")=="invalid_input":
        raise ValueError("Dify 返回异常输入或无效输出，未生成替代结果")
    if expected not in outputs or outputs[expected] is None:
        raise ValueError("Dify 路由返回了意外的输出字段")
    if unified and any(outputs.get(k) is not None for k in
                       {"decision","decision_selection","result_json"}-{expected}):
        raise ValueError("Dify 返回多个互斥分支，未接受结果")
    return outputs

def public_status():
    a=config("STORELENS_DIFY");b=config("STORELENS_DECISION_DIFY")
    return {"binding":a["binding"],"vision_configured":a["configured"],
            "decision_configured":b["configured"],"requires_consent":True,
            "status":"configured_not_verified" if a["configured"] and b["configured"] else "not_configured"}
