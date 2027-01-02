"""Validate and summarize a real offline replay measurement record."""

from hashlib import sha256
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import benchmark, measurement_scope, native, repository, storage, trust  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.real-workload/v1"
MAX_SAMPLE = 1 << 20
# Allow the complete growing checkout. Keep a single aggregate byte budget.
MAX_INPUTS = 1024
MAX_BYTES = 64 * 1024 * 1024
ROOTS = ("M0", *native.ENTRIES)
# Successful comparisons from tools/q14.py. Interruption, denial and false
# results are separate controls and cannot stand in for either callback.
SELECTED = {
    "baseline": ROOTS, "private": ("remaining",), "shared": native.ENTRIES,
    "redirect": ("credit",), "remove": ("remaining",), "missing_index": ROOTS,
    "incomplete_index": ROOTS, "unchanged": (), "shared_context": native.ENTRIES,
    "denial_lifted": ROOTS,
}
CONTROLS = {
    "interrupted": ("interrupted", [["M0"]]),
    "revoked": ("REVOKED", []),
    "restore_bytes": ("REVOKED", []),
    "false_result": ("UNPROVED_CLAUSE", [["remaining"], list(ROOTS)]),
}
# Changes to the index and local denial state do not change the submitted
# request. Restoring the shared contract also restores the earlier request.
SAME_REQUEST = (
    ("interrupted", "baseline"),
    ("remove", "missing_index", "incomplete_index", "unchanged", "restore_bytes", "denial_lifted"),
    ("shared_context", "revoked"),
)


def fingerprint(root):
    root = Path(root).absolute()
    require(root.resolve() == root, "redirected workload root")
    paths = []
    for folder, suffixes in (("contracts", {".json"}), ("lean", {".lean", ".toml", ".rs"}),
                             ("crates", {".rs", ".toml"}), ("profiles", {".rs"}),
                             ("tools", {".py"})):
        directory = root / folder
        require(directory.is_dir() and directory.resolve() == directory, f"missing {folder}")
        for path in directory.rglob("*"):
            require(not path.is_symlink(), "redirected real-workload input")
            if path.suffix in suffixes:
                require(path.is_file() and len(paths) < MAX_INPUTS, "invalid real-workload input")
                paths.append(path)
    require(0 < len(paths) <= MAX_INPUTS, "invalid real-workload input inventory")
    digest = sha256()
    remaining = MAX_BYTES
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        data = storage.read_regular(path, remaining, "real-workload input")
        remaining -= len(data)
        require(remaining >= 0, "oversized real-workload inventory")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest(), len(paths)


def validate_replay(observed, environment):
    slots, cpus = environment.get("suite_workers"), environment.get("available_cpus")
    require(type(slots) is int and type(cpus) is int and 1 <= slots <= min(3, cpus),
            "invalid replay worker capacity")
    measurement_scope.linked(observed, ("m0.cold", "r0.cold", "r0.direct_store"),
                             digests=("packet",), counts=("proof_bytes",))
    measurement_scope.linked(observed, ("r0.plan", "r0.cold", "r0.direct_store"), digests=("plan",))
    cold = observed["r0.cold"]
    require(cold["proof_bytes"] <= native.MAX_PACKET, "oversized cold replay")

    def check_trial(name, control, calls):
        trial = observed.get(name, {})
        plans = trial.get("plans")
        workers = trial.get("workers")
        expected = min(2, slots) if control == "agreement" else 1
        require(type(workers) is int and workers == expected, f"inconsistent {name} worker count")
        require(trial.get("control") == control and trial.get("packet") == cold["packet"]
                and trust.identity(plans) and trial.get("calls") == calls
                and all(type(trial.get(k)) is int and trial[k] > 0 for k in ("facts", "edges")),
                f"missing or inconsistent {name} trial")
        return plans

    for label, (control, calls) in CONTROLS.items():
        name = "q14." + label
        check_trial(name, control, calls)
        require(name + ".selective" not in observed and name + ".full" not in observed,
                f"unexpected timed callback for {name}")
    for label, selected in SELECTED.items():
        name = "q14." + label
        plans = check_trial(name, "agreement", [list(selected), list(ROOTS)])
        for mode, checked in (("selective", selected), ("full", ROOTS)):
            expected = dict(plans=plans, selected=sorted(checked), reused=sorted(set(ROOTS) - set(checked)))
            require(observed.get(name + "." + mode) == expected, f"inconsistent {name} {mode} work")

    for labels in SAME_REQUEST:
        measurement_scope.linked(observed, tuple("q14." + label for label in labels),
                                 digests=("plans",), counts=("facts", "edges"))


def summarize(record, root):
    require(type(record) is dict and record.get("format") == benchmark.FORMAT,
            "expected one benchmark sample")
    benchmark.validate_count(record.get("run"))
    environment = record.get("environment")
    lean, archive, _ = native.lean_pin()
    require(type(environment) is dict and trust.identity(environment.get("workload"))
            and environment.get("lean") == lean and environment.get("lean_archive") == archive
            and environment.get("rust") == native.rust_pin(), "missing or different workload pins")
    root = Path(root).absolute()
    source, input_count = fingerprint(root)
    workload = benchmark.workload(root)
    require(environment["workload"] == workload, "benchmark workload changed")
    # Several I1 validators read files relative to the installed harness.
    require(root == benchmark.ROOT or benchmark.workload(benchmark.ROOT) == workload,
            "validator checkout differs from workload")
    rows = record.get("measurements")
    require(type(rows) is list and all(type(row) is dict and type(row.get("details")) is dict
            for row in rows), "invalid phase scope")
    try:
        benchmark.validate_run(record, live=False)
        validate_replay({row["phase"]: row["details"] for row in rows}, environment)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("malformed benchmark sample") from exc
    require(benchmark.workload(root) == workload, "workload changed during validation")
    phases = {row["phase"]: dict(cpu_ns=row["cpu_ns"], wall_ns=row["wall_ns"],
                                 details=benchmark.comparable(row["details"])) for row in rows}
    return {
        "format": FORMAT,
        "diagnostic_only": True,
        "workload_kind": "real",
        "run": record["run"],
        "environment": environment,
        "source_fingerprint": source,
        "input_count": input_count,
        "benchmark_workload": environment["workload"],
        "phases": phases,
        "resources": {
            "cpu_ns": phases["suite"]["cpu_ns"],
            "wall_ns": phases["suite"]["wall_ns"],
            "peak_process_rss_kib": record["max_process_rss_kib"],
        },
    }


def read_sample(path):
    data = storage.read_regular(Path(path).absolute(), MAX_SAMPLE, "benchmark sample")
    require(len(data) <= MAX_SAMPLE, "oversized benchmark sample")
    repository.scan_json(data, max_depth=32, max_string=65536, ascii_only=False)
    return repository.parse_json(data.decode("utf-8"), "benchmark sample", integer_only=True)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise ValueError("usage: real_workload.py BENCHMARK_JSON REPOSITORY_ROOT")
    record = read_sample(args[0])
    result = summarize(record, args[1])
    print("real-workload " + json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError):
        sys.exit("Invalid or incomplete real workload.")
