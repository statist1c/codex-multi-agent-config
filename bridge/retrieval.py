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
    remaining=512<<20
    count=0
    for directory,dirs,files in os.walk(projects.plain(root/"lib"),onerror=unreadable):
        dirs.sort()
        for sub in dirs:
            projects.plain(Path(directory)/sub)
        for name in sorted(files):
            path=projects.plain(Path(directory)/name)
            info=path.stat()
            count+=1
            remaining-=info.st_size
            if count>10000 or remaining<0 or not path.is_file() or info.st_nlink!=1:
                raise ValueError("Unsafe or oversized runtime library")
            stamp.update(str(path.relative_to(root)).encode()+b"\0")
            stamp.update(digest(read(path)).encode())
    return stamp.hexdigest()


def encode(w,texts,stop,deadline):
    from local import hardware
    from worker import environment
    v=w.values
    root=v.get("aux_path","")
    device=v.get("aux_device","off")
    permitted={"CPU":v.get("cpu",True),"GPU":v.get("intel_gpu",False),"NPU":v.get("intel_npu",False)}
    if v.get("mode")=="cloud" or not permitted.get(device) or not root:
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
            if not eligible(name) or Path(name).suffix.lower() not in TYPES or len(name)>200:
                continue
            checks.checkpoint(stop,deadline)
            rel=(Path(folder)/name).relative_to(root).as_posix()
            if len(rel)>220 or "#" in rel or any(ord(c)<32 for c in rel):
                continue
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


def ranked(root,chunks,question,stop,deadline,evidence,query_vector=None,vectors=None,limit=4,metrics=None):
    q=terms(question)-{"file","source","code","project","repo","repository","identify","review","find","inspect","please","explain","return","task","using","with","from"}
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
    if metrics is not None and len(scored)>limit:
        metrics["incomplete_evidence"]=True
    hits=[]
    excerpts={}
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
        excerpts[name]=body
        hits.append(dict(source=name,score=round(rank,3),similarity=round(similarity,3)))
        used.add(key)
        if len(hits)>=limit:
            break
    if excerpts:
        validated=checks.bounded_files(root,list(excerpts),stop,deadline,metrics=metrics)
        if any(excerpts[name]!=text for name,text in validated.items()):
            raise ValueError("Source changed during retrieval")
        if metrics is not None:
            hits=[h for h in hits if h["source"] in validated]
            excerpts=validated
        elif excerpts!=validated:
            raise ValueError("Source changed during retrieval")
        if evidence is not None:
            evidence.update(excerpts)
    return hits


def discover(root,question,stop,deadline,metrics):
    """Ephemeral lexical search. No index, encoder, shell or persisted content."""
    chunks,cut=scan(root,256,stop,deadline)
    texts={}
    hits=ranked(root,chunks,question[:4096],stop,deadline,texts,limit=8,metrics=metrics)
    if not hits:
        raise ValueError("Missing evidence. No eligible source matched. Specify source_files.")
    metrics.update(discovered=True,indexed_chunks=len(chunks),partial_index=cut)
    return texts


def query(w,root,question,stop,deadline,*,rebuild=False,persist=True,evidence=None):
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
        if hasattr(stop,"stage"):
            stop.stage(f"Scanned {len(chunks)} sections")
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
                if hasattr(stop,"stage"):
                    stop.stage(f"Encoding {len(missing)} sections")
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
        if persist and read(path)!=packed:
            with control.lock(w.state):
                w.current()
                checks.checkpoint(stop,deadline)
                replace(path,packed)
        info["bytes"]=len(packed)
        hits=ranked(root,chunks,question,stop,deadline,evidence,query_vector,vectors)
        w.current()
        info.update(seconds=round(time.monotonic()-start,3),hits=hits)
        return info


def start_job(w,root,options,benchmark):
    """Run outside the GUI request so Activity can cancel the job."""
    import threading,uuid,outcomes,devices
    from runtime import worker_slot
    from storage import encode as serialize
    scoped=w.for_request(dict(cwd=str(root)))
    if not w.values.get("indexes",{}).get(str(root)) or w.values.get("index_paused"):
        raise ValueError("Enable indexing for the project first")
    question=options.get("query","")
    expected=options.get("expected","")
    if benchmark and (not isinstance(question,str) or not 1<=len(question.strip())<=512
                      or not isinstance(expected,str) or not 1<=len(expected)<=220):
        raise ValueError("Provide a short question and expected relative file")
    live=outcomes.Activity(w.state,threading.Event(),dict(
        delegation_id=uuid.uuid4().hex,project=scoped.project,category="index"))
    def run():
        try:
            with worker_slot(w.state,8,True),worker_slot(w.state,8,True,prefix="task"):
                scoped.current()
                deadline=time.monotonic()+240
                targets=[scoped.values.get("aux_device","off")]
                if benchmark:
                    targets=["off"]
                    if scoped.values.get("aux_path") and scoped.values.get("mode")!="cloud":
                        targets.extend(dev for dev,flag in (("CPU","cpu"),("GPU","intel_gpu"),("NPU","intel_npu"))
                                       if scoped.values.get(flag,control.DEFAULTS[flag]))
                samples=[]
                for device in targets:
                    scoped.values["aux_device"]=device
                    live.stage("Index · "+device)
                    result=query(scoped,root,question,live,deadline,rebuild=True,persist=not benchmark)
                    if benchmark:
                        hits=result.pop("hits")
                        hit=any(x["source"].rsplit("#L",1)[0]==expected for x in hits)
                        samples.append(dict(result,requested=device,correct=hit))
                    outcomes.notice(w.state,"Index fallback" if result.get("warning") else "Indexed",
                                    project=scoped.project,device=result["device"],
                                    seconds=result["seconds"],indexed_chunks=result["chunks"])
                if benchmark:
                    checks.checkpoint(live,deadline)
                    scoped.current()
                    hw=devices.report()
                    record=dict(at=int(time.time()),project=scoped.project,samples=samples,
                                model=MODEL,bundle=w.values.get("aux_digest"),
                                hardware={k:hw.get(k) for k in ("cpu","gpu","ram_mib","nvidia_driver")})
                    replace(w.state/"context-benchmark.json",serialize(record))
                live.stage("Finished · refresh results")
        except (InterruptedError,TimeoutError):
            live.stage("Index interrupted")
        except (ValueError,OSError,KeyError,TypeError):
            live.stage("Index failed · check permissions, capacity and settings")
        finally:
            live.close()
    with worker_slot(w.state,8,True):
        scoped.current()
    threading.Thread(target=run,daemon=True).start()
    return "Started. Keep the panel open. Monitor or cancel in Activity."


def install_bundle(state,revision,source):
    """Import an offline runtime only after a direct human trust decision."""
    import shutil
    from runtime import worker_slot
    from storage import encode as serialize
    control.validate({"aux_path":source},control.GLOBAL)
    values,current=control.load(state)
    if current!=revision or any(Path(source).is_relative_to(Path(e["path"])) for e in control.entries(values)):
        raise ValueError("Refresh and select a trusted bundle outside project roots")
    root=Path(source)
    if root.is_relative_to(state.parent) or state.parent.is_relative_to(root):
        raise ValueError("Choose an external offline bundle")
    stamp=fingerprint(source)
    target=state/"openvino"
    record=state/"openvino-owner.json"
    if target.exists() or record.exists() or target.is_relative_to(root):
        raise ValueError("Remove the existing managed copy first, or use an external folder")
    with worker_slot(state,8,True),lease(state/"auxiliary.lock"):
        with tempfile.TemporaryDirectory(dir=state) as d:
            stage=Path(d)/"openvino"
            stage.mkdir()
            for name in ("model.onnx","vocab.txt"):
                shutil.copyfile(root/name,stage/name,follow_symlinks=False)
            shutil.copytree(root/"lib",stage/"lib",symlinks=True)
            if fingerprint(str(stage))!=stamp:
                raise ValueError("Bundle changed during copy")
            stage.rename(target)
        replace(record,serialize(dict(digest=stamp)))
        control.save(state,revision,"settings",dict(aux_path=str(target),aux_device="off"))
    return "Offline components installed. Select a permitted device."


def remove_bundle(state,revision):
    from runtime import worker_slot
    with worker_slot(state,8,True),lease(state/"auxiliary.lock"):
        values,current=control.load(state)
        if current!=revision:
            raise ValueError("Refresh first")
        path=state/"openvino"
        record=state/"openvino-owner.json"
        stamp=json.loads(read(record) or b"{}").get("digest")
        if (not stamp or fingerprint(str(path))!=stamp or
                {p.name for p in path.iterdir()}!={"lib","model.onnx","vocab.txt"}):
            raise ValueError("Unowned or changed bundle. Preserve files for manual review.")
        if values.get("aux_path")==str(path):
            control.save(state,revision,"settings",dict(aux_path="",aux_device="off"))
        discard_verified_bundle(state,stamp)
    return "Removed the managed copy. External files are unchanged."


def discard_verified_bundle(state,stamp):
    """Caller owns the exclusive worker slots and has explicit removal consent."""
    path=state/"openvino"
    record=state/"openvino-owner.json"
    if (not stamp or fingerprint(str(path))!=stamp or
            {p.name for p in path.iterdir()}!={"lib","model.onnx","vocab.txt"}):
        raise ValueError("Changed optional component. Preserve files for manual review.")
    for file in ("model.onnx","vocab.txt"):
        projects.plain(path/file).unlink()
    for directory,dirs,files in os.walk(path/"lib",topdown=False):
        for file in files:
            projects.plain(Path(directory)/file).unlink()
        projects.plain(Path(directory)).rmdir()
    path.rmdir()
    replace(record,None)
