"""Print matched synthetic prompts or score manually observed runs. No network."""

import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "mcp"))
from workloads import CASES, correct, prompt


def template():
    return {"seconds": None, "five_hour_points": None, "weekly_points": None,
            "answers": {case: None for case in CASES}}


def score(lane):
    if set(lane["answers"]) != set(CASES):
        raise ValueError("Supply all five cases, including null for failures")
    results = {case: correct(case, json.dumps(lane["answers"][case])) for case in CASES}
    summary = {"correct": sum(results.values()), "checks": results}
    for key in ("seconds", "five_hour_points", "weekly_points"):
        value = lane.get(key)
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                                  or value < 0 or (key != "seconds" and value > 100)):
            raise ValueError("Use nonnegative observed values or null")
        summary[key] = value
    return summary


def compare(runs):
    a, b = score(runs["astra"]), score(runs["smart"])
    delta = {key: round(a[key] - b[key], 4) if None not in (a[key], b[key]) else None
             for key in ("seconds", "five_hour_points", "weekly_points")}
    return {"astra": a, "smart": b, "astra_minus_smart": delta}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path, nargs="?")
    parser.add_argument("--template", action="store_true")
    args = parser.parse_args()
    if args.observations:
        result = compare(json.loads(args.observations.read_text(encoding="utf-8-sig")))
    elif args.template:
        result = {"astra": template(), "smart": template()}
    else:
        result = {case: prompt(case) for case in CASES}
    print(json.dumps(result, indent=2))
