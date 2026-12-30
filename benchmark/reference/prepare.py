"""Prepare V1.4 labels, controlled benchmark scene and Dify input.
The truth labels define evaluation only; model image receives coordinate labels.
"""
import json,random
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from storelens.engine import CATALOG,cell_box
from storelens.cropfusion import contact_sheet,local_evidence
ROOT=Path(__file__).resolve().parents[2]
DIR=ROOT/"benchmark/reference"; FIX=ROOT/"fixtures/v14"
catalog=[dict(p) for p in CATALOG]
for p in catalog:
    if p["sku"]=="NOVA-330":
        p.update(name="NOVA 经典可乐 330ml",description="蓝罐，CLASSIC 字样，白色波浪",variant_terms=["CLASSIC"])
catalog.append(dict(sku="NOVA-ENERGY-330",name="NOVA 能量饮料 330ml",brand="Nova",color="#225DA2",price=5.8,description="蓝罐，ENERGY 字样，黄色闪电",variant_terms=["ENERGY"]))
sku_map={p["sku"]:p for p in catalog}
truth=[["NOVA-330","NOVA-ENERGY-330",None,"MINTA-330","RUBI-330","SUNVA-330"],["LUMA-330","UNKNOWN","NOVA-ENERGY-330","NOVA-330",None,"MINTA-330"]]
plan=[["NOVA-330","NOVA-330","NOVA-330","MINTA-330","RUBI-330","SUNVA-330"],["LUMA-330","RUBI-330","NOVA-ENERGY-330","NOVA-ENERGY-330","SUNVA-330","MINTA-330"]]
layout=dict(left=.005,top=.06,right=.995,bottom=.94)
photo=dict(case="variant_photo",file="v14/variant_shelf.png",group="generated_holdout",actual=truth,plan=plan,layout=layout,catalog=catalog,annotation="人工核对生成图：上排 CLASSIC、ENERGY、空、MINTA、RUBI、SUNVA；下排 LUMA、银色 AURA、ENERGY、CLASSIC、空、MINTA。")
def font(n):
    return ImageFont.truetype("DejaVuSans-Bold.ttf",n)
def render_controlled():
    # Independent renderer, not derived from reference images. Includes same color variants and unknown label.
    actual=[["NOVA-ENERGY-330","NOVA-330",None,"SUNVA-330","NOVA-ENERGY-330","UNKNOWN"],["NOVA-330","RUBI-330","MINTA-330","NOVA-ENERGY-330",None,"LUMA-330"]]
    W,H=1440,920;lay=dict(left=.035,top=.04,right=.965,bottom=.96)
    img=Image.new("RGB",(W,H),(30,33,39));d=ImageDraw.Draw(img);rng=random.Random(1401)
    for r,line in enumerate(actual,1):
        for c,sku in enumerate(line,1):
            x,y,w,h=[v*dim for v,dim in zip(cell_box(r,c,2,6,lay),(W,H,W,H))]
            d.rectangle((x,y,x+w-2,y+h-1),fill=(22,25,28))
            if sku:
                p=sku_map.get(sku);brand=p["brand"].upper() if p else "AURA"
                color=p["color"] if p else "#8E9394";base=tuple(int(color[i:i+2],16) for i in (1,3,5))
                pw=w*rng.uniform(.63,.76);ph=h*rng.uniform(.73,.78);px=x+(w-pw)/2+rng.uniform(-4,4);py=y+20
                d.rounded_rectangle((px,py,px+pw,py+ph),radius=20,fill=base)
                for j in range(5,int(pw)-5):
                    shade=.62+.46*(1-abs(j-pw*.45)/(pw*.65))
                    d.line((px+j,py+16,px+j,py+ph-12),fill=tuple(min(255,int(ch*shade)) for ch in base))
                d.ellipse((px+1,py,px+pw-1,py+18),fill=(176,181,184))
                label="CLASSIC" if sku=="NOVA-330" else "ENERGY" if sku=="NOVA-ENERGY-330" else "330 ML"
                d.text((px+pw/2,py+ph*.28),brand,font=font(32),anchor="mm",fill="white")
                d.text((px+pw/2,py+ph*.45),label,font=font(23),anchor="mm",fill="white")
                if sku=="NOVA-330":
                    d.polygon([(px+pw*.06,py+ph*.69),(px+pw*.35,py+ph*.75),(px+pw*.73,py+ph*.60),(px+pw*.94,py+ph*.64),(px+pw*.94,py+ph*.75),(px+pw*.62,py+ph*.73),(px+pw*.33,py+ph*.87),(px+pw*.06,py+ph*.81)],fill=(240,243,248))
                elif sku=="NOVA-ENERGY-330":
                    d.polygon([(px+pw*.62,py+ph*.55),(px+pw*.27,py+ph*.78),(px+pw*.46,py+ph*.78),(px+pw*.36,py+ph*.91),(px+pw*.74,py+ph*.68),(px+pw*.55,py+ph*.68)],fill=(249,210,36))
                else:
                    d.text((px+pw/2,py+ph*.73),sku if p else "AURA-330",font=font(15),anchor="mm",fill="white")
            d.rectangle((x,y+h*.90,x+w,y+h-1),fill=(96,100,105));d.line((x,y+h*.90,x+w,y+h*.90),fill=(180,182,185),width=3)
    img.save(FIX/"variant_controlled.jpg",quality=94)
    return dict(case="variant_controlled",file="v14/variant_controlled.jpg",group="controlled_renderer",actual=actual,plan=plan,layout=lay,catalog=catalog,annotation="脚本生成独立受控样本；同品牌 CLASSIC/ENERGY 包装，同色不同图案，两个空位和一个目录外 AURA。")
if __name__=="__main__":
    for m in (photo,render_controlled()):
        case=m["case"];(DIR/(case+"_manifest.json")).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding="utf8")
        im=Image.open(ROOT/"fixtures"/m["file"]).convert("RGB")
        contact_sheet(im,2,6,m["layout"]).save(DIR/(case+"_contact.jpg"),quality=90)
        (DIR/(case+"_catalog.json")).write_text(json.dumps([{k:p.get(k) for k in ("sku","name","brand","description")} for p in catalog],ensure_ascii=False),encoding="utf8")
        ev,meta=local_evidence(im,2,6,catalog,m["layout"])
        (DIR/(case+"_evidence.json")).write_text(json.dumps({"evidence":ev,"meta":meta},ensure_ascii=False,indent=2),encoding="utf8")
        print(case,meta)
