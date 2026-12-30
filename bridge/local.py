"""Strictly loopback Ollama client and local, prompt-free measurements."""

from contextlib import contextmanager
import ctypes
import http.client
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
from urllib.parse import urlsplit

import workloads
import outcomes
from runtime import executable, HIDDEN, WINDOWS

DEFAULT_MODEL = "gpt-oss:20b"
DEFAULT_HOST = "http://127.0.0.1:11434"
DEFAULT_CONTEXT = 16384


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer between {low} and {high}")
    return value


def model_id(value):
    if (not isinstance(value, str)
            or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./-]*:[a-zA-Z0-9_][a-zA-Z0-9_.-]*", value)
            or "cloud" in value.lower() or ".." in value):
        raise ValueError("Specify a local model with an explicit tag, e.g. gpt-oss:20b")
    return value


# Estimate GPT-style pieces, not bytes. No prompt or project data in the cache.
# The optional vocabulary is the local model's own metadata, not another inference.
@lru_cache(maxsize=1)
def vocabulary(port,model,digest):
    info=Ollama(f"http://127.0.0.1:{port}").request("show",{"model":model,"verbose":True})
    meta=info.get("model_info",{})
    tokens=meta.get("tokenizer.ggml.tokens")
    if meta.get("tokenizer.ggml.pre")=="gpt-4o" and isinstance(tokens,list) and len(tokens)<=250000:
        words=(t.removeprefix("Ġ") for t in tokens if isinstance(t,str) and len(t)<=32)
        return frozenset(word for word in words if word.isascii())
    return None


PIECES=re.compile(r" ?[A-Z]?[a-z]+| ?[A-Z]+|[0-9]{1,3}|[ \t]+(?=[ \t])|\r?\n| ?[^\w\s]+|_+|.",re.S)


def estimate(text,vocab=None):
    """Approximation with template headroom reserved separately by the caller."""
    count=0
    for match in PIECES.finditer(text):
        piece=match[0]
        if not piece.isascii():
            count+=sum(1 if c.isascii() else 2 if ord(c)<65536 else 3 for c in piece)
        elif piece.isspace():
            count+=(len(piece)+7)//8
        elif piece.isdigit():
            count+=1
        else:
            word=piece.lstrip(" ")
            if vocab and word in vocab:
                count+=1
            else:
                width=4 if word.isalpha() else 2
                count+=max(1,(len(word)+width-1)//width)
    return (count*11+9)//10


class Ollama:
    def __init__(self, host=DEFAULT_HOST):
        if not re.fullmatch(r"(?:http://)?(?:localhost|127\.0\.0\.1)(?::[0-9]{1,5})?/?", host):
            raise ValueError("Only HTTP loopback Ollama endpoints are allowed")
        parts = urlsplit(host if host.startswith("http:") else "http://" + host)
        self.port = integer(parts.port if parts.port is not None else 11434, 1, 65535)
        self.url = f"http://127.0.0.1:{self.port}"

    def request(self, route, payload=None, timeout=5):
        # No proxy settings, redirects, cookies or auth from the user's session.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            body = json.dumps(payload).encode() if payload is not None else None
            connection.request("POST" if body else "GET", "/api/" + route, body,
                               {"Content-Type": "application/json"})
            reply = connection.getresponse()
            if reply.status != 200:
                raise ValueError(f"Ollama {route} returned HTTP {reply.status}")
            limit=(16 if route=="show" and payload and payload.get("verbose") else 8)<<20
            body=reply.read(limit+1)
            if len(body)>limit:
                raise ValueError("Ollama metadata exceeds the safety limit")
            data=json.loads(body)
            if not isinstance(data, dict) or data.get("error"):
                raise ValueError("Invalid Ollama response")
            return data
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            raise ValueError(f"Ollama {route} failed at {self.url}") from exc
        finally:
            connection.close()

    def models(self, sizes=None, identities=None):
        names = []
        for item in self.request("tags")["models"]:
            if item.get("remote_host") or item.get("remote_model"):
                continue
            try:
                names.append(model_id(item["name"]))
                if identities is not None and item.get("digest"):
                    identities[item["name"]] = item["digest"]
                if sizes is not None and type(item.get("size")) is int:
                    sizes[item["name"]] = item["size"]
            except ValueError:
                continue
        return sorted(names)

    def verify(self, model, reasoning=None, limits=None, identity=None):
        sizes, digests = {}, {}
        if model_id(model) not in self.models(sizes, digests):
            raise ValueError("Local model absent. Pull it explicitly in Ollama first.")
        info = self.request("show", {"model": model})
        if (info.get("remote_host") or info.get("remote_model")
                or re.search(r"(?im)^\s*FROM\s+\S*(?:cloud|https?://)", info.get("modelfile", ""))
                or not info.get("model_info")):
            raise ValueError("Cannot verify a locally backed Ollama model")
        if "tools" not in info.get("capabilities", []):
            raise ValueError("Model does not advertise tool support")
        if identity is not None and model in digests:
            from sessions import digest
            identity["model"] = digest([digests[model], info])
        if limits is not None:
            if model in sizes:
                limits["model_mib"] = sizes[model] >> 20
            if model in digests:
                limits["model_digest"] = digests[model]
            meta=info.get("model_info",{})
            if isinstance(meta,dict):
                if meta.get("tokenizer.ggml.pre")=="gpt-4o":
                    limits["tokenizer"]="gpt-4o"
                maximum=meta.get(str(meta.get("general.architecture"))+".context_length")
                if type(maximum) is int and maximum>0:
                    limits["model_context"]=maximum
            size = info.get("serving_context_length")
            if type(size) is int and size > 0:
                limits["server_context"] = size
        thinking = info.get("thinking")
        levels = thinking.get("values", []) if isinstance(thinking, dict) else []
        if reasoning and ("thinking" in info or model != DEFAULT_MODEL) and reasoning not in levels:
            raise ValueError("This model does not advertise the requested reasoning level")
        return model

    def allocate(self, model, context, keep_alive, deadline, cancel):
        """A cancellable empty prompt preloads the local runner without generating text."""
        data = {"model": model, "stream": False, "keep_alive": f"{keep_alive}s",
                "options": {"num_ctx": context}}
        return self.generate(data,deadline,cancel).get("load_duration")

    def generate(self,data,deadline,cancel):
        if cancel.is_set():
            raise InterruptedError()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=remaining)
        done = threading.Event()

        def watch():
            import socket
            while not done.wait(.1):
                if cancel.is_set() or time.monotonic() >= deadline:
                    sock = conn.sock
                    if sock:
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    break

        thread = threading.Thread(target=watch, daemon=True)
        try:
            conn.request("POST", "/api/generate", json.dumps(data), {"Content-Type": "application/json"})
            thread.start()
            reply = conn.getresponse()
            body=reply.read((2<<20)+1)
            if len(body)>2<<20:
                raise ValueError("Incomplete generation. Ollama response exceeds 2 MiB.")
            result=json.loads(body)
            if reply.status != 200 or not result.get("done"):
                message=str(result.get("error","")).lower()
                if "context" in message or "too long" in message:
                    raise ValueError("Insufficient context. Narrow the task or supply line ranges.")
                if "memory" in message:
                    raise ValueError("Insufficient free memory for the local model")
                if reply.status==404:
                    raise ValueError("Local model unavailable")
                raise ValueError("Incomplete local generation" if "prompt" in data else
                                 "Ollama could not allocate the requested context")
            return result
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            if cancel.is_set():
                raise InterruptedError() from exc
            if time.monotonic() >= deadline:
                raise TimeoutError() from exc
            raise ValueError("Ollama generation failed" if "prompt" in data else "Ollama context preload failed") from exc
        finally:
            done.set()
            conn.close()

    def residency(self, model):
        for item in self.request("ps")["models"]:
            if model in (item.get("name"), item.get("model")):
                vram = item.get("size_vram")
                return {"resident": True, "size_bytes": item.get("size"),
                        "vram_bytes": vram, "loaded_context": item.get("context_length"),
                        "cpu_offload": vram < item["size"] if vram is not None and item.get("size") else None,
                        "gpu_offload": vram > 0 if vram is not None else None}
        return {"resident": False, "gpu_offload": None}

    def benchmark(self, model, context, case=None, effort=None, stop=None):
        limits = {}
        self.verify(model, effort, limits)
        if effort:
            prompt, expected = workloads.retrieval(integer(context, 8192, 65536))
        pressure(hardware(), self.residency(model), context, limits.get("model_mib"))
        start = time.monotonic()
        with sample_hardware() as peaks:
            data = {
                "model": model, "stream": False,
                "prompt": prompt if effort else workloads.prompt(case) if case else "Write a short Python function for binary search and two tests.",
                **({"think": effort} if effort else {"think": "low"} if case and model == DEFAULT_MODEL else {}),
                "options": {"num_ctx": integer(context, 2048, 131072),
                            "num_predict": 768 if case or effort else 192, "temperature": 0, "seed": 42},
            }
            result = (self.generate(data,time.monotonic()+300,stop) if stop is not None
                      else self.request("generate",data,timeout=600))
            elapsed = time.monotonic() - start
        duration = result.get("eval_duration")
        count = result.get("eval_count")
        if not result.get("done") or not count:
            raise ValueError("No generation measured")
        outcome = {}
        if effort:
            try:
                match = json.dumps(json.loads(result.get("response", ""))) == json.dumps(expected)
            except (ValueError, TypeError):
                match = False
            outcome.update(category="retrieval", reasoning=effort, correct=match,
                           prompt_ms=result["prompt_eval_duration"] / 1e6,
                           cached_input_tokens=result.get("prompt_eval_cached_count"),
                           output_limited=result.get("done_reason") == "length")
        elif case:
            outcome.update(category=case, correct=workloads.correct(case, result.get("response")),
                           output_limited=result.get("done_reason") == "length")
        return {**outcome, "model": model, "context": context, "seconds": round(elapsed, 3),
                "input_tokens": result.get("prompt_eval_count"), "output_tokens": count,
                "load_ms": result["load_duration"] / 1e6 if "load_duration" in result else None,
                "prompt_tps": round(result["prompt_eval_count"]*1e9/result["prompt_eval_duration"],2)
                if result.get("prompt_eval_duration") and result.get("prompt_eval_count") else None,
                "tokens_per_second": round(count * 1e9 / duration, 2) if duration else None,
                **self.residency(model), **peaks}


def pressure(snapshot, residency, context, model_mib=None):
    """Conservative admission thresholds, not a prediction of KV-cache size."""
    if snapshot.get("ram_free_mib", 2048) < 1536:
        raise ValueError("Insufficient free system RAM. Free memory before retrying.")
    # Reject clearly oversized cold loads even before KV cache and runtime overhead.
    ram, vram = snapshot.get("ram_free_mib"), snapshot.get("vram_free_mib")
    if model_mib and not residency.get("resident") and ram is not None and vram is not None:
        if model_mib > ram + vram - 1536:
            raise ValueError("Insufficient combined free memory for the local model")
    growing = (residency.get("loaded_context") or 0) < context
    if growing and snapshot.get("vram_free_mib", 1024) < 768:
        raise ValueError("Low available VRAM. Close other GPU workloads or reduce context.")


def hardware():
    info = {}
    if WINDOWS:
        values = (ctypes.c_ulonglong * 8)()
        values[0] = 64  # MEMORYSTATUSEX starts with two DWORD fields
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(values)):
            info.update(ram_mib=values[1] >> 20, ram_used_mib=(values[1]-values[2]) >> 20)
    elif Path("/proc/meminfo").is_file():
        memory = {line.split(":")[0]: int(line.split()[1]) // 1024
                  for line in Path("/proc/meminfo").read_text().splitlines()}
        info.update(ram_mib=memory["MemTotal"],
                    ram_used_mib=memory["MemTotal"]-memory["MemAvailable"])
    binary = executable("nvidia-smi")
    if binary:
        try:
            lines = subprocess.check_output(
                [binary, "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                 "--format=csv,noheader,nounits"], timeout=4, encoding="utf-8",
                stderr=subprocess.DEVNULL, creationflags=HIDDEN,
            ).splitlines()
            cards = []
            for line in lines:
                name, total, used, utilization = line.split(", ")
                cards.append({"gpu": name, "vram_mib": int(total), "vram_used_mib": int(used),
                              "gpu_percent": int(utilization) if utilization.isdigit() else None})
            info.update(max(cards, key=lambda card: card["vram_mib"]))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    vram = info.get("vram_mib", 0)
    if vram:
        info["vram_free_mib"] = vram - info["vram_used_mib"]
    if "ram_mib" in info:
        info["ram_free_mib"] = info["ram_mib"] - info["ram_used_mib"]
    info["recommendation"] = (
        "Try gpt-oss:20b at 32K on the tested 5080 or start at 16K. Check headroom."
        if vram >= 15000 else
        "Try a smaller tool model such as qwen3:4b at 8K. Verify GPU offload."
        if vram else "No NVIDIA memory reading. Check drivers and Ollama /api/ps.")
    return info


@contextmanager
def sample_hardware():
    """Sample device-wide counters while a model is running, including load time."""
    stop = threading.Event()
    peaks = {"samples": 0}

    def sample():
        while not stop.is_set():
            snapshot = hardware()
            for field in ("gpu_percent", "vram_used_mib", "ram_used_mib"):
                if snapshot.get(field) is not None:
                    key = "peak_" + field
                    peaks[key] = max(peaks.get(key, 0), snapshot[field])
            peaks["samples"] += 1
            stop.wait(2)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield peaks
    finally:
        stop.set()
        thread.join()


def statistics(state, kind=None, metrics=None, *, since=0, project=None, session=None):
    """Keep anonymous numbers only. Aggregate by kind without conflating benchmarks."""
    database = state / "statistics.sqlite3"
    if kind is None and not database.exists():
        return {}
    db = sqlite3.connect(database, timeout=3)
    try:
        outcomes.migrate(db)
        if kind:
            db.execute("INSERT INTO events VALUES (?, ?, ?)", (int(time.time()), kind, json.dumps(dict(session_id=outcomes.SESSION, **(metrics or {})))))
            db.commit()
            outcomes.notice(state,kind,**(metrics or {}))
            return
        if since or project or session:
            # SQLite temporary objects shadow main.events only on this connection.
            db.execute("CREATE TEMP TABLE events AS SELECT * FROM main.events WHERE at >= ? "
                       "AND (? IS NULL OR json_extract(data, '$.project')=?) "
                       "AND (? IS NULL OR json_extract(data,'$.session_id')=?) ORDER BY rowid",
                       (since, project, project, session, session))
        rows = db.execute("""
            SELECT kind, count(*), round(sum(json_extract(data, '$.seconds')),3),
                   sum(json_extract(data, '$.input_tokens')), sum(json_extract(data, '$.output_tokens')),
                   (SELECT data FROM events WHERE kind=e.kind ORDER BY rowid DESC LIMIT 1)
            FROM events e GROUP BY kind
        """)
        groups = {key: {"count": count, "seconds": seconds, "input_tokens": inputs,
                        "output_tokens": outputs, "last": json.loads(last)}
                  for key, count, seconds, inputs, outputs, last in rows}
        groups["delegations"] = sum(groups.get(key, {}).get("count", 0)
                                    for key in ("success", "verified", "needs_review", "partial", "escalate",
                                                "failed", "cancelled", "timeout"))
        groups["by_category"] = {
            category: dict(tasks=n, checks_passed=passed, checks_failed=failed, cache_hits=hits,
                           retries=retries, context_warnings=warnings)
            for category, n, passed, failed, hits, retries, warnings in db.execute("""
                SELECT json_extract(data, '$.category'), count(*),
                       sum(coalesce(json_extract(data, '$.verified')=1,0)),
                       sum(coalesce(json_extract(data, '$.verified')=0,0)),
                       sum(coalesce(json_extract(data, '$.cache_hit'),0)),
                       sum(coalesce(json_extract(data, '$.retries'),0)),
                       count(json_extract(data, '$.context_warning'))
                FROM events WHERE kind NOT IN ('benchmark','suite','retrieval','deterministic')
                AND json_extract(data,'$.category') IS NOT NULL GROUP BY 1
            """)}
        groups["suite_scores"] = {
            str(size): dict(correct=score, total=n) for size, score, n in db.execute("""
                SELECT json_extract(data,'$.context'), sum(json_extract(data,'$.correct')), count(*)
                FROM events WHERE kind='suite' GROUP BY 1
            """)}
        if groups["delegations"]:
            groups["reported_escalations_per_task"] = round(
                groups.get("cloud_escalation", {}).get("count", 0) / groups["delegations"], 3)
        where = """ FROM events WHERE kind IN
            ('success','verified','needs_review','partial','escalate','failed','cancelled','timeout')"""
        row = db.execute("""SELECT round(avg(json_extract(data,'$.seconds')),3),
            sum(json_extract(data,'$.input_tokens')), sum(json_extract(data,'$.output_tokens')),
            sum(json_extract(data,'$.retries')),sum(json_extract(data,'$.cache_hit')),
            round(avg(json_extract(data,'$.load_ms')),2), max(json_extract(data,'$.peak_gpu_percent')),
            max(json_extract(data,'$.peak_vram_used_mib')), max(json_extract(data,'$.peak_ram_used_mib')),
            round(avg(json_extract(data,'$.verified')),4),count(json_extract(data,'$.verified')),
            round(avg(json_extract(data,'$.preload_ms')),2),
            round(sum(json_extract(data,'$.generation_wall_seconds')),3)""" + where).fetchone()
        summary = dict(zip(("average_seconds", "input_tokens", "output_tokens", "retries", "cache_hits",
                            "mean_load_ms", "peak_gpu_percent", "peak_vram_mib", "peak_ram_mib",
                            "verification_pass_fraction", "checks", "mean_preload_ms", "generation_wall_seconds"), row))
        for field in ("reasoning", "context"):
            summary[field] = {str(k): n for k,n in db.execute(
                f"SELECT json_extract(data,'$.{field}'), count(*)" + where + " GROUP BY 1") if k is not None}
        summary["operations"] = dict(db.execute("""SELECT json_extract(data,'$.operation'),count(*)
            FROM events WHERE kind='deterministic' GROUP BY 1"""))
        summary["outcomes"] = {key: value["count"] for key, value in groups.items()
                               if isinstance(value, dict) and "count" in value}
        summary.update(outcomes.summarize(db))
        summary.update(outcomes.efficiency(db))
        groups["summary"] = summary
        return groups
    finally:
        db.close()
