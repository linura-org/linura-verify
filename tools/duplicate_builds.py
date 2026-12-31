"""Measure two completed fresh benchmark runs without claiming independence."""

import json
from pathlib import Path
import sys

FORMAT = "linura-verify.duplicate-builds/v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def checked(record):
    require(type(record) is dict and record.get("format") == "linura-verify.benchmark/v1",
            "expected one benchmark sample")
    environment = record.get("environment")
    require(type(environment) is dict and environment.get("workspace") == "fresh"
            and environment.get("parallel_runs") == 1, "run is not a fresh single worker")
    rows = record.get("measurements")
    require(type(rows) is list and rows and rows[0].get("phase") == "suite",
            "missing benchmark phases")
    seen = set()
    normalized = []
    for row in rows:
        require(type(row) is dict and type(row.get("phase")) is str
                and row["phase"] not in seen and row.get("outcome") == "completed",
                "duplicate or incomplete benchmark phase")
        seen.add(row["phase"])
        for key in ("cpu_ns", "wall_ns"):
            require(type(row.get(key)) is int and row[key] >= 0, "invalid benchmark resource")
        require(type(row.get("details")) is dict, "missing benchmark scope")
        normalized.append((row["phase"], row["details"], row["cpu_ns"], row["wall_ns"]))
    rss = record.get("max_process_rss_kib")
    require(type(rss) is int and rss > 0, "invalid peak RSS")
    return environment, normalized, rss


def pair(first, second, *, first_label="first", second_label="second"):
    require(type(first_label) is str and type(second_label) is str
            and first_label and second_label and first_label != second_label,
            "duplicate run labels")
    env_a, rows_a, rss_a = checked(first)
    env_b, rows_b, rss_b = checked(second)
    require(canonical(env_a) == canonical(env_b), "benchmark environments differ")
    require([row[0] for row in rows_a] == [row[0] for row in rows_b],
            "benchmark phase inventory differs")
    phases = {}
    for left, right in zip(rows_a, rows_b):
        require(canonical(left[1]) == canonical(right[1]), "benchmark phase scope differs")
        phases[left[0]] = {
            "first_cpu_ns": left[2], "second_cpu_ns": right[2],
            "cpu_delta_ns": right[2] - left[2],
            "first_wall_ns": left[3], "second_wall_ns": right[3],
            "wall_delta_ns": right[3] - left[3],
        }
    return {
        "format": FORMAT,
        "run_labels": [first_label, second_label],
        "environment": env_a,
        "phases": phases,
        "resources": {
            "first_peak_process_rss_kib": rss_a,
            "second_peak_process_rss_kib": rss_b,
            "peak_rss_delta_kib": rss_b - rss_a,
        },
        "independence_claim": False,
        "qualification_claim": False,
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise ValueError("usage: duplicate_builds.py FIRST_JSON SECOND_JSON")
    first = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    second = json.loads(Path(args[1]).read_text(encoding="utf-8"))
    result = pair(first, second, first_label=args[0], second_label=args[1])
    print("duplicate-builds " + json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"invalid duplicate builds: {exc}")
