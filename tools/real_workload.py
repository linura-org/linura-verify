"""Validate and summarize a real offline replay measurement record."""

from hashlib import sha256
import json
from pathlib import Path
import sys

FORMAT = "linura-verify.real-workload/v1"
REQUIRED = ("suite", "r0.cold")
MAX_INPUTS = 512
MAX_BYTES = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(root):
    root = Path(root).resolve()
    paths = []
    for folder, suffixes in (("contracts", {".json"}), ("lean", {".lean", ".toml", ".rs"}),
                             ("crates", {".rs", ".toml"}), ("profiles", {".rs"}),
                             ("tools", {".py"})):
        directory = root / folder
        require(directory.is_dir() and directory.resolve() == directory, f"missing {folder}")
        for path in directory.rglob("*"):
            require(not path.is_symlink(), "redirected real-workload input")
            if path.is_file() and path.suffix in suffixes:
                paths.append(path)
    require(0 < len(paths) <= MAX_INPUTS, "invalid real-workload input inventory")
    digest = sha256()
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        data = path.read_bytes()
        require(len(data) <= MAX_BYTES, "oversized real-workload input")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest(), len(paths)


def summarize(record, root):
    require(type(record) is dict and record.get("format") == "linura-verify.benchmark/v1",
            "expected one benchmark sample")
    rows = record.get("measurements")
    require(type(rows) is list and rows, "missing measurements")
    phases = {}
    for row in rows:
        require(type(row) is dict and type(row.get("phase")) is str and row["phase"],
                "invalid phase row")
        name = row["phase"]
        require(name not in phases and row.get("outcome") == "completed",
                "duplicate or incomplete phase")
        for key in ("cpu_ns", "wall_ns"):
            require(type(row.get(key)) is int and row[key] >= 0, "invalid phase resource")
        details = row.get("details")
        require(type(details) is dict, "missing phase scope")
        phases[name] = dict(cpu_ns=row["cpu_ns"], wall_ns=row["wall_ns"],
                            details=json.dumps(details, sort_keys=True, allow_nan=False))
    require(set(REQUIRED) <= phases.keys(), "missing real replay phase")
    require(any(name.startswith("q14.") for name in phases), "missing selective replay phase")
    source, input_count = fingerprint(root)
    environment = record.get("environment")
    require(type(environment) is dict and type(environment.get("workload")) is str,
            "missing benchmark workload identity")
    rss = record.get("max_process_rss_kib")
    require(type(rss) is int and rss > 0, "invalid peak RSS")
    return {
        "format": FORMAT,
        "workload_kind": "real",
        "source_fingerprint": source,
        "input_count": input_count,
        "benchmark_workload": environment["workload"],
        "phases": phases,
        "resources": {
            "cpu_ns": sum(row["cpu_ns"] for row in phases.values()),
            "wall_ns": sum(row["wall_ns"] for row in phases.values()),
            "peak_process_rss_kib": rss,
        },
    }


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise ValueError("usage: real_workload.py BENCHMARK_JSON REPOSITORY_ROOT")
    record = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    result = summarize(record, args[1])
    print("real-workload " + json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"invalid real workload: {exc}")
