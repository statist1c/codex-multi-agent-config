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
        "missing_cloud","missing_local","missing_cached","unclassified","local_ms")
PREFIX="mcp__ollama_bridge__"


def register(tools,tool):
    fields={k:dict(type="string",maxLength=256) for k in ("session","turn","tool","tool_id")}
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
    uid=event.get("tool_id")
    if not name.startswith(PREFIX) or not uid:
        return
    name=name[len(PREFIX):]
    if name not in ("inspect_workspace","local_read","delegate_ollama_agent","record_local_outcome"):
        return
    seen=row.setdefault("seen",[])
    tag=key(uid)
    if tag in seen:
        return
    if len(seen)>=256:
        row["incomplete"]=True
        return
    seen.append(tag)
    response=event.get("response") or {}
    if isinstance(response,str):
        response=json.loads(response)
    if not isinstance(response,dict):
        row["unclassified"]+=1
        return
    data=response.get("structuredContent") or response.get("structured_content")
    if data is None and "content" not in response:
        data=response
    if data is None and response.get("content"):
        try:
            data=json.loads(response["content"][0]["text"])
        except (TypeError,KeyError,ValueError,IndexError):
            data=None
    if not isinstance(data,dict):
        row["unclassified"]+=1
    elif name=="record_local_outcome":
        if data.get("recorded") is True and data.get("outcome") in ("accepted","corrected","rejected","escalated"):
            label=data["outcome"]
            row[label]=row.get(label,0)+1
    elif "delegation_id" in data and isinstance(data.get("metrics"),dict):
        metrics=data["metrics"]
        row["calls"]+=1
        row["retries"]=row.get("retries",0)+(number(metrics.get("retries")) or 0)
        status=data.get("status")
        group=("success" if status in ("success","verified") else "cancelled" if status=="cancelled"
               else "failed" if status in ("timeout","failed") else "other")
        row[group]+=1
        sec=metrics.get("seconds")
        if type(sec) in (float,int) and 0<=sec<=86400:
            row["local_ms"]+=round(sec*1000)
        else:
            row["missing_time"]=True
        incoming,outgoing=number(metrics.get("input_tokens")),number(metrics.get("output_tokens"))
        if incoming is None or outgoing is None:
            row["missing_local"]+=1
        row["local_in"]+=incoming or 0
        row["local_out"]+=outgoing or 0
    elif name!="delegate_ollama_agent" and "error" not in data:
        row["exact"]+=1
    else:
        row["unclassified"]+=1


def summarize(row):
    r={k:v for k,v in row.items() if k not in ("seen","start","pending")}
    r["uncached"]=(r["in_tokens"]-r["cached"] if r["completed"] and not r["missing_cached"]
                   and not r["missing_cloud"] and r["in_tokens"]>=r["cached"] else None)
    total=r["local_in"]+r["local_out"]
    both=total+r["in_tokens"]+r["out_tokens"]
    missing=(r["missing_cloud"] or r["missing_local"] or r["unclassified"] or r.get("incomplete")
             or not r["completed"] or r["requests"]!=r["completed"])
    r["token_share"]=round(100*total/both,1) if both and not missing else None
    ms=r.get("elapsed")
    r["time_share"]=(round(100*r["local_ms"]/ms,1) if ms and not r.get("missing_time")
                     and not r["unclassified"] and r["local_ms"]<=ms and r["calls"]<=1 else None)
    return r


def record(state,event,now=None):
    if not event.get("session") or not event.get("turn") or event.get("event") not in EVENTS:
        return {}
    values,_=control.load(state)
    if not values.get("turn_reports",True):
        return {}
    now=int(time.time()*1000) if now is None else now
    name=event["event"]
    tid=key(event["session"],event["turn"])
    with closing(database(state)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, at INTEGER, data TEXT)")
        db.execute("BEGIN IMMEDIATE")
        old=db.execute("SELECT data FROM reports WHERE id=?",(tid,)).fetchone()
        row=json.loads(old[0]) if old else dict.fromkeys((*COUNTS,"retries","escalated"),0)
        if row.get("done"):
            return {}
        if name=="UserPromptSubmit":
            row.setdefault("start",now)
        elif name=="PreModelRequest":
            row["requests"]+=1
        elif name=="PostModelRequest":
            row["completed"]+=1
            usage=event.get("usage")
            if not isinstance(usage,dict):
                usage={}
            for dest,field in (("in_tokens","input_tokens"),("out_tokens","output_tokens"),("cached","cached_input_tokens")):
                v=number(usage.get(field))
                if v is None:
                    row["missing_cached" if dest=="cached" else "missing_cloud"]+=1
                row[dest]+=v or 0
        elif name=="PostToolUse":
            tool_event(row,event)
        else:
            row.update(done=True,interrupted=name=="Interrupt",elapsed=max(0,now-row["start"]) if "start" in row else None)
            row.pop("seen",None)
        db.execute("INSERT OR REPLACE INTO reports VALUES(?,?,?)",(tid,now,json.dumps(row)))
        if not old:
            db.execute("DELETE FROM reports WHERE id IN (SELECT id FROM reports ORDER BY at DESC LIMIT -1 OFFSET 150)")
    if row.get("done") and values.get("turn_notice",True):
        s=summarize(row)
        share="unavailable" if s["token_share"] is None else str(s["token_share"])+"%"
        return {"systemMessage":f'Accelerator · {s["calls"]} local calls ({s["success"]} successful, {s["failed"]} failed, {s["cancelled"]} cancelled) · {s["exact"]} exact · {max(s["requests"],s["completed"])} host requests · local token share {share}'}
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
