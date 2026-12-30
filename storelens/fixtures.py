"""Generate original, synthetic calibrated retail bay and known labels.
No protected third-party models, photos or brands are bundled."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import json, random
from .engine import CATALOG,PLAN_ROWS,ACTUAL_ROWS,LAYOUT,cell_box

def rgb(h): return tuple(int(h.lstrip('#')[i:i+2],16) for i in (0,2,4))
def blend(c,k):return tuple(max(0,min(255,int(i*k))) for i in c)
def font(size,bold=False):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","DejaVuSans.ttf"]:
        try:return ImageFont.truetype(p,size)
        except OSError:pass
    return ImageFont.load_default()
def generate(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    W,H=1440,960
    img=Image.new("RGB",(W,H),(32,39,43));d=ImageDraw.Draw(img)
    # Shelf backdrop, diffuse light and rails.
    for y in range(H):
        k=8+int(10*(1-y/H));d.line((0,y,W,y),fill=(30+k,34+k,39+k))
    d.rectangle((10,9,W-11,H-10),outline=(80,91,101),width=8)
    catalog={p["sku"]:p for p in CATALOG}; gt=[]
    rng=random.Random(20261229)
    for r,row in enumerate(ACTUAL_ROWS,1):
        for c,sku in enumerate(row,1):
            bx,by,bw,bh=cell_box(r,c,3,8)
            x,y,w,h=bx*W,by*H,bw*W,bh*H
            d.rectangle((int(x),int(y),int(x+w)-1,int(y+h)-1),fill=(40,44,48))
            d.line((x,y+h*.08,x+w,y+h*.08),fill=(48,52,56),width=2)
            if sku is not None:
                p=catalog.get(sku);color=rgb(p["color"]) if p else (180,185,174)
                name=p["brand"].upper() if p else "AURA"
                px,py,pw,ph=int(x+w*.13),int(y+h*.105),int(w*.74),int(h*.74)
                d.rounded_rectangle((px+7,py+12,px+pw+8,py+ph+12),radius=12,fill=(26,29,32))
                # Cylindrical package lighting across surface; bright enough for controlled HSV matching.
                d.rounded_rectangle((px,py,px+pw,py+ph),radius=14,fill=blend(color,.66))
                for dx in range(4,pw-3):
                    k=.69+.36*(1-abs(dx-pw*.38)/(pw*.66))
                    d.line((px+dx,py+12,px+dx,py+ph-12),fill=blend(color,k))
                d.ellipse((px+1,py,px+pw-1,py+20),fill=(190,196,198),outline=(112,121,127),width=2)
                d.ellipse((px+pw*.39,py+5,px+pw*.65,py+13),fill=(108,116,120))
                d.rounded_rectangle((px+12,py+32,px+pw-12,py+ph-20),radius=9,outline=blend(color,1.27),width=2)
                d.ellipse((px+pw*.25,py+ph*.50,px+pw*.75,py+ph*.77),outline=blend(color,1.18),width=3)
                fw=font(22,True);l=d.textbbox((0,0),name,font=fw);d.text((px+(pw-(l[2]-l[0]))/2,py+ph*.35),name,font=fw,fill=(250,250,244))
                d.text((px+pw*.23,py+ph*.79),"330 ML",font=font(12,True),fill=(240,240,231))
                d.ellipse((px+2,py+ph-10,px+pw-2,py+ph),fill=blend(color,.77),outline=(120,126,127),width=1)
            # Small price-label / shelf rail for every planned cell.
            rail=int(y+h*.89);d.rectangle((int(x),rail,int(x+w),int(y+h)),fill=(129,137,141))
            d.line((int(x),rail+2,int(x+w),rail+2),fill=(200,204,205),width=2)
            p=catalog[PLAN_ROWS[r-1][c-1]]
            d.rounded_rectangle((int(x+w*.23),rail+6,int(x+w*.77),int(y+h)-6),radius=2,fill=(244,244,237))
            d.text((int(x+w*.32),rail+7),f"¥{p['price']:.1f}",font=font(14,True),fill=(32,38,43))
            gt.append({"row":r,"col":c,"expected":PLAN_ROWS[r-1][c-1],"observed":sku if sku!="UNKNOWN" else None,"observation":"empty" if sku is None else "unknown" if sku=="UNKNOWN" else "visible"})
    # Light shelf frame. 
    d.rectangle((13,13,42,H-13),fill=(76,86,91));d.rectangle((W-43,13,W-13,H-13),fill=(76,86,91))
    img.save(root/"calibrated_shelf.jpg",quality=95)
    (root/"ground_truth.json").write_text(json.dumps({"description":"原创受控合成样本；仅用于基线和规则演示","slots":gt},ensure_ascii=False,indent=2),encoding="utf8")
    for p in CATALOG:
        pic=Image.new("RGB",(240,240),(239,243,245));a=ImageDraw.Draw(pic)
        color=rgb(p["color"]);a.rounded_rectangle((76,19,164,220),radius=16,fill=blend(color,.90));a.ellipse((77,17,163,37),fill=(184,193,199))
        a.text((120,104),p["brand"].upper(),anchor="mm",font=font(17,True),fill="white")
        a.text((120,164),"330 ML",anchor="mm",font=font(12),fill="white")
        pic.save(root/(p["sku"]+".jpg"),quality=90)
if __name__=="__main__": generate(Path(__file__).resolve().parents[1]/"fixtures")
