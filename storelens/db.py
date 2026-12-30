from __future__ import annotations
import sqlite3, json, os
from contextvars import ContextVar
from pathlib import Path
from .engine import *

_tenant_root=ContextVar("storelens_tenant_root",default=None)
def base_root():return Path(os.environ.get("STORELENS_DATA_DIR",Path(__file__).resolve().parents[1]/"data"))
def root():return _tenant_root.get() or base_root()
def connect():
    directory=root();directory.mkdir(parents=True,exist_ok=True);(directory/"images").mkdir(exist_ok=True)
    db=sqlite3.connect(directory/"storelens.sqlite3",timeout=10);db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON");db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS objects (kind TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(kind,id))")
    return db
def upsert(db,kind,id,payload):
    db.execute("INSERT INTO objects(kind,id,payload) VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET payload=excluded.payload",(kind,id,json.dumps(payload,ensure_ascii=False)))
def get(db,kind,id):
    r=db.execute("SELECT payload FROM objects WHERE kind=? AND id=?",(kind,id)).fetchone()
    return json.loads(r["payload"]) if r else None
def all_(db,kind):
    return [json.loads(x["payload"]) for x in db.execute("SELECT payload FROM objects WHERE kind=? ORDER BY rowid DESC",(kind,))]
def seed(db):
    if get(db,"meta","seed"):
        seed_reference_gallery(db)
        return
    for p in CATALOG+PHOTO_CATALOG:
        product=dict(p)
        if p in CATALOG:product["reference"]="/fixtures/"+p["sku"]+".jpg"
        upsert(db,"catalog",product["sku"],product)
    for s in [DEMO_STORE,PHOTO_STORE]:upsert(db,"store",s["id"],s)
    for p in [DEMO_PLAN,PHOTO_PLAN]:upsert(db,"plan",p["store_id"],p)
    upsert(db,"meta","seed",{"version":1})
    db.commit()
    seed_reference_gallery(db)

def seed_reference_gallery(db):
    # Upgrade existing stores non-destructively. Preserve user-authored product fields.
    if get(db,"meta","reference_seed"):return
    base=Path(__file__).resolve().parents[1]/"benchmark/reference"
    catalog=json.loads((base/"variant_photo_manifest.json").read_text(encoding="utf8"))["catalog"]
    gallery=json.loads((base/"gallery.json").read_text(encoding="utf8"))
    for sku,files in gallery.items():
        existing=get(db,"catalog",sku)
        product=dict(existing or next(p for p in catalog if p["sku"]==sku))
        # Only seed the built-in NOVA variants; never overwrite uploaded user gallery.
        if not product.get("variant_terms"):product["variant_terms"]=next(p for p in catalog if p["sku"]==sku)["variant_terms"]
        if existing and str(existing.get("reference","")).startswith("/api/images/"):
            product["references"]=existing.get("references") or [existing["reference"]]
        else:
            product["references"]=["/fixtures/"+f for f in files]
            product["reference"]=product["references"][0]
        upsert(db,"catalog",sku,product)
    case=json.loads((base/"variant_photo_manifest.json").read_text(encoding="utf8"))
    store={"id":"demo-reference-01","name":"星桥便利 · 规格验证店","location":"原创模拟门店","type":"便利店","catalog_scope":[p["sku"] for p in case["catalog"]]}
    if not get(db,"store",store["id"]):
        upsert(db,"store",store["id"],store)
        upsert(db,"plan",store["id"],{"id":"reference-plan","store_id":store["id"],"name":"同品牌规格验证 · 2层6位","rows":case["plan"]})
    upsert(db,"meta","reference_seed",{"version":1});db.commit()
