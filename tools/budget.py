"""Measure a fresh I1 series against explicit diagnostic ceilings."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import benchmark, native, repository, storage  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.budget/v1"
JOINT = "linura-verify.budget/v2"
SCOPED = "linura-verify.budget/v3"
RSS = "max_process_rss_kib"
MAX_BYTES = 65536


def read_budget(path):
    data = storage.read_regular(path.absolute(), MAX_BYTES, "benchmark budget")
    require(len(data) <= MAX_BYTES, "oversized budget")
    repository.scan_json(data, max_depth=5, max_string=1024, ascii_only=False)
    try:
        limits = repository.parse_json(data.decode("utf-8"), "budget", integer_only=True)
    except ValueError:
        raise ValueError("invalid budget JSON") from None
    fields = {"format", "runs", "environment", "phases"}
    require(type(limits) is dict and limits.get("format") in (FORMAT, JOINT, SCOPED), "unknown budget")
    joint = limits["format"] in (JOINT, SCOPED)
    if joint:
        fields.add("max_misses")
    if limits["format"] == SCOPED:
        fields.add("expected_details")
    require(fields <= limits.keys() <= fields | {RSS},
            "invalid budget fields or version")
    benchmark.validate_count(limits["runs"])

    if joint:
        require(type(limits["max_misses"]) is int and 0 <= limits["max_misses"] < limits["runs"],
                "invalid joint allowance")

    def ceiling(value):
        require(type(value) is int and 0 <= value < 2**63, "invalid ceiling")

    if RSS in limits:
        ceiling(limits[RSS])
    phases = limits["phases"]
    require(type(phases) is dict and phases, "missing phase budgets")
    if limits["format"] == SCOPED:
        # Pin the whole run even for a ceiling on just one child phase.
        # Other phases can be required as controls without their own timing limits.
        details = limits["expected_details"]
        require(type(details) is dict and {"suite", *phases} <= details.keys()
                and all(name.strip() and type(values) is dict for name, values in details.items()),
                "expected complete details for suite and every budgeted phase")
    has_limit = False
    for name, metrics in phases.items():
        require(name and type(metrics) is dict and metrics and metrics.keys() <= {"wall_ns", "cpu_ns"},
                "invalid phase budget")
        for stats in metrics.values():
            allowed = {"median", "p95", "per_run"} if joint else {"median", "p95"}
            require(type(stats) is dict and stats and stats.keys() <= allowed, "invalid statistic")
            has_limit |= "per_run" in stats
            require("p95" not in stats or limits["runs"] >= benchmark.MIN_P95, "too few runs for p95")
            for value in stats.values():
                ceiling(value)
    require(not joint or has_limit, "missing joint phase ceiling")
    current = benchmark.environment(native.lean_pin(), native.rust_pin())
    require(benchmark.comparable(limits["environment"]) == benchmark.comparable(current),
            "budget requires a different environment or workload")
    return limits, sha256(data).hexdigest()


def measure(path):
    limits, digest = read_budget(path)
    summary, samples = benchmark.validated_series(limits["runs"], expected_environment=limits["environment"],
                                                  required_phases=limits["phases"],
                                                  expected_details=limits.get("expected_details"))
    # Preserve run identity across all phases. Independent percentiles lose
    # the distinction between coincident and disjoint spikes.
    rows = [{row["phase"]: row for row in sample["measurements"]} for sample in samples]
    results = []
    missed = set()
    exceeded = False
    for name, metrics in limits["phases"].items():
        for metric, stats in metrics.items():
            values = [run[name][metric] for run in rows]
            for stat, ceiling in stats.items():
                entry = dict(phase=name, metric=metric, statistic=stat, ceiling=ceiling)
                if stat == "per_run":
                    misses = [i for i, value in enumerate(values, 1) if value > ceiling]
                    missed.update(misses)
                    entry.update(missed_runs=misses, maximum=max(values))
                elif stat == "median":
                    # Compare twice the median exactly even above 2**53.
                    ordered = sorted(values)
                    middle = len(values) // 2
                    twice = ordered[middle] + ordered[(len(values) - 1) // 2]
                    whole, half = divmod(twice, 2)
                    observed = whole if not half else whole + 0.5
                    entry.update(observed=observed, twice_observed=twice)
                    exceeded |= twice > 2 * ceiling
                else:
                    value = summary["phases"][name][metric][stat]
                    entry.update(observed=value)
                    exceeded |= value > ceiling
                results.append(entry)
    if RSS in limits:
        peak = max(row[RSS] for row in samples)
        results.append(dict(phase="suite", metric=RSS, statistic="max", ceiling=limits[RSS], observed=peak))
        exceeded |= peak > limits[RSS]
    report = dict(format=limits["format"], diagnostic_only=True, budget_sha256=digest,
                  environment=summary["environment"], runs=summary["runs"], results=results, exceeded=exceeded)
    if limits["format"] in (JOINT, SCOPED):
        report.update(missed_runs=sorted(missed), max_misses=limits["max_misses"],
                      exceeded=exceeded or len(missed) > limits["max_misses"])
    if limits["format"] == SCOPED:
        # The series checks all runs before returning. Report the observed projection.
        report["observed_details"] = {name: rows[0][name]["details"] for name in limits["expected_details"]}
    return report


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("budget", type=Path)
    args = parser.parse_args(argv)
    try:
        report = measure(args.budget)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"Budget comparison incomplete: {exc}\n")
    print("I1 budget " + json.dumps(report, sort_keys=True))
    return int(report["exceeded"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
