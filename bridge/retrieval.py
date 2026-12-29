"""Opt-in project-local retrieval. Persistent records contain no source text."""
import array
import base64
import collections
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time

import checks
import control
import projects
from runtime import lease, run_tree
from storage import read, replace, digest

MODEL = "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"
VOCAB = "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"
SKIP = {"build","dist","target","out","vendor","generated","bin","obj","venv","coverage",
        "dependencies","packages","third_party","tmp","temp","cache","node_modules","__pycache__"}
TYPES = {".md",".py",".kt",".java",".ts",".tsx",".js",".jsx",".rs",".go",".ps1",
         ".c",".cpp",".cs",".h",".sh",".css",".html"}
PRIVATE = re.compile(r"credential|password|token|secret|private|auth|config|settings|keystore|id_rsa",re.I)
SECRET = re.compile(rb"-----BEGIN [\w ]*PRIVATE KEY|(?:password|api[_-]?key|secret|token)\s*[:=]\s*['" + b'"' + rb"]?\S{8,}|(?:ghp_|sk-)[\w-]{16,}",re.I)


def fingerprint(directory):
    root=projects.plain(Path(directory))
    if not directory or not Path(directory).is_absolute() or not (root/"lib").is_dir():
        raise ValueError("Choose a trusted isolated MiniLM bundle")
    stamp=hashlib.sha256()
    for name,expected in (("model.onnx",MODEL),("vocab.txt",VOCAB)):
        path=checks.source(root,name,128<<20)
        if digest(read(path))!=expected:
            raise ValueError("MiniLM model or vocabulary mismatch")
        stamp.update(expected.encode())
    def unreadable(error):
        raise ValueError("Cannot verify all auxiliary files") from error
    for directory,dirs,files in os.walk(projects.plain(root/"lib"),onerror=unreadable):
        dirs.sort()
        for sub in dirs:
            projects.plain(Path(directory)/sub)
        for name in sorted(files):
            path=projects.plain(Path(directory)/name)
            stamp.update(str(path.relative_to(root)).encode())
            stamp.update(digest(read(path)).encode())
    return stamp.hexdigest()


def encode(w,texts,stop,deadline):
    from local import hardware
    from worker import environment
    v=w.values
    root=v.get("aux_path","")
    device=v.get("aux_device","off")
    permitted={"CPU":v.get("cpu",True),"GPU":v.get("intel_gpu",False),"NPU":v.get("intel_npu",False)}
    control.admission(v)
    if not permitted.get(device) or not root:
        raise ValueError("Select an enabled auxiliary device and a trusted bundle")
    if hardware().get("ram_free_mib",0)<3072:
        raise ValueError("Insufficient free RAM for auxiliary inference")
    if fingerprint(root)!=v.get("aux_digest"):
        raise ValueError("Bundle changed. Reverify before use.")
    checks.checkpoint(stop,deadline)
    script=Path(__file__).with_name("embed.py")
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryFile(dir=d) as out:
        env=environment(Path(d),w.api.url)
        env.update({k:d for k in ("TMP","TEMP","USERPROFILE","HOME","APPDATA","LOCALAPPDATA")})
        env.update(OPENVINO_TELEMETRY_DISABLED="1",OMP_NUM_THREADS="2",OPENBLAS_NUM_THREADS="1")
        cmd=[sys.executable,"-I","-B","-S",str(script),root,device]
        code=run_tree(cmd,Path(d),env,json.dumps(texts),out,deadline,stop)
        if code or out.tell()>24<<20:
            raise ValueError("OpenVINO execution failed on "+device)
        out.seek(0)
        data=json.load(out)
    vectors=data.pop("vectors")
    if (data["device"] not in (device,device+".0") or len(vectors)!=len(texts)
            or any(len(vec)!=384 or not all(math.isfinite(x) for x in vec) for vec in vectors)):
        raise ValueError("Invalid encoder output or execution device")
    return vectors,data


def terms(text):
    words=re.findall(r"[a-z0-9]{2,}",re.sub(r"([a-z])([A-Z])",r"\1 \2",text).lower())
    return {word[:-1] if len(word)>4 and word.endswith("s") else word for word in words}-{
        "the","in","to","of","for","and","is","how","what","where","this","are","which","do","does"}


def eligible(name):
    return not (name.startswith(".") or name.lower() in SKIP or checks.blocked(name)
                or PRIVATE.search(name) or name.lower().endswith((".min.js",".min.css")))


def scan(root,limit,stop,deadline):
    chunks=[]
    total=files=entries=0
    for folder,dirs,names in os.walk(root):
        checks.checkpoint(stop,deadline)
        dirs[:]=sorted(d for d in dirs if eligible(d) and safe(Path(folder)/d))
        entries+=len(names)+len(dirs)
        if entries>10000:
            return chunks,True
        for name in sorted(names):
            if not eligible(name) or Path(name).suffix.lower() not in TYPES:
                continue
            checks.checkpoint(stop,deadline)
            rel=(Path(folder)/name).relative_to(root).as_posix()
            try:
                path=checks.source(root,rel,256<<10)
                with path.open("rb") as stream:
                    raw=stream.read((256<<10)+1)
                if len(raw)>256<<10 or b"\0" in raw or SECRET.search(raw):
                    continue
                lines=raw.decode("utf-8-sig").splitlines(keepends=True)
            except (ValueError,OSError):
                continue
            files+=1
            total+=len(raw)
            if files>limit or total>16<<20:
                return chunks,True
            version=digest(raw)
            for i in range(0,len(lines),20):
                body="".join(lines[i:i+20])
                if not body.strip() or len(body.encode())>6144:
                    continue
                if len(chunks)>=2048:
                    return chunks,True
                chunks.append((rel,i+1,min(i+20,len(lines)),body,digest(body.encode()),version))
    return chunks,False


def safe(path):
    try:
        projects.plain(path)
        return True
    except (OSError,ValueError):
        return False


def location(state,root):
    return state/("index-"+control.project_id(root)+".json")


def query(w,root,question,stop,deadline,*,rebuild=False):
    """Refresh on demand. A stale index can never supply an excerpt."""
    v=w.values
    if (root not in w.projects or w.directory({"cwd":str(root)})!=root or not w.tools
            or not v.get("indexes",{}).get(str(root)) or v.get("index_paused")
            or v.get("paused_inference") or v.get("performance")=="gaming" or not projects.available(root,v)):
        raise ValueError("Enable indexing for this active project first")
    with lease(w.state/"index.lock"):
        w.current()
        start=time.monotonic()
        path=location(w.state,root)
        chunks,partial=scan(root,v.get("index_files",256),stop,deadline)
        w.current()
        identity=[1,projects.identity(root),MODEL,VOCAB,v.get("aux_digest"),v.get("aux_device")]
        cap=v.get("index_mib",8)<<20
        old={}
        if not rebuild and path.exists() and path.stat().st_size<=cap:
            try:
                data=json.loads(read(path))
                if data["identity"]==identity:
                    old=data["vectors"]
            except (TypeError,KeyError,ValueError,RecursionError):
                pass
        vectors={}
        unique={c[4]:c[3] for c in chunks}
        info=dict(chunks=len(chunks),unique=len(unique),partial=partial,embedded=0,device="lexical")
        query_vector=None
        if v.get("aux_device","off")!="off" and unique:
            try:
                for key in unique:
                    if isinstance(old,dict) and key in old:
                        vec=array.array("f",base64.b64decode(old[key],validate=True))
                        if len(vec)==384 and all(math.isfinite(x) for x in vec):
                            vectors[key]=vec
                missing=[k for k in unique if k not in vectors]
                w.current()
                batch,execution=encode(w,[question]+[unique[k] for k in missing],stop,deadline)
                query_vector=batch[0]
                vectors.update({k:array.array("f",x) for k,x in zip(missing,batch[1:])})
                info.update(execution,embedded=len(missing))
            except (ValueError,KeyError,TypeError,RuntimeError) as exc:
                info["warning"]=str(exc)[:160]
                vectors={}
            except (TimeoutError,InterruptedError):
                raise
            except OSError:
                info["warning"]="Encoder unavailable"
                vectors={}
        checks.checkpoint(stop,deadline)
        w.current()
        packed=json.dumps(dict(identity=identity,files={c[0]:c[5] for c in chunks},
            vectors={k:base64.b64encode(x.tobytes()).decode() for k,x in vectors.items()}),
            separators=(",",":")).encode()
        if len(packed)>cap:
            raise ValueError("Index storage limit reached. Reduce the file limit.")
        if path.exists() and path.stat().st_size>32<<20:
            raise ValueError("Invalid index size")
        if read(path)!=packed:
            with control.lock(w.state):
                w.current()
                checks.checkpoint(stop,deadline)
                replace(path,packed)
        info["bytes"]=len(packed)
        q=terms(question)
        tokens=[terms(c[3]) for c in chunks]
        freq=collections.Counter(word for words in tokens for word in q&words)
        scored=[]
        for c,words in zip(chunks,tokens):
            rel,first,last,body,key,_=c
            lexical=sum(math.log((len(chunks)+1)/(freq[word]+1))+1 for word in words&q)
            lexical+=3*len(q&terms(rel))+2*len(q&terms(" ".join(re.findall(
                r"(?m)^\s*(?:class|def|function|fun|fn)\s+(\w+)",body))))
            if rel.lower().startswith("tests/") and not ({"test","tests","unittest"}&q):
                lexical*=0.75
            if len(q&words)>=2:
                lexical+=len(q&words)**1.5
            semantic=sum(a*b for a,b in zip(query_vector,vectors[key])) if query_vector else 0
            if lexical or semantic>0.25:
                scored.append((lexical,semantic,c))
        # Reciprocal rank fusion keeps a high cosine match competitive with
        # exact identifiers. Prefer distinct files over adjacent near-duplicates.
        lexical_order=sorted(scored,reverse=True)
        semantic_order=sorted(scored,key=lambda row:row[1],reverse=True)
        ranks=collections.defaultdict(float)
        for column,order in enumerate((lexical_order,semantic_order)):
            for position,row in enumerate(order):
                if row[column]>(0.25 if column else 0):
                    ranks[row[2][:2]]+=1/(6+position)
        hits=[]
        used=set()
        selected=set()
        ordered=sorted(scored,key=lambda row:ranks[row[2][:2]],reverse=True)
        for index,(_,similarity,c) in enumerate(ordered+ordered):
            rank=ranks[c[:2]]
            rel,first,last,body,key,version=c
            if key in used or index<len(ordered) and rel in selected:
                continue
            selected.add(rel)
            checks.checkpoint(stop,deadline)
            name=f"{rel}#L{first}-L{last}"
            if checks.bounded_files(root,[name])[name]!=body:
                raise ValueError("Source changed during retrieval")
            hits.append(dict(source=name,score=round(rank,3),similarity=round(similarity,3)))
            used.add(key)
            if len(hits)>=4:
                break
        w.current()
        info.update(seconds=round(time.monotonic()-start,3),hits=hits)
        return info
