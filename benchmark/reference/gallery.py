"""Extract reference panels from independently generated catalog sheet."""
from pathlib import Path
import json
from PIL import Image
ROOT=Path(__file__).resolve().parents[2];fix=ROOT/"fixtures/v14";im=Image.open(fix/"reference_sheet.png")
w,h=im.size
gallery={}
for col,sku in enumerate(("NOVA-330","NOVA-ENERGY-330")):
    gallery[sku]=[]
    for row in range(2):
        path=f"v14/refs/{sku}-{row+1}.jpg"
        im.crop((round(w*col/2),round(h*row/2),round(w*(col+1)/2),round(h*(row+1)/2))).convert("RGB").save(ROOT/"fixtures"/path,quality=93)
        gallery[sku].append(path)
(ROOT/"benchmark/reference/gallery.json").write_text(json.dumps(gallery,indent=2))
