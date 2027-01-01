"""Reproduce the Rust side of the scalar diagnostic. Never authorize a target."""

import argparse
from itertools import zip_longest
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import execution_traces as trace, native, replay, repository, scalar_pairs, storage, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402
from tools.repository import require  # noqa: E402

FORMAT = "linura-verify.scalar-repeat/v1"
LIMIT = 1 << 20
KINDS = ("physical", "simulation", "unverified")
DRIVERS = ("tools/trace_repeat.py", "tools/execution_traces.py", "tools/scalar_pairs.py",
           "tools/a5_checks.py", "tools/native.py", "rust-toolchain.toml")


def plan():
    """Only trusted, local generators supply inputs to the compiler."""
    names = sorted([*scalar_pairs.ROOTS, scalar_pairs.EXTRA])
    axes, expected, spec = scalar_pairs.grid(names)
    cases = trace.freeze(names, axes, expected)
    sources = {"plain": scalar_pairs.source(False), "early": scalar_pairs.source(True)}
    harness = dict(observer=trace.driver(names, axes, spec),
                   injected=trace.driver(names, axes, spec, inject=True))
    for key in (*DRIVERS, trace.REPRODUCER):
        data = storage.read_regular(native.ROOT / key, LIMIT, "reviewed scalar input")
        require(0 < len(data) <= LIMIT, "invalid repeat input")
        harness[key] = data
    jobs = trace.builds(sources, harness, len(cases))
    scope = dict(target=native.HOST, release=native.rust_pin(), flags=list(trace.FLAGS),
                 features=trace.FEATURES, levels=list(trace.LEVELS), cases=len(cases),
                 inputs=replay.identity(dict(harness, **sources, cases=canonical(cases))))
    rust = trace.reference(cases, linked=False)
    references = {key + level: rust for key in trace.PROFILES for level in trace.LEVELS}
    fault = rust.index(trace.FAULT)
    references["injected3"] = [*rust[:fault], trace.WRONG, *rust[fault+1:]]
    references["reduced3"] = [trace.WRONG]
    require(set(jobs) == set(references), "incomplete scalar build matrix")
    return scope, jobs, references


def capture(run_id):
    """No supplied paths, sources, compiler flags or evidence are executable inputs."""
    require(trust.identity(run_id), "invalid run identity")
    scope, jobs, _ = plan()
    host = trace.current_host()
    compiler = native.rust_tools(scope["release"], compiler_only=True)
    records = {}
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        env = dict(PATH=f"{compiler}:/usr/bin:/bin", HOME=tmp, TMPDIR=tmp, LANG="C.UTF-8")

        def run(*args, cwd, limit=None):
            return native.run_tool(args, env=env, cwd=cwd, limit=limit)

        version = trace.conditions(run, work)
        for label, inputs in jobs.items():
            raw, image = trace.native_run(run, work / label, *inputs)
            records[label] = dict(image=image, events=raw.decode("ascii"))
        require(trace.conditions(run, work) == version and trace.current_host() == host
                and plan()[0] == scope, "trace inputs changed during capture")
    result = dict(format=FORMAT, run=run_id, host=host, scope=scope, compiler=version, records=records)
    return result, inspect(result)


def inspect(record):
    scope, jobs, expected = plan()
    require(type(record) is dict and set(record) == {"format", "run", "host", "scope", "compiler", "records"}
            and record["format"] == FORMAT and trust.identity(record["run"])
            and trust.identity(record["compiler"]) and canonical(record["scope"]) == canonical(scope),
            "unsupported or stale trace record")
    host = record["host"]
    require(type(host) is dict and set(host) == {"kernel", "arch", "python"}
            and host["arch"] == native.HOST.split("-")[0]
            and all(type(x) is str and re.fullmatch(r"[a-zA-Z0-9._+~-]{1,128}", x)
                    for x in host.values()), "invalid trace host")
    rows = record["records"]
    require(type(rows) is dict and rows.keys() == jobs.keys(), "incomplete scalar capture")
    issues = {}
    for key, row in rows.items():
        limit = jobs[key][-1] * 128
        require(type(row) is dict and set(row) == {"image", "events"} and trust.identity(row["image"])
                and type(row["events"]) is str and len(row["events"]) <= limit
                and re.fullmatch(r"[a-z0-9_ \n-]*", row["events"])
                and all(len(line) <= 128 for line in row["events"].split("\n")), "invalid trace stream")
        mismatch = trace.first_difference(expected[key], row["events"].encode("ascii"))
        if mismatch is not None:
            issues[key] = mismatch
    return issues


def read(path, pin):
    require(trust.identity(pin), "invalid independent pin")
    data = storage.read_regular(Path(path).absolute(), LIMIT, "trace record")
    require(0 < len(data) <= LIMIT and trust.digest(data) == pin, "trace bytes differ from consumer pin")
    repository.scan_json(data, max_depth=8, max_string=LIMIT, ascii_only=False)
    record = repository.parse_json(data.decode("ascii"), "trace record", integer_only=True)
    require(canonical(record) == data, "noncanonical trace record")
    return record


def compare(first, repeat=None):
    """Side metadata is supplied independently by the consumer, outside the capture."""
    results = {}
    observations = []
    for side, supplied in (("first", first), ("repeat", repeat)):
        if side == "repeat" and supplied is None:
            break
        path, pin, kind, site = supplied
        require(kind in KINDS and trust.identity(site), "invalid collection context")
        record = read(path, pin)
        differences = inspect(record)
        results[side] = dict(pin=pin, reported_kind=kind, site=site, run=record["run"],
                             host=record["host"], differences=differences)
        observations.append(record)
    gaps, image_drift, disagreements = [], [], {}
    for side, result in results.items():
        if result["reported_kind"] != "physical":
            gaps.append(side + "_physical_unconfirmed")
        if result["differences"]:
            gaps.append(side + "_oracle_mismatch")
    if len(observations) == 1:
        gaps.append("repeat_unavailable")
    else:
        left, right = observations
        for field in ("run", "site"):
            if results["first"][field] == results["repeat"][field]:
                gaps.append("same_" + field)
        if left["compiler"] != right["compiler"]:
            gaps.append("compiler_drift")
        require(left["scope"] == right["scope"], "scope changed during comparison")
        for key, row in left["records"].items():
            other = right["records"][key]
            if row["image"] != other["image"]:
                image_drift.append(key)
            if row["events"] != other["events"]:
                a = row["events"].splitlines(keepends=True)
                b = other["events"].splitlines(keepends=True)
                position = next(i for i, (x, y) in enumerate(zip_longest(a, b)) if x != y)
                disagreements[key] = dict(index=position, first=a[position] if position < len(a) else None,
                                          repeat=b[position] if position < len(b) else None)
        if image_drift:
            gaps.append("image_drift")
        if disagreements:
            gaps.append("stream_mismatch")
    require(plan()[0] == observations[0]["scope"], "comparison scope changed")
    return dict(diagnostic_only=True, qualification="INCONCLUSIVE", hardware_authenticated=False,
                portability_established=False, scope=observations[0]["scope"], observations=results,
                gaps=gaps, changed_images=image_drift, disagreements=disagreements)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)
    sub.add_parser("capture").add_argument("run_id")
    comparison = sub.add_parser("compare")
    comparison.add_argument("first", nargs=4, metavar="INPUT")
    comparison.add_argument("repeat", nargs="*", metavar="REPEAT")
    args = cli.parse_args(argv)
    try:
        if args.action == "capture":
            result, differences = capture(args.run_id)
            status = 5 if differences else 0
        else:
            require(len(args.repeat) in (0, 4), "expected path, pin, kind and site for the repeat")
            result = compare(args.first, args.repeat or None)
            status = 5
        data = canonical(result)
        require(len(data) <= LIMIT, "oversized trace output")
    except (OSError, ValueError, RecursionError, RuntimeError, subprocess.SubprocessError):
        cli.exit(2, "Incomplete or invalid scalar repeat inputs or unavailable toolchain.\n")
    sys.stdout.buffer.write(data)
    return status


if __name__ == "__main__":
    sys.exit(main())
