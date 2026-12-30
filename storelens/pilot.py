"""Illustrative operating economics; inputs are assumptions, not actual ROI."""
import math
DEFAULT={"monthly_inspections":600,"manual_minutes":12,"assisted_minutes":7,"hourly_cost":45,"api_cost":0.25,"monthly_fee":399,"setup_cost":1500,"amort_months":6}
def calculate(x):
    if set(x)!=set(DEFAULT) or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 or v>1e8 for v in x.values()) or x["amort_months"]<=0:raise ValueError("参数须为有限非负数，摊销月数大于 0")
    hours=x["monthly_inspections"]*(x["manual_minutes"]-x["assisted_minutes"])/60
    saving=hours*x["hourly_cost"];api=x["monthly_inspections"]*x["api_cost"];operating=saving-api-x["monthly_fee"];amort=x["setup_cost"]/x["amort_months"]
    return {"hours_saved":round(hours,2),"labor_saving":round(saving,2),"api_monthly":round(api,2),"net_before_setup":round(operating,2),"setup_amortization":round(amort,2),"net_monthly":round(operating-amort,2),"payback_months":round(x["setup_cost"]/operating,2) if operating>0 else None,"warning":"情景假设；新流程时间必须含人工复核，不是实际客户 ROI。"}
