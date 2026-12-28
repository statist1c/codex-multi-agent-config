"""Print matched synthetic prompts or score manually observed runs. No network."""

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "plugins/codex-local-accelerator/runtime"))
from workloads import CASES, correct, prompt


MEASUREMENTS = ("seconds", "five_hour_points", "weekly_points", "tests_passed", "tests_failed",
                "tests_skipped", "local_seconds", "local_input_tokens", "local_output_tokens",
                "local_retries", "delegations", "escalations", "repeated_cloud_investigations")


def template():
    return {**dict.fromkeys(MEASUREMENTS), "meter_isolated_exact_no_reset": False,
            "acceptance_passed": None, "quality_review": None,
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
    return summary


def compare(runs):
    a, b = score(runs["astra"]), score(runs["smart"])
    delta = {key: round(a[key] - b[key], 4) if None not in (a[key], b[key]) else None
             for key in ("seconds", "five_hour_points", "weekly_points")}
    return {"astra": a, "smart": b, "astra_minus_smart": delta,
            **({"max": score(runs["max"])} if "max" in runs else {})}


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
