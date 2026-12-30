"""Opt-in local multi-tenant authentication. No default accounts or passwords.
Separate auth DB and tenant directories; same-origin HttpOnly session + CSRF.
Prototype only: production identity, TLS, backups, rate limits and security review remain required.
"""
from __future__ import annotations
import hashlib,hmac,json,os,re,secrets,sqlite3,time
from pathlib import Path
from . import db
COOKIE="storelens_session"
LIFETIME=8*3600
ROLES={"admin","operator","viewer"}
ID=re.compile(r"[a-zA-Z0-9_-]{2,48}\Z")
ITERATIONS=310_000
def enabled():return os.getenv("STORELENS_ENTERPRISE","0")=="1"
def allow_model():return not enabled() or os.getenv("STORELENS_ENTERPRISE_ALLOW_MODEL","0")=="1"
def base():return db.base_root()
def connect():
    b=base();b.mkdir(parents=True,exist_ok=True)
    f=b/"auth.sqlite3"
    d=sqlite3.connect(f,timeout=10);d.row_factory=sqlite3.Row
    try:os.chmod(f,0o600)
    except OSError:pass
    d.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS accounts (tenant TEXT, username TEXT, role TEXT NOT NULL, salt TEXT NOT NULL, digest TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant,username));
    CREATE TABLE IF NOT EXISTS sessions (digest TEXT PRIMARY KEY, tenant TEXT NOT NULL, username TEXT NOT NULL, csrf TEXT NOT NULL, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS attempts (tenant TEXT NOT NULL, username TEXT NOT NULL, window INTEGER NOT NULL, failures INTEGER NOT NULL, PRIMARY KEY(tenant,username));
    CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, tenant TEXT NOT NULL, username TEXT NOT NULL, role TEXT NOT NULL, method TEXT NOT NULL, path TEXT NOT NULL, status INTEGER NOT NULL);
    """)
    return d
def safe_id(value):
    if not isinstance(value,str) or not ID.fullmatch(value):raise ValueError("账户或租户标识无效")
    return value
def tenant_root(tenant):
    return base()/"tenants"/safe_id(tenant)
def password_hash(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),ITERATIONS).hex()
def token_hash(token):return hashlib.sha256(token.encode()).hexdigest()
def create_account(tenant,username,role,password):
    tenant=safe_id(tenant);username=safe_id(username)
    if role not in ROLES:raise ValueError("无效角色")
    if not isinstance(password,str) or not 12<=len(password)<=128:raise ValueError("密码须为12至128字符")
    salt=secrets.token_hex(16);digest=password_hash(password,salt)
    with connect() as d:
        try:d.execute("INSERT INTO accounts(tenant,username,role,salt,digest) VALUES(?,?,?,?,?)",(tenant,username,role,salt,digest))
        except sqlite3.IntegrityError:raise ValueError("账户已存在；本命令不会覆盖") from None
def login(tenant,username,password,now=None):
    now=int(time.time() if now is None else now)
    try:safe_id(tenant);safe_id(username)
    except ValueError:return None
    if not isinstance(password,str) or len(password)>128:return None
    with connect() as d:
        d.execute("BEGIN IMMEDIATE")
        attempts=d.execute("SELECT window,failures FROM attempts WHERE tenant=? AND username=?",(tenant,username)).fetchone()
        if attempts and now-attempts["window"]<60 and attempts["failures"]>=5:return None
        a=d.execute("SELECT * FROM accounts WHERE tenant=? AND username=? AND active=1",(tenant,username)).fetchone()
        # Constant-work failure path; no account existence hint.
        trial=password_hash(password,a["salt"] if a else "0"*32)
        ok=bool(a and hmac.compare_digest(trial,a["digest"]))
        if not ok:
            window=attempts["window"] if attempts and now-attempts["window"]<60 else now
            failures=attempts["failures"]+1 if attempts and now-attempts["window"]<60 else 1
            d.execute("INSERT OR REPLACE INTO attempts VALUES(?,?,?,?)",(tenant,username,window,failures));return None
        d.execute("DELETE FROM attempts WHERE tenant=? AND username=?",(tenant,username))
        d.execute("DELETE FROM sessions WHERE expires<=?",(now,))
        token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(24)
        d.execute("INSERT INTO sessions VALUES(?,?,?,?,?)",(token_hash(token),tenant,username,csrf,now+LIFETIME))
        return {"token":token,"csrf":csrf,"tenant":tenant,"username":username,"role":a["role"],"expires":now+LIFETIME}
def principal(token,now=None):
    if not isinstance(token,str) or not 32<=len(token)<=128:return None
    with connect() as d:
        r=d.execute("SELECT s.tenant,s.username,s.csrf,s.expires,a.role FROM sessions s JOIN accounts a ON a.tenant=s.tenant AND a.username=s.username WHERE s.digest=? AND s.expires>? AND a.active=1",(token_hash(token),int(time.time() if now is None else now))).fetchone()
        return dict(r) if r else None
def logout(token):
    if token:
        with connect() as d:d.execute("DELETE FROM sessions WHERE digest=?",(token_hash(token),))
def permitted(role,method,path):
    if role not in ROLES:return False
    if path=="/api/auth/events":return role=="admin"
    if path=="/api/auth/logout":return True
    if method in ("GET","HEAD","OPTIONS"):return True
    if role=="admin":return True
    if role=="viewer":return False
    # Operator: inspections, SFA visits, tasks, local/remote model chat if opted-in.
    return path.startswith(("/api/inspections/","/api/tasks/","/api/sfa/visits")) or path in {"/api/layout/suggest","/api/agent/chat","/api/decision/chat"}
def audit(p,method,path,status):
    # No bodies, query strings, photos, token, passwords or model inputs.
    with connect() as d:d.execute("INSERT INTO events(ts,tenant,username,role,method,path,status) VALUES(?,?,?,?,?,?,?)",(int(time.time()),p["tenant"],p["username"],p["role"],method,path[:240],status))
def events(tenant,limit=100):
    with connect() as d:r=d.execute("SELECT ts,username,role,method,path,status FROM events WHERE tenant=? ORDER BY id DESC LIMIT ?",(safe_id(tenant),max(1,min(200,int(limit))))).fetchall()
    return [dict(x) for x in r]
