"""Synthetic, independently scored fixtures. Never execute generated text."""

import json

CASES = {
    "android": (
        "Android Kotlin: fun enabled(sdk:Int, granted:Boolean) = sdk < 33 || granted. "
        "Return the booleans for (32,false), (33,false), (34,true) in order.",
        [True, False, True]),
    "python": (
        "Python: def merge(a,b): return (min(a[0],b[0]),max(a[1],b[1])). "
        "For a=(-3,4), b=(4,9), give the result and length of the half-open union "
        "as [start,end,length].", [-3, 9, 12]),
    "windows": (
        "Windows PowerShell: $xs = 4,0,9,0,2. Evaluate "
        "@($xs | Where-Object { $_ -gt 2 } | ForEach-Object { $_ * 2 }).",
        [8, 18]),
    "mgu": (
        "Synthetic BMW MGU registration events. One app per row. "
        "A uid=40, B uid=50, A removed, A uid=61, C uid=51, B uid=50. "
        "Return [number of apps whose UID changed, old UID, new UID].",
        [1, 40, 61]),
    "logs": (
        "For ERROR rows return [count,sum of ms,first id,last id].\n" +
        "\n".join(f"id={i} level={'ERROR' if i % 17 == 0 else 'INFO'} ms={i % 7 + 1}"
                  for i in range(1, 121)),
        [7, 28, 17, 119]),
}


def prompt(case):
    return CASES[case][0] + "\nReturn only a JSON array, without Markdown."


def correct(case, answer):
    try:
        # Distinguish booleans from integers even though True == 1 in Python.
        return json.dumps(json.loads(answer)) == json.dumps(CASES[case][1])
    except (ValueError, RecursionError, TypeError):
        return False
