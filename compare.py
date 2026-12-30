"""Print matched synthetic prompts or score manually observed runs. No network."""

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "bridge"))
from workloads import CASES, correct, prompt
import reports


MEASUREMENTS = ("seconds", "five_hour_points", "weekly_points", "tests_passed", "tests_failed",
                "tests_skipped", "local_seconds", "local_input_tokens", "local_output_tokens",
                "local_retries", "delegations", "escalations", "repeated_cloud_investigations",
                "cloud_input_tokens", "cached_cloud_input_tokens", "cloud_output_tokens", "completed_inference")


def template():
    return {**dict.fromkeys(MEASUREMENTS), "meter_isolated_exact_no_reset": False,
            "acceptance_passed": None, "quality_review": None, "matched_cloud_only": False,
            "answers": {case: None for case in CASES}}


def score(lane):
    if set(lane["answers"]) != set(CASES):
        raise ValueError("Supply all five cases, including null for failures")
    results = {case: correct(case, json.dumps(lane["answers"][case])) for case in CASES}
    summary = {"correct": sum(results.values()), "checks": results}
    for key in MEASUREMENTS:
        value = lane.get(key)
        if key.endswith("_points") and lane.get("meter_isolated_exact_no_reset") is not True:
            value = None
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                                  or value < 0 or (key.endswith("_points") and value > 100)
                                  or (not key.endswith(("seconds", "_points")) and type(value) is not int)):
            raise ValueError("Use nonnegative observed values or null")
        summary[key] = value
    for key in ("quality_review", "acceptance_passed"):
        summary[key] = lane.get(key)
    summary["escalations_per_delegation"] = (summary["escalations"] / summary["delegations"]
        if summary["delegations"] and summary["escalations"] is not None else None)
    if lane.get("everyday"):
        summary.pop("correct")
        summary.pop("checks")
    incoming,cached=summary["cloud_input_tokens"],summary["cached_cloud_input_tokens"]
    summary["uncached_cloud_input"]=(incoming-cached if None not in (incoming,cached) and cached<=incoming else None)
    return summary


def compare(runs):
    a, b = score(runs["astra"]), score(runs["smart"])
    delta = {key: round(a[key] - b[key], 4) if None not in (a[key], b[key]) else None
             for key in ("seconds", "five_hour_points", "weekly_points")}
    result={"astra":a,"smart":b,"astra_minus_smart":delta}
    if "max" in runs:
        result["max"]=score(runs["max"])
    for name in ("smart","max"):
        if name not in result:
            continue
        lane=result[name]
        # Only a reviewer can match the workload, starting context and outcome.
        matched=(runs[name].get("matched_cloud_only") is True
                 and a["acceptance_passed"] is True and lane["acceptance_passed"] is True
                 and a["local_input_tokens"]==a["local_output_tokens"]==0
                 and a["completed_inference"] in (None,0)
                 and a["quality_review"] is not False and lane["quality_review"] is not False
                 and a.get("correct")==lane.get("correct") and a.get("correct") in (None,len(CASES)))
        change=reports.reduction(a["uncached_cloud_input"],lane["uncached_cloud_input"]) if matched else None
        lane["uncached_cloud_input_reduction_percent"]=round(change,4) if change is not None else None
        lane["notice"]=reports.completion(lane["completed_inference"],change)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path, nargs="?")
    parser.add_argument("--template", action="store_true")
    parser.add_argument("--everyday", action="store_true")
    parser.add_argument("--max", action="store_true")
    args = parser.parse_args()
    if args.observations:
        result = compare(json.loads(args.observations.read_text(encoding="utf-8-sig")))
    elif args.template or args.everyday:
        result = {k: template() for k in (["astra", "smart", "max"] if args.max else ["astra", "smart"])}
        if args.everyday:
            for lane in result.values():
                lane["everyday"] = True
    else:
        result = {case: prompt(case) for case in CASES}
    print(json.dumps(result, indent=2))
