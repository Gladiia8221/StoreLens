from pathlib import Path
from PIL import Image,ImageDraw
import random,json
from storelens.fixtures import font,rgb,blend
from storelens.engine import CATALOG,LAYOUT,cell_box
ROOT=Path(__file__).resolve().parents[2]
# No prediction-derived data. Deliberate dark package, empty positions, foreign brand and exact SKU label.
actual=[["RUBI-330",None,"NOVA-330","MINTA-330","SUNVA-330","UNKNOWN"],["LUMA-330","NOVA-330",None,"RUBI-330","MINTA-330","SUNVA-330"]]
plan=[["RUBI-330","NOVA-330","NOVA-330","MINTA-330","SUNVA-330","LUMA-330"],["LUMA-330","NOVA-330","SUNVA-330","MINTA-330","RUBI-330","SUNVA-330"]]
W,H=1440,920
pic=Image.new("RGB",(W,H),(25,31,35));d=ImageDraw.Draw(pic);rng=random.Random(130)
by={p["sku"]:p for p in CATALOG}
for r,row in enumerate(actual,1):
 for c,sku in enumerate(row,1):
  xx,yy,ww,hh=cell_box(r,c,2,6,LAYOUT);x,y,w,h=[v*dim for v,dim in zip((xx,yy,ww,hh),(W,H,W,H))]
  bg=(30+rng.randrange(10),34+rng.randrange(10),38+rng.randrange(10));d.rectangle((x,y,x+w-1,y+h-1),fill=bg)
  if sku:
   p=by.get(sku);base=rgb(p["color"]) if p else (83,84,84)
   if (r,c)==(2,2):base=(23,32,46) # dark NOVA packaging, should not become auto-empty
   name=p["brand"].upper() if p else "AURA"
   px,py,pw,ph=x+w*.18,y+h*.08,w*.64,h*.73
   d.rounded_rectangle((px+6,py+9,px+pw+6,py+ph+9),radius=18,fill=(14,17,19))
   d.rounded_rectangle((px,py,px+pw,py+ph),radius=18,fill=blend(base,.7))
   for j in range(6,int(pw)-6):
    d.line((px+j,py+15,px+j,py+ph-10),fill=blend(base,.71+.35*(1-abs(j-pw*.40)/(pw*.65))))
   d.ellipse((px+1,py,px+pw-1,py+26),fill=(170,178,180),outline=(87,92,92),width=2)
   d.text((px+pw/2,py+ph*.39),name,anchor="mm",font=font(31,True),fill=(249,246,239))
   d.text((px+pw/2,py+ph*.62),sku if p else "AURA-330",anchor="mm",font=font(19,True),fill=(245,243,239))
   d.text((px+pw/2,py+ph*.76),"330 ML",anchor="mm",font=font(16,True),fill=(245,243,239))
  d.rectangle((x,y+h*.89,x+w,y+h-1),fill=(94,102,106));d.line((x,y+h*.89,x+w,y+h*.89),fill=(165,170,172),width=3)
out=ROOT/"fixtures/v13/controlled.jpg";out.parent.mkdir(exist_ok=True);pic.save(out,quality=94)
manifest={"case":"controlled","file":"v13/controlled.jpg","group":"controlled_renderer","actual":actual,"plan":plan,"layout":LAYOUT,"catalog":CATALOG,"annotation":"脚本明确生成的已知标签；非真实门店。暗色 NOVA 在 2-2，目录外 AURA 在 1-6。"}
(ROOT/"benchmark/crop/controlled_manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
print(out)
