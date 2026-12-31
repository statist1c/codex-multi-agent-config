"""Numeric task reports. Only this plugin's matched tool results reach this hook."""
import hashlib
import json
import sqlite3
import time
from contextlib import closing

import control

NAME="accelerator_turn_event"
EVENTS=("UserPromptSubmit","PreModelRequest","PostModelRequest","PostToolUse","Stop","Interrupt")
COUNTS=("calls","success","failed","cancelled","other","accepted","rejected","corrected","exact",
        "requests","completed","in_tokens","cached","out_tokens","local_in","local_out",
        "missing_cloud","missing_local","missing_cached","unclassified","local_ms",
        "inference_started","no_inference","completed_inference","failed_inference","input_rejected",
        "partial","exact_incomplete","exact_failed")
PREFIX="mcp__ollama_bridge__"


def register(tools,tool):
    fields={k:dict(type="string",maxLength=256) for k in ("session","turn","tool","tool_id","request_id")}
    fields.update(event=dict(type="string",enum=list(EVENTS)),usage={},response={})
    entry=tool(NAME,"Only for reviewed Codex lifecycle hooks.",fields,["event","session","turn"])
    entry["_meta"]={"ui":{"visibility":["app"]}}
    tools[NAME]=entry


def database(state):
    path=state/"turns.sqlite3"
    for suffix in ("","-journal","-wal","-shm"):
        file=state/(path.name+suffix)
        if file.is_symlink() or file.resolve()!=file or file.exists() and file.stat().st_nlink!=1:
            raise ValueError("Unsafe report storage")
    return sqlite3.connect(path,timeout=.12)


def key(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def number(v):
    return v if type(v) is int and 0<=v<=10**12 else None


def tool_event(row,event):
    name=event.get("tool","")
    if not name.startswith(PREFIX):
        return
    name=name[len(PREFIX):]
    if name not in ("inspect_workspace","local_read","delegate_ollama_agent","record_local_outcome"):
        return
    uid=event.get("tool_id")
    if not uid:
        row["incomplete"]=True
        return
    seen=row.setdefault("seen",[])
    tag=key(uid)
    if tag in seen:
        return
    if len(seen)>=512:
        row["incomplete"]=True
        return
    seen.append(tag)
    try:
        response=event.get("response")
        if isinstance(response,str):
            response=json.loads(response)
        if not isinstance(response,dict):
            raise ValueError()
        data=response.get("structuredContent") or response.get("structured_content")
        if data is None:
            data=json.loads(response["content"][0]["text"]) if response.get("content") else response
        if not isinstance(data,dict) or not data:
            raise ValueError()
    except (TypeError,KeyError,ValueError,IndexError):
        row["unclassified"]+=1
        return
    if name=="record_local_outcome":
        label=data.get("outcome")
        if data.get("recorded") is True and label in ("accepted","corrected","rejected","escalated"):
            row[label]=row.get(label,0)+1
        return
    delegation=data.get("delegation_id")
    if delegation:
        # A client can issue a different hook tool ID for the same worker result.
        marker=key("delegation",delegation)
        if marker in seen:
            return
        seen.append(marker)
    status=data.get("status")
    error=response.get("isError") is True or response.get("is_error") is True or "error" in data
    metrics=data.get("metrics")
    if not isinstance(metrics,dict):
        metrics={}
    deterministic=(name=="inspect_workspace" or metrics.get("route")=="deterministic" or
                   not delegation and name=="local_read" and bool(data.keys() & {
                       "hits","lines","count","equal","passed","trusted","items","chunks","matches","evidence"}))
    if deterministic:
        row["deterministic"]=row.get("deterministic",0)+1
    if not delegation and not status and not error and data.get("passed") is not False:
        if deterministic:
            row["exact"]+=1
            if data.get("incomplete") or data.get("truncated") or data.get("partial"):
                row["exact_incomplete"]=row.get("exact_incomplete",0)+1
        else:
            row["unclassified"]+=1
        return
    groups={"success":"success","verified":"success","failed":"failed","cancelled":"cancelled",
            "rejected":"denied","timeout":"timeout","partial":"partial","needs_review":"other","escalate":"other"}
    group=groups.get(status) if isinstance(status,str) else None
    if not group:
        group="failed" if status is None and (error or data.get("passed") is False) else "unclassified"
    if group=="success" and error:
        group="unclassified"
    started=False if deterministic else metrics.get("inference_started")
    if group in ("denied","failed") and metrics.get("input_rejected") is True and started is False:
        group="input_rejected"
    if deterministic and group=="failed":
        group="exact_failed"
    row[group]=row.get(group,0)+1
    row["calls"]+=1
    if started is True:
        row["inference_started"]=row.get("inference_started",0)+1
        if group=="success" and delegation and metrics.get("report_produced") is not False and not any(metrics.get(k) for k in (
                "cache_hit","incomplete_evidence","report_truncated","withheld","check_unavailable")):
            row["completed_inference"]=row.get("completed_inference",0)+1
        elif group=="failed":
            row["failed_inference"]=row.get("failed_inference",0)+1
    elif started is False:
        row["no_inference"]=row.get("no_inference",0)+1
    row["retries"]=row.get("retries",0)+(number(metrics.get("retries")) or 0)
    sec=metrics.get("seconds")
    if type(sec) in (float,int) and 0<=sec<=86400:
        row["local_ms"]+=round(sec*1000)
    else:
        row["missing_time"]=True
    if started is False:
        return
    incoming,outgoing=number(metrics.get("input_tokens")),number(metrics.get("output_tokens"))
    cached=number(metrics.get("cached_input_tokens"))
    if cached is None or incoming is None or cached>incoming:
        row["missing_local_cache"]=True
    else:
        row["local_cached"]=row.get("local_cached",0)+cached
    if incoming is None or outgoing is None:
        row["missing_local"]+=1
        if incoming is None:
            row["missing_local_in"]=True
        if outgoing is None:
            row["missing_local_out"]=True
    row["local_in"]+=incoming or 0
    row["local_out"]+=outgoing or 0


def capture_error(state,meta,name,result):
    """Some hosts skip PostToolUse on MCP errors. Only update a matching open hook row."""
    if not isinstance(meta,dict) or not (state/"turns.sqlite3").is_file():
        return
    info=meta.get("x-codex-turn-metadata",{})
    if isinstance(info,str):
        info=json.loads(info)
    if not isinstance(info,dict):
        return
    if info.get("turn_id") and meta.get("turnId") and info["turn_id"]!=meta["turnId"]:
        return
    turn=info.get("turn_id") or meta.get("turnId")
    call=meta.get("callId")
    ids=(meta.get("threadId"),info.get("thread_id"),meta.get("sessionId"),info.get("session_id"))
    valid=lambda s:isinstance(s,str) and 0<len(s)<=256
    if not valid(turn) or not valid(call):
        return
    candidates={key(s,turn) for s in ids if valid(s)}
    if candidates:
        record(state,dict(event="PostToolUse",turn=turn,tool=PREFIX+name,tool_id=call,
                          response=result),existing=candidates)


def summarize(row):
    r={k:v for k,v in row.items() if k not in ("seen","model_seen","start","pending")}
    paired=bool(not r.get("model_incomplete") and r["completed"] and r["completed"]==r["requests"] and not r.get("unpaired"))
    r["primary_requests"]=r["requests"] if paired else None
    # Old rows only have aggregate missing flags. Never infer which field was absent.
    cloud_legacy=r["missing_cloud"] and not (r.get("missing_in_tokens") or r.get("missing_out_tokens"))
    local_legacy=r["missing_local"] and not (r.get("missing_local_in") or r.get("missing_local_out"))
    for field in ("in_tokens","out_tokens","cached"):
        if not paired or r.get("missing_"+field) or (field!="cached" and cloud_legacy):
            r[field]=None
    if r.get("invalid_cache") or (r["cached"] is not None and r["in_tokens"] is not None and r["cached"]>r["in_tokens"]):
        r["cached"]=None
    r["uncached"]=r["in_tokens"]-r["cached"] if None not in (r["in_tokens"],r["cached"]) else None
    # Retain observed subtotals for diagnostics while hiding incomplete totals.
    for field in ("local_in","local_out"):
        missing=local_legacy or r.get("missing_"+field) or r["unclassified"] or r.get("incomplete")
        r["total_"+field]=None if missing else r[field]
    if r.get("missing_local_cache") or r["total_local_in"] is None:
        r["local_cached"]=None
    r["token_share"]=r["cloud_adjusted_share"]=r["uncached_share"]=None
    if None not in (r["total_local_in"],r["total_local_out"],r["in_tokens"],r["out_tokens"]):
        local=r["local_in"]+r["local_out"]
        def share(part,cloud):
            return round(100*part/(part+cloud),1) if part+cloud else None
        r["token_share"]=share(local,r["in_tokens"]+r["out_tokens"])
        if r["uncached"] is not None:
            cloud=r["uncached"]+r["out_tokens"]
            r["cloud_adjusted_share"]=share(local,cloud)
            cached=r.get("local_cached")
            if cached is not None and 0<=cached<=r["local_in"]:
                r["uncached_share"]=share(local-cached,cloud)
    ms=r.get("elapsed")
    r["time_share"]=(round(100*r["local_ms"]/ms,1) if ms and not r.get("missing_time")
                     and not r["unclassified"] and not r.get("incomplete") and r["local_ms"]<=ms and r["calls"]<=1 else None)
    return r


def reduction(before,after):
    """Signed percent decrease for one explicitly matched metric."""
    if not number(before) or number(after) is None:
        return None
    return 100*(before-after)/before


def completion(complete,change=None):
    if change is None:
        label="Savings not yet measurable"
    elif not change:
        label="Unchanged uncached cloud input"
    else:
        amount=f"{abs(change):.1f}".removesuffix(".0") if abs(change)>=.1 else "<0.1"
        label=amount+"% "+("less" if change>0 else "more")+" uncached cloud input"
    if complete:
        label+=f" · {complete} local task"+("s" if complete!=1 else "")+" completed"
    return "Accelerator: "+label+"."


def notice(s):
    """Hooks lack a workload match. Only offline comparisons supply a change."""
    prefix="Accelerator: "
    complete=s.get("completed_inference",0)
    known=not (s["unclassified"] or s.get("incomplete") or s.get("interrupted") or s.get("elapsed") is None)
    if known and not s["exact"] and not s.get("other"):
        if not s["calls"]:
            return prefix+"No local acceleration used."
        if s["calls"]==s.get("input_rejected",0):
            return prefix+"Input rejected. No local inference."
        if s["calls"]==s.get("denied",0)==s.get("no_inference"):
            return prefix+"Access denied. No local inference."
    parts=[]
    if complete:
        parts.append(f"{complete} local task"+("s" if complete!=1 else "")+" completed")
    for n,label in ((s.get("input_rejected",0)+s.get("denied",0),"rejected"),
                    (s.get("failed",0)+s.get("exact_failed",0),"failed"),
                    (s.get("timeout"),"timed out"),(s.get("cancelled"),"cancelled"),
                    (s.get("partial",0)+s.get("exact_incomplete",0),"partial"),(s.get("other"),"need review")):
        if n:
            parts.append(f"{n} {label}")
    if not known:
        parts.append("incomplete observations")
    if s["exact"] and not s["calls"] and not parts:
        parts.append("local checks only")
    share=s.get("uncached_share")
    label="uncached local share"
    if share is None:
        share=s.get("token_share")
        label="local token share"
    if known and share is not None and s.get("inference_started"):
        parts.extend((f"{share:g}% {label}","savings unknown"))
    elif not parts:
        parts.append("Savings not yet measurable")
    return prefix+" · ".join(parts)+"."


def record(state,event,now=None,*,existing=None):
    if (existing is None and not event.get("session")) or not event.get("turn") or event.get("event") not in EVENTS:
        return {}
    values,_=control.load(state)
    if not values.get("turn_reports",True):
        return {}
    now=int(time.time()*1000) if now is None else now
    name=event["event"]
    tid=key(event["session"],event["turn"]) if existing is None else None
    with closing(database(state)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, at INTEGER, data TEXT)")
        db.execute("BEGIN IMMEDIATE")
        if existing is not None:
            # Never guess from recency, activity or a single running worker.
            matches=[k for k in existing if db.execute("SELECT 1 FROM reports WHERE id=?",(k,)).fetchone()]
            if len(matches)!=1:
                return {}
            tid=matches[0]
        old=db.execute("SELECT data FROM reports WHERE id=?",(tid,)).fetchone()
        row=json.loads(old[0]) if old else dict.fromkeys((*COUNTS,"retries","escalated","timeout","denied",
                                                        "deterministic","local_cached"),0)
        if row.get("done"):
            return {}
        if name in ("PreModelRequest","PostModelRequest"):
            usage=event.get("usage")
            uid=event.get("request_id",usage.get("request_id") if isinstance(usage,dict) else None)
            if (isinstance(uid,str) and uid.strip() and len(uid)<=256) or type(uid) is int:
                # A session or turn ID cannot identify individual model requests.
                seen=row.setdefault("model_seen",{})
                tag=key(name,uid)
                signature=key(*(usage.get(k) for k in ("input_tokens","cached_input_tokens","output_tokens"))) if isinstance(usage,dict) else "-"
                if tag in seen:
                    if seen[tag]==signature:
                        return {}
                    row["model_incomplete"]=True
                elif len(seen)>=512:
                    row["model_incomplete"]=True
                else:
                    seen[tag]=signature
                if name=="PreModelRequest":
                    row["pending"]=key(uid)
                elif row.get("pending") and row["pending"]!=key(uid):
                    row["model_incomplete"]=True
        if name=="UserPromptSubmit":
            row.setdefault("start",now)
        elif name=="PreModelRequest":
            if row["requests"]!=row["completed"]:
                row["unpaired"]=True
            row["requests"]+=1
        elif name=="PostModelRequest":
            if row["requests"]!=row["completed"]+1:
                row["unpaired"]=True
            row.pop("pending",None)
            row["completed"]+=1
            usage=event.get("usage")
            if not isinstance(usage,dict):
                usage={}
            incoming,cached=number(usage.get("input_tokens")),number(usage.get("cached_input_tokens"))
            if incoming is not None and cached is not None and cached>incoming:
                row["invalid_cache"]=True
            for dest,field in (("in_tokens","input_tokens"),("out_tokens","output_tokens"),("cached","cached_input_tokens")):
                v=number(usage.get(field))
                if v is None:
                    if dest!="cached":
                        row["missing_"+dest]=True
                    row["missing_cached" if dest=="cached" else "missing_cloud"]+=1
                row[dest]+=v or 0
        elif name=="PostToolUse":
            tool_event(row,event)
        else:
            row.update(done=True,interrupted=name=="Interrupt",elapsed=max(0,now-row["start"]) if "start" in row else None)
            row.pop("seen",None)
            row.pop("model_seen",None)
        db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)",(tid,now,json.dumps(row)))
        if not old:
            db.execute("DELETE FROM reports WHERE id IN (SELECT id FROM reports ORDER BY at DESC LIMIT -1 OFFSET 150)")
    if row.get("done") and values.get("turn_notice",True):
        return {"systemMessage":notice(summarize(row))}
    return {}


def recent(state):
    if not (state/"turns.sqlite3").is_file():
        return []
    try:
        with closing(database(state)) as db:
            rows=db.execute("SELECT at,data FROM reports ORDER BY at DESC LIMIT 150")
            return [dict(at=at,**summarize(r)) for at,data in rows if (r:=json.loads(data)).get("done")]
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        return []
