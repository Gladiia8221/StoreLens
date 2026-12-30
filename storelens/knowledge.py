"""Local lexical retrieval with stable passage citations; no vector/embedding claims."""
from pathlib import Path
from collections import Counter
import math,re,hashlib,unicodedata
ROOT=Path(__file__).resolve().parents[1]
def builtin_documents():
    out=[]
    for f in sorted((ROOT/"fixtures/knowledge").glob("*.md")):
        text=f.read_text(encoding="utf8");title=text.splitlines()[0].lstrip("# ")
        out.append({"id":"kb-"+f.name[:2],"title":title,"version":"1.0","text":text,"kind":"模拟制度","active":True})
    return out

def chunks(documents):
    for doc in documents:
        if not doc.get("active",True):continue
        text=doc["text"];section="正文";buf=[]
        def emit(section,buf):
            body="\n".join(buf).strip()
            if not body:return
            # Bound each chunk; split long user sections, preserve stable citation IDs.
            for i in range(0,len(body),480):
                part=body[i:i+480].strip()
                if part:
                    key=hashlib.sha256((doc["id"]+"|"+doc["version"]+"|"+section+"|"+str(i)+"|"+part).encode()).hexdigest()[:12]
                    yield {"chunk_id":"K-"+key,"doc_id":doc["id"],"title":doc["title"],"version":doc["version"],"section":section,"text":part,"kind":doc.get("kind","用户上传")}
        for line in text.splitlines():
            if re.match(r"^#{1,6}\s+",line):
                yield from emit(section,buf);buf=[];section=line.lstrip("# ").strip()[:100]
            else:buf.append(line)
        yield from emit(section,buf)

def tokens(s):
    s=unicodedata.normalize("NFKC",str(s)).lower()
    out=re.findall(r"[a-z0-9][a-z0-9_-]*",s)
    for seq in re.findall(r"[\u3400-\u9fff]+",s):
        out.extend(seq[i:i+2] for i in range(len(seq)-1))
    return out

def search(documents,query,limit=3):
    return search_passages(list(chunks(documents)),query,limit)

def search_passages(passages,query,limit=3):
    q=set(tokens(query));passages=list(passages)
    if not q or not passages:return []
    contents=[Counter(tokens(p["title"]+" "+p["section"]+" "+p["text"])) for p in passages]
    heads=[set(tokens(p["title"]+" "+p["section"])) for p in passages]
    df=Counter(t for c in contents for t in c);n=len(contents);avg=sum(sum(c.values()) for c in contents)/n
    results=[]
    english={t for t in q if re.fullmatch(r"[a-z0-9][a-z0-9_-]*",t)}
    for p,c,h in zip(passages,contents,heads):
        matched=q&c.keys()
        if len(matched)<2 and not (matched&english):continue
        score=0
        for t in matched:
            idf=math.log(1+(n-df[t]+.5)/(df[t]+.5))
            score+=idf*(c[t]*2.2/(c[t]+1.2*(.25+.75*sum(c.values())/max(avg,1))))*(1.5 if t in h else 1)
        if score>=1.6:results.append({**p,"score":round(score,4),"matched_terms":sorted(matched)})
    return sorted(results,key=lambda r:(-r["score"],r["chunk_id"]))[:max(1,min(limit,5))]

def from_text(title,version,text,doc_id):
    title=title.strip();version=version.strip();text=text.strip()
    if not title or len(title)>100 or not version or len(version)>30 or not 20<=len(text)<=30000:raise ValueError("标题、版本或正文长度无效（正文 20–30000 字符）")
    return {"id":doc_id,"title":title,"version":version,"text":text,"kind":"用户资料","active":True}
