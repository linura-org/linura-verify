"""Compare two complete fresh I1 builds from the installed checkout."""

from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import benchmark, native, repository, storage  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.duplicate-builds/v1"
MAX_SAMPLE = 1 << 20
# The measurement host can differ from this reader. The two measured
# environments must still match each other in full, including these fields.
HOST_FIELDS = {"python", "kernel", "available_cpus", "physical_pages", "page_size",
               "suite_workers", "object_cache_enabled"}


def read_sample(path):
    data = storage.read_regular(Path(path).absolute(), MAX_SAMPLE, "benchmark sample")
    require(len(data) <= MAX_SAMPLE, "oversized benchmark sample")
    repository.scan_json(data, max_depth=32, max_string=65536, ascii_only=False)
    return repository.parse_json(data.decode("utf-8"), "benchmark sample", integer_only=True)


def check_environment(host, template, suite):
    require(type(host) is dict and host.keys() == template.keys(), "wrong I1 environment fields")
    for key, expected in template.items():
        value = host[key]
        require(type(value) is type(expected) and (key in HOST_FIELDS or value == expected),
                "different toolchain, workload or build configuration")
        if type(value) is int:
            require(0 < value < 2**63, "invalid environment count")
        elif type(value) is str:
            require(value.strip() and len(value) <= 1024, "invalid environment text")
    # parallel_runs describes enclosing suites, not jobs inside one suite.
    # An enabled object cache cannot tell us whether this run hit the cache.
    if "suite_workers" in host:
        require(host["suite_workers"] <= min(3, host["available_cpus"])
                and suite in ({"diagnostic_build": "compiled"}, {"diagnostic_build": "individual"}),
                "expected fresh diagnostic compilation")
    else:
        require(suite == {}, "unexpected build mode")


def check_record(record, template):
    require(type(record) is dict and set(record) == {"format", "run", "environment",
            "max_process_rss_kib", "measurements"}, "expected one complete I1 sample")
    benchmark.validate_count(record["run"])
    rows = record["measurements"]
    require(type(rows) is list and rows and all(
        type(row) is dict and set(row) == {"phase", "outcome", "details", "cpu_ns", "wall_ns"}
        and type(row["details"]) is dict for row in rows), "invalid phase record")
    check_environment(record["environment"], template, rows[0]["details"])
    rss = record["max_process_rss_kib"]
    require(type(rss) is int and 0 < rss < 2**63, "invalid peak RSS")
    for metric in ("cpu_ns", "wall_ns"):
        total = rows[0][metric]
        require(type(total) is int and 0 < total < 2**63
                and all(type(row[metric]) is int and 0 <= row[metric] <= total for row in rows),
                "invalid or out-of-suite duration")


def pair(first, second, *, first_label="first", second_label="second"):
    require(type(first_label) is str and type(second_label) is str
            and first_label.strip() and second_label.strip() and first_label != second_label,
            "duplicate run labels")
    samples = [first, second]
    template = benchmark.environment(native.lean_pin(), native.rust_pin())
    for record in samples:
        check_record(record, template)
    # Reject drift before asking either sample to pass the entire I1 gate.
    benchmark.summarize(samples)
    try:
        for record in samples:
            benchmark.validate_run(record)
    except (AttributeError, IndexError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("malformed benchmark sample") from exc
    require(benchmark.workload(benchmark.ROOT) == template["workload"], "checkout changed")
    digests = [sha256(benchmark.comparable(record).encode("ascii")).hexdigest() for record in samples]
    require(digests[0] != digests[1], "repeated sample")
    phases = {}
    for left, right in zip(first["measurements"], second["measurements"], strict=True):
        phases[left["phase"]] = {
            "first_cpu_ns": left["cpu_ns"], "second_cpu_ns": right["cpu_ns"],
            "cpu_delta_ns": right["cpu_ns"] - left["cpu_ns"],
            "first_wall_ns": left["wall_ns"], "second_wall_ns": right["wall_ns"],
            "wall_delta_ns": right["wall_ns"] - left["wall_ns"],
        }
    rss_a, rss_b = first["max_process_rss_kib"], second["max_process_rss_kib"]
    return {
        "format": FORMAT,
        "run_labels": [first_label, second_label],
        "runs": [first["run"], second["run"]],
        "sample_sha256": digests,
        "environment": first["environment"],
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
    result = pair(*(read_sample(path) for path in args))
    print("duplicate-builds " + json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError):
        sys.exit("Invalid or incomparable duplicate builds.")
