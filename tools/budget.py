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
    require(type(limits) is dict and fields <= limits.keys() <= fields | {RSS} and limits["format"] == FORMAT,
            "invalid budget fields or version")
    benchmark.validate_count(limits["runs"])

    def ceiling(value):
        require(type(value) is int and 0 <= value < 2**63, "invalid ceiling")

    if RSS in limits:
        ceiling(limits[RSS])
    phases = limits["phases"]
    require(type(phases) is dict and phases, "missing phase budgets")
    for name, metrics in phases.items():
        require(name and type(metrics) is dict and metrics and metrics.keys() <= {"wall_ns", "cpu_ns"},
                "invalid phase budget")
        for stats in metrics.values():
            require(type(stats) is dict and stats and stats.keys() <= {"median", "p95"}, "invalid statistic")
            require("p95" not in stats or limits["runs"] >= benchmark.MIN_P95, "too few runs for p95")
            for value in stats.values():
                ceiling(value)
    current = benchmark.environment(native.lean_pin(), native.rust_pin())
    require(benchmark.comparable(limits["environment"]) == benchmark.comparable(current),
            "budget requires a different environment or workload")
    return limits, sha256(data).hexdigest()


def measure(path):
    limits, digest = read_budget(path)
    summary, peak = benchmark.series(limits["runs"], expected_environment=limits["environment"],
                                     required_phases=limits["phases"])
    results = []
    for name, metrics in limits["phases"].items():
        for metric, stats in metrics.items():
            for stat, ceiling in stats.items():
                observed = summary["phases"][name][metric][stat]
                results.append(dict(phase=name, metric=metric, statistic=stat, ceiling=ceiling, observed=observed))
    if RSS in limits:
        results.append(dict(phase="suite", metric=RSS, statistic="max", ceiling=limits[RSS], observed=peak))
    return dict(format=FORMAT, diagnostic_only=True, budget_sha256=digest, environment=summary["environment"],
                runs=summary["runs"], results=results, exceeded=any(r["observed"] > r["ceiling"] for r in results))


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
