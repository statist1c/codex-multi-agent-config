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
    if worker.values.get("mode")=="cloud" and complexity!="exact":
        return answer("primary","Cloud Only")
    if complexity == "critical":
        return answer("primary","Sensitive or complex task")
    if complexity == "exact" and worker.tools:
        return answer("deterministic","Exact processing is available")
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
        if snapshot.get("ram_free_mib",4096) < 2048 or (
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
        rows = db.execute(f"""SELECT e.kind,e.data,json_extract(f.data,'$.outcome'),c.kind
            FROM events e LEFT JOIN events f ON f.kind='feedback'
            AND json_extract(e.data,'$.delegation_id')=json_extract(f.data,'$.delegation_id')
            LEFT JOIN events c ON c.kind='cloud_escalation'
            AND json_extract(e.data,'$.delegation_id')=json_extract(c.data,'$.delegation_id')
            WHERE e.kind IN ({marks}) AND e.rowid > coalesce((SELECT value FROM cla_meta WHERE key='routing'),0)
            AND e.at > ? AND json_extract(e.data,'$.project')=? AND json_extract(e.data,'$.category')=?
            AND json_extract(e.data,'$.model_digest')=? AND json_extract(e.data,'$.context')=?
            AND json_extract(e.data,'$.reasoning')=? ORDER BY e.rowid DESC LIMIT 24""",
            (*KINDS, int(time.time())-30*86400,worker.project,category,ids[worker.model],context,reasoning)).fetchall()
    finally:
        db.close()
    n = len(rows)
    if n < 6:
        return answer("local","Routine work only. Insufficient matching history, verify independently.",n)
    bad = 0
    for status, raw, decision, escalation in rows:
        item = json.loads(raw)
        if (decision in ("rejected","corrected") or status in ("timeout","failed","partial","escalate")
                or item.get("verified") is False or item.get("failed_commands")):
            bad += 1
        elif escalation or item.get("retries") or item.get("seconds",0) > 90:
            bad += .25
    if bad/n >= .4:
        return answer("primary","Repeated failures or costly corrections in recent matching work",n)
    return answer("local","Routine task without a repeated failure pattern. Verify the report.",n)
