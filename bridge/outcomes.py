"""Anonymous outcome events and bounded, advisory routing. No prompt or path columns."""
from collections import Counter
import json
import re
import sqlite3
import time
import uuid

SESSION = uuid.uuid4().hex
KINDS = ("success", "verified", "needs_review", "failed", "partial", "timeout", "cancelled", "escalate")
REASONS = ["unknown", "empty", "incorrect", "invented_command", "unsupported_api", "invalid_reference",
           "implementation", "verification", "incomplete", "context", "timeout", "evidence", "security",
           "excessive_correction", "other"]


def migrate(db):
    # Additive only. Older bridges can still read every historical row.
    db.execute("CREATE TABLE IF NOT EXISTS events (at INTEGER, kind TEXT, data TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS cla_task ON events(json_extract(data,'$.delegation_id'),kind)")
    db.execute("CREATE TABLE IF NOT EXISTS cla_meta (key TEXT PRIMARY KEY, value INTEGER)")
    db.execute("INSERT OR IGNORE INTO cla_meta VALUES ('schema',2)")
    if db.execute("SELECT value FROM cla_meta WHERE key='schema'").fetchone() != (2,):
        raise ValueError("Incompatible statistics database")
    db.commit()


def feedback(state, project, delegation_id, outcome, reason="unknown"):
    if (outcome not in ("accepted", "rejected", "corrected", "escalated") or reason not in REASONS
            or not re.fullmatch("[0-9a-f]{32}", delegation_id)):
        raise ValueError("Invalid feedback")
    kind = "cloud_escalation" if outcome == "escalated" else "feedback"
    db = sqlite3.connect(state/"statistics.sqlite3", timeout=3)
    try:
        migrate(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            rows = dict(db.execute("SELECT kind, data FROM events WHERE json_extract(data,'$.delegation_id')=?",
                                   (delegation_id,)))
            item = next((json.loads(rows[k]) for k in KINDS if k in rows), None)
            if not project or not item or item.get("project") != project:
                raise ValueError("No matching delegation in this project")
            if kind in rows:
                return {"recorded": False, "existing": json.loads(rows[kind])["outcome"]}
            if outcome in ("accepted", "corrected") and not item.get("report_produced"):
                raise ValueError("No report to accept")
            data = dict(delegation_id=delegation_id, project=project, outcome=outcome, reason=reason,
                        session_id=item.get("session_id"))
            db.execute("INSERT INTO events VALUES(?,?,?)", (int(time.time()),kind,json.dumps(data)))
        notice(state,outcome,**data)
        return {"recorded": True}
    finally:
        db.close()


def reset(state):
    db = sqlite3.connect(state/"statistics.sqlite3")
    try:
        migrate(db)
        with db:
            db.execute("INSERT OR REPLACE INTO cla_meta SELECT 'routing',coalesce(max(rowid),0) FROM events")
    finally:
        db.close()


def summarize(db):
    marks = ",".join("?" for _ in KINDS)
    row = db.execute(f"""SELECT count(*),sum(json_extract(data,'$.cached_input_tokens')),
        sum(json_extract(data,'$.input_tokens') IS NULL OR json_extract(data,'$.output_tokens') IS NULL),
        sum(json_extract(data,'$.report_produced')), round(avg(json_extract(data,'$.verification_seconds')),3),
        round(avg(json_extract(data,'$.retry_seconds')),3), round(avg(json_extract(data,'$.coordination_seconds')),3),
        round(avg(CASE WHEN json_extract(data,'$.warm')=1 THEN json_extract(data,'$.seconds') END),3),
        round(avg(CASE WHEN json_extract(data,'$.warm')=0 THEN json_extract(data,'$.seconds') END),3)
        FROM events WHERE kind IN ({marks})""", KINDS).fetchone()
    summary = dict(zip(("attempts","cached_input_tokens","missing_usage","reports","mean_verification_s",
                        "mean_retry_s","mean_coordination_s","warm_seconds","cold_seconds"),row))
    decisions = Counter()
    for kind, n in db.execute(f"""SELECT coalesce(json_extract(f.data,'$.outcome'),'unknown'),count(*)
        FROM events e LEFT JOIN events f ON f.kind='feedback'
        AND json_extract(e.data,'$.delegation_id')=json_extract(f.data,'$.delegation_id')
        WHERE e.kind IN ({marks}) GROUP BY 1""", KINDS):
        decisions[kind] = n
    summary["review"] = dict(decisions)
    summary["correlated"] = db.execute("""SELECT count(*) FROM events WHERE kind='cloud_escalation'
        AND json_extract(data,'$.delegation_id') IS NOT NULL""").fetchone()[0]
    return summary


def recommend(worker, category, complexity, context, reasoning, override="auto"):
    from local import hardware
    answer = lambda route, why, n=0: dict(recommendation=route, basis=why, samples=n,
                                          context=context, reasoning=reasoning)
    if worker.values.get("mode")=="cloud" and (complexity!="exact" or not worker.tools):
        return answer("primary","Cloud Only")
    if complexity == "critical":
        return answer("primary","Sensitive or complex task")
    if complexity == "exact" and worker.tools:
        return answer("deterministic","Exact processing is available")
    if worker.values.get("paused_inference") or worker.values.get("performance")=="gaming":
        return answer("primary","Inference paused")
    if override == "primary" or worker.values.get("mode") == "hybrid" and override == "auto":
        return answer("primary","Explicit preference or cloud-first policy")
    if (worker.state / "paused").exists():
        return answer("primary","Manual pause")
    try:
        ids = {}
        worker.api.models(identities=ids)
        if worker.model not in ids:
            return answer("primary","Local model unavailable or lacks version identity")
        snapshot = hardware()
        resident=worker.api.residency(worker.model) if worker.values.get("mode")=="auto" else {}
        if resident.get("resident") and worker.values.get("automatic_hardware",True) and (
                resident.get("cpu_offload") and worker.values.get("gpu",True)):
            return answer("primary","CPU offload detected. Check model and GPU capacity first.")
        if snapshot.get("ram_free_mib",4096) < 2048 or (worker.values.get("gpu",True) and not worker.values.get("cpu",True) and
                snapshot.get("vram_free_mib",2048) < 768 and not worker.api.residency(worker.model)["resident"]):
            return answer("primary","Memory pressure")
    except (ValueError, KeyError, OSError):
        if worker.values.get("auto_start"):
            return answer("local","Start on demand configured. Verify health at dispatch.")
        return answer("primary","Local service unavailable")
    if override == "local":
        return answer("local","Manual preference, subject to normal checks")
    db = sqlite3.connect(worker.state/"statistics.sqlite3")
    try:
        migrate(db)
        marks = ",".join("?" for _ in KINDS)
        rows = db.execute(f"""SELECT e.kind,e.data,json_extract(f.data,'$.outcome'),json_extract(f.data,'$.reason')
            FROM events e LEFT JOIN events f ON f.kind='feedback'
            AND json_extract(e.data,'$.delegation_id')=json_extract(f.data,'$.delegation_id')
            WHERE e.kind IN ({marks}) AND e.rowid > coalesce((SELECT value FROM cla_meta WHERE key='routing'),0)
            AND e.at > ? AND json_extract(e.data,'$.project')=? AND json_extract(e.data,'$.category')=?
            AND json_extract(e.data,'$.model_digest')=? AND json_extract(e.data,'$.context')=?
            AND json_extract(e.data,'$.reasoning')=? ORDER BY e.rowid DESC LIMIT 24""",
            (*KINDS, int(time.time())-7*86400,worker.project,category,ids[worker.model],context,reasoning)).fetchall()
    finally:
        db.close()
    # Explicit quality reviews and completed verification only. Availability,
    # approval, missing feedback and elapsed time are not correctness labels.
    judged=[]
    for status,raw,decision,reason in rows:
        item=json.loads(raw)
        if (status in ("timeout","failed","cancelled","partial") or item.get("check_unavailable")
                or item.get("incomplete_evidence") or item.get("inference_started") is False):
            continue
        if reason in ("timeout","security","context","evidence"):
            continue
        if decision in ("corrected","rejected"):
            judged.append(False)
        elif decision=="accepted":
            judged.append(True)
        elif isinstance(item.get("verified"),bool):
            judged.append(item["verified"])
    n=len(judged)
    if n>=6 and judged.count(False)/n>=.4:
        return answer("primary","Repeated reviewed or verified errors in recent matching work",n)
    return answer("local","Routine work. Verify the result.",n)


# The activity view spans stdio processes. Only non-content fields go into the timeline.
SAFE = {"project","category","model","context","reasoning","device","loaded_context","preload_ms",
        "delegation_id","input_tokens","output_tokens","cached_input_tokens","verified","seconds",
        "inference_started","failure_kind","skipped_sources","input_rejected","denied",
        "outcome","route","aux_device","retrieval_s","indexed_chunks","tokens_per_second","operation","recommendation","partial_publication","generation_wall_seconds"}


def connect(state):
    from contextlib import closing
    target=state/"activity.sqlite3"
    if target.resolve()!=target or target.exists() and target.stat().st_nlink!=1:
        raise ValueError("Invalid activity database")
    db=sqlite3.connect(target,timeout=2)
    db.execute("CREATE TABLE IF NOT EXISTS active(id TEXT PRIMARY KEY,started REAL,stage TEXT,data TEXT,cancel INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS recent(at REAL,kind TEXT,data TEXT)")
    return closing(db)


def notice(state,kind,**data):
    try:
        with connect(state) as db,db:
            db.execute("INSERT INTO recent VALUES(?,?,?)",(time.time(),kind,json.dumps(
                {k:v for k,v in data.items() if k in SAFE})))
            db.execute("DELETE FROM recent WHERE rowid <= (SELECT max(rowid)-120 FROM recent)")
    except (OSError,ValueError,sqlite3.Error):
        pass


def timeline(state):
    result=[]
    with connect(state) as db:
        with db:
            db.execute("DELETE FROM active WHERE started<?",(time.time()-3700,))
        for key,start,stage,data,cancel in db.execute("SELECT * FROM active ORDER BY started LIMIT 16"):
            result.append(dict(json.loads(data),delegation_id=key,started=start,stage=stage,cancelling=bool(cancel)))
        recent=[dict(json.loads(data),at=at,kind=kind) for at,kind,data in db.execute(
            "SELECT at,kind,data FROM recent ORDER BY rowid DESC LIMIT 100")]
    return dict(active=result,recent=recent)


def cancel_task(state,key):
    with connect(state) as db,db:
        if not db.execute("UPDATE active SET cancel=1 WHERE id=?",(key,)).rowcount:
            raise ValueError("Task already finished")
    return "Cancellation requested"


class Activity:
    """Cooperative cancellation, including when a second panel runs in another process."""
    def __init__(self,state,stop,metrics):
        self.state,self.stop,self.data=state,stop,metrics
        self.key=metrics["delegation_id"]
        self.check_at=0
        self.started=time.time()

    def stage(self,stage):
        with connect(self.state) as db,db:
            db.execute("""INSERT INTO active VALUES(?,?,?,?,0) ON CONFLICT(id) DO UPDATE
                SET stage=excluded.stage,data=excluded.data""",
                (self.key,self.started,stage,json.dumps({k:v for k,v in self.data.items() if k in SAFE})))
        notice(self.state,stage,**self.data)

    def is_set(self):
        if time.monotonic()>=self.check_at:
            self.check_at=time.monotonic()+.2
            with connect(self.state) as db:
                if db.execute("SELECT cancel FROM active WHERE id=?",(self.key,)).fetchone()==(1,):
                    self.stop.set()
        return self.stop.is_set()

    def close(self):
        with connect(self.state) as db,db:
            db.execute("DELETE FROM active WHERE id=?",(self.key,))


def sizing(worker,category,context=None,effort=None,minimum=0):
    code=category in ("coding","android","tests","mgu","python")
    budget=context or min(worker.context,max(minimum,16384 if code else 8192))
    effort=effort or (worker.reasoning if worker.reasoning!="auto" else "medium" if code else "low")
    return budget,effort


def guidance(worker,category="general",complexity="routine",context=None,effort=None,override="auto"):
    """Bounded advice, never grants or mutates preferences."""
    budget,effort=sizing(worker,category,context,effort)
    route=recommend(worker,category,complexity,budget,effort,override)
    if route["recommendation"]=="local":
        from control import admission
        try:
            admission(worker.values)
        except ValueError as exc:
            route.update(recommendation="primary",basis=str(exc))
    return dict(route,model=worker.model,tools=worker.tools,corrections=min(worker.corrections,1),
                keep_alive=worker.keep_alive,device="Ollama · verify residency")


def efficiency(db):
    result={}
    for field in ("model","device","route"):
        result["by_"+field]=dict(db.execute(f"""SELECT json_extract(data,'$.{field}'), count(*)
            FROM events WHERE kind IN ({','.join('?' for _ in KINDS)})
            AND json_extract(data,'$.{field}') IS NOT NULL GROUP BY 1 LIMIT 40""",KINDS))
    return result
