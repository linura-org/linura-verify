"""I1 diagnostic measurements for the offline build. Never consumed by replay."""

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
import os
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic_ns, process_time_ns

from tools.repository import ROOT, require, unique_object
from tools.replay import identity

FORMAT = "linura-verify.benchmark/v1"
MAX_RUNS = 100
MIN_P95 = 20
_active = ContextVar("measurements", default=None)


def _clock():
    # Linux accounts for terminated, waited-for descendants. ru_maxrss is
    # a lifetime high-water mark and cannot be differenced between phases.
    import resource

    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = process_time_ns() + round((children.ru_utime + children.ru_stime) * 1_000_000_000)
    return monotonic_ns(), cpu


@contextmanager
def phase(name, **details):
    """Capture only named build operations. Never change an exception or verdict."""
    rows = _active.get()
    if rows is None:
        yield details
        return
    row = dict(phase=name, details=details, outcome="failed")
    rows.append(row)
    wall, cpu = _clock()
    try:
        yield details
    except (subprocess.TimeoutExpired, TimeoutError):
        row["outcome"] = "timeout"
        raise
    except KeyboardInterrupt:
        row["outcome"] = "interrupted"
        raise
    else:
        row["outcome"] = "completed"
    finally:
        end, used = _clock()
        row.update(wall_ns=end - wall, cpu_ns=used - cpu)


@contextmanager
def collect(rows):
    """Do not append to an inherited snapshot of the coordinator's measurements."""
    token = _active.set(rows)
    try:
        yield
    finally:
        _active.reset(token)


def compilation(mode):
    rows = _active.get()
    if rows is not None:
        require(rows and rows[0]["phase"] == "suite" and "diagnostic_build" not in rows[0]["details"],
                "unexpected diagnostic build measurement")
        rows[0]["details"]["diagnostic_build"] = mode


def append_groups(groups):
    rows = _active.get()
    if rows is not None:
        for group in groups:
            rows.extend(group)


def workload(root):
    """Include producer, checker, workload and harness changes even with identical proof bytes."""
    paths = [root / name for name in ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "lean-toolchain",
                                      "ARCHITECTURE.md", "ROADMAP.md", "docs/qualification.md")]
    for folder, suffixes in (("tools", {".py", ".sha256"}), ("lean", {".lean", ".toml", ".rs"}), ("contracts", {".json"}),
                             ("crates", {".rs", ".toml", ".lean"}), ("profiles", {".rs", ".c"}), ("examples", {".py"})):
        paths.extend(p for p in (root / folder).rglob("*") if p.suffix in suffixes)
    inputs = {}
    for path in paths:
        require(path.resolve() == path and path.is_file(), "unexpected benchmark input")
        with path.open("rb") as stream:
            digest = sha256()
            for block in iter(lambda: stream.read(65536), b""):
                digest.update(block)
        inputs[path.relative_to(root).as_posix()] = digest.digest()
    return identity(inputs)


def environment(lean, rust):
    # No machine names, absolute paths, credentials or producer output.
    from tools.suite import workers

    return dict(suite_workers=workers(), object_cache_enabled=bool(os.environ.get("LINURA_VERIFY_OBJECTS")),
                workload=workload(ROOT), lean=lean[0], lean_archive=lean[1], rust=rust,
                python=platform.python_version(), kernel=platform.release(), arch=platform.machine(),
                available_cpus=len(os.sched_getaffinity(0)), page_size=os.sysconf("SC_PAGE_SIZE"),
                physical_pages=os.sysconf("SC_PHYS_PAGES"), parallel_runs=1, archive="cache_required",
                workspace="fresh", os_cache="uncontrolled")


def sample(run, host, emit):
    """Run the same native checks once in a fresh interpreter, including cleanup."""
    import resource

    rows = []
    token = _active.set(rows)
    try:
        with phase("suite"):
            run()
            if "workload" in host:
                require(workload(ROOT) == host["workload"], "benchmark inputs changed during run")
    finally:
        _active.reset(token)
        peak = max(resource.getrusage(who).ru_maxrss for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
        emit(dict(format=FORMAT, environment=host, max_process_rss_kib=peak, measurements=rows))


def distribution(values):
    ordered = sorted(values)
    size = len(ordered)
    # Nearest rank. Below 20 observations the upper tail is too sparse.
    return dict(median=median(ordered), p95=ordered[(95 * size - 1) // 100] if size >= MIN_P95 else None)


def comparable(value):
    # Python equality alone equates true with 1 and 1.0.
    return json.dumps(value, sort_keys=True, allow_nan=False)


def summarize(samples):
    """Keep unlike inputs and failures out of latency comparisons."""
    require(0 < len(samples) <= MAX_RUNS, "invalid sample count")

    reference = samples[0]
    phases = {}
    for index, sample_row in enumerate(samples):
        require(sample_row["format"] == FORMAT
                and comparable(sample_row["environment"]) == comparable(reference["environment"]),
                "benchmark environment changed")
        rows = sample_row["measurements"]
        require(rows and rows[0]["phase"] == "suite", "missing suite measurement")
        require(type(sample_row["max_process_rss_kib"]) is int and sample_row["max_process_rss_kib"] > 0,
                "invalid memory observation")
        seen = set()
        for row in rows:
            name = row["phase"]
            require(type(name) is str and name and name not in seen and row["outcome"] == "completed",
                    "duplicate or incomplete measurement")
            seen.add(name)
            for key in ("cpu_ns", "wall_ns"):
                require(type(row[key]) is int and row[key] >= 0, "invalid duration")
            if index:
                require(name in phases and comparable(phases[name][0]["details"]) == comparable(row["details"]),
                        "benchmark scope or work changed")
            phases.setdefault(name, []).append(row)
        require([r["phase"] for r in rows] == list(phases), "incomplete or reordered benchmark repetition")
    return dict(format=FORMAT, runs=len(samples), environment=reference["environment"],
                max_process_rss_kib=distribution([s["max_process_rss_kib"] for s in samples]),
                phases={name: {key: distribution([r[key] for r in rows]) for key in ("wall_ns", "cpu_ns")}
                        for name, rows in phases.items()})


def measure_child(name, details, callback, *args):
    """Measure one task inside its own process. Return failures with their timings."""
    rows = []
    token = _active.set(rows)
    try:
        try:
            with phase(name, **details):
                value = callback(*args)
        except Exception as error:
            return rows, None, error
        return rows, value, None
    finally:
        _active.reset(token)


def join_child(name, result):
    """Append after the foreground callback irrespective of completion order."""
    rows, value, error = result
    require(len(rows) == 1 and rows[0]["phase"] == name, "wrong measurement from child")
    if _active.get() is not None:
        _active.get().extend(rows)
    if error is not None:
        raise error
    require(rows[0]["outcome"] == "completed", "incomplete child measurement")
    return value


def validate_parser(observed):
    from tools import length_field, trust

    phases = ("parser.model", "parser.rust", "parser.controls")
    require(set(phases) <= observed.keys(), "missing field parser measurements")
    scope = observed[phases[0]]
    require(type(scope) is dict and set(scope) == {"subject", "corpus", "expected", "cases"}
            and type(scope["cases"]) is int and scope["cases"] == length_field.CASE_COUNT
            and all(trust.identity(scope[k]) for k in ("subject", "corpus", "expected"))
            and all(comparable(observed[name]) == comparable(scope) for name in phases[1:]),
            "inconsistent field parser measurements")


def validate_run(record, *, live=True):
    """Validate a recorded baseline. Fresh workers must also match this host."""
    from tools import cargo_offline, h1, scaling

    summarize([record])
    observed = {row["phase"]: row["details"] for row in record["measurements"]}
    required = {"e1.traces", "e1.rust", "a6.extract", "a6.corpus", "a6.replay",
                "suite", "i4.implication", "i4.matrix", "i5.history", "j1.admission", "m0.produce_tests", "m0.replay_tests", "m0.cold", "r0.cold", "r0.plan",
                "r0.direct_store", "r0.stored", "r0.migrate", "r0.evaluate", "a1.produce", "a1.replay",
                "a2.produce", "a2.replay", "a3.replay", "a3.integration", "f1.lower", "f1.replay", "f2.lower", "f2.mutations",
                "a4.extract", "a4.replay", "a5.extract", "a5.replay", "a5.corpus", "f3.calls", "f3.mutations", "f3.replay",
                "q14.interrupted", "q14.revoked", "q14.false_result", "s4.coverage"}
    required.update(("f4.lower", "f4.controls", "f4.replay"))
    require(required <= observed.keys(), "missing baseline phase")
    from tools import cold
    cold.validate(record["measurements"])
    preparation = observed.get("diagnostic.objects", {})
    mode = preparation.get("mode")
    require(mode in ("individual", "compiled", "restored") and mode == observed["suite"].get("diagnostic_build")
            and type(preparation.get("objects")) is int and "digest" in preparation and
            ((mode == "individual" and preparation["objects"] == 0 and preparation["digest"] is None)
             or (mode != "individual" and preparation["objects"] == 4 and
                 isinstance(preparation["digest"], str) and len(preparation["digest"]) == 64
                 and all(c in "0123456789abcdef" for c in preparation["digest"]))),
            "inconsistent diagnostic object preparation")
    from tools import partial_buffer
    partial_buffer.validate(observed)
    cargo = [row for row in record["measurements"] if row["phase"].startswith("cargo.")]
    cargo_offline.validate_records(cargo, cargo_offline.input_fingerprint(ROOT))
    from tools import owned_buffer
    owned_buffer.validate(observed)
    from tools import owner_move, owner_program
    owner_program.validate(observed)
    owner_move.validate(observed)
    from tools import cleanup_adequacy, guard_program
    guard_program.validate(observed)
    cleanup_adequacy.validate(observed)
    from tools import fixed_buffer
    fixed_buffer.validate(observed)
    from tools import buffer_adequacy
    buffer_adequacy.validate(observed)
    from tools import buffer_program
    buffer_program.validate(observed)
    from tools import spec_mutations
    spec_mutations.validate(observed)
    from tools import scan_adequacy
    scan_adequacy.validate(observed)
    from tools import buffer_abi
    buffer_abi.validate(observed)
    validate_parser(observed)
    from tools import slice_source
    slice_source.validate(observed)
    from tools import field_demand
    field_demand.validate(observed)
    from tools import frame_limit, sequence_frames
    sequence_frames.validate(observed)
    frame_limit.validate(observed)
    from tools import field_sequence
    field_sequence.validate(observed)
    from tools import result_patterns
    result_patterns.validate(observed)
    from tools import terminal_wire
    terminal_wire.validate(observed)
    from tools import field_wire
    field_wire.validate(observed)
    from tools import limited_binding
    limited_binding.validate(observed)
    from tools import sequence_program
    sequence_program.validate(observed)
    from tools import linked_scanner, ingest
    linked_scanner.validate(observed)
    ingest.validate(observed)
    from tools import buffered_scanner
    buffered_scanner.validate(observed)
    from tools import whole_append
    from tools import frame_transfer
    whole = whole_append.validate(observed)
    frame_transfer.validate(observed, whole)
    from tools import helper_lifetime
    helper_lifetime.validate(observed)
    from tools import mutable_checks
    mutable_checks.validate(observed)
    from tools import pair_program
    pair_program.validate(observed)
    from tools import span_copy
    span_copy.validate(observed)
    from tools import mutable_lifetime
    mutable_lifetime.validate(observed)
    from tools import shared_views
    shared_views.validate(observed)
    from tools import mixed_loans
    mixed_loans.validate(observed)
    from tools import span_reborrow
    span_reborrow.validate(observed)
    from tools import view_program
    view_program.validate(observed)
    from tools import reborrow_source_map
    reborrow_source_map.validate(observed)
    from tools import buffer_allocation
    buffer_allocation.validate(observed)
    buffer_allocation.validate_meter(observed)
    from tools import allocation_client
    allocation_client.validate(observed)
    for case in ("baseline", "shared", "private", "unchanged"):
        require({f"q14.{case}.{kind}" for kind in ("selective", "full")} <= observed.keys(),
                "missing differential measurement")
    from tools import impact
    impact.validate(observed)
    from tools import f5
    f5.validate(observed)
    from tools import f6
    f6.validate(observed)
    from tools import f9
    f9.validate(observed)
    from tools import proof_coverage
    proof_coverage.validate(observed)
    from tools import composition_coverage
    composition_coverage.validate(observed)
    from tools import proof_nodes, proof_scope
    proof_nodes.validate(observed)
    proof_scope.validate(observed)
    validate_conformance(observed)
    from tools import i7
    i7.validate(observed)
    context = observed["r0.direct_store"]
    from tools import trust
    comparison = observed.get("s4.reproduction")
    require(type(comparison) is dict and trust.identity(comparison.get("report"))
            and all(comparable(comparison.get(k)) == comparable(context[k]) for k in ("entries", "plan", "packet")),
            "inconsistent Q01 comparison")
    from tools import flow_coverage
    flow_coverage.validate(observed)
    from tools import portable_checks
    portable_checks.validate(observed)
    require("a7.proofs" in observed and "a7.rust" in observed
            and comparable(observed["a7.proofs"]) == comparable(observed["a7.rust"])
            and observed["a7.proofs"].get("cases") == 1024, "incomplete A7 checks")
    from tools import a7
    a7.validate(observed)
    from tools import fifo_cancellation
    fifo_cancellation.validate(observed)
    from tools import observed_cancellation
    observed_cancellation.validate(observed)
    from tools import queue_publication
    queue_publication.validate(observed)
    from tools import queue_schedule
    queue_schedule.validate(observed)
    from tools import fifo_checks
    fifo_checks.validate_measurement(observed)
    from tools import fifo_progress
    fifo_progress.validate_measurement(observed)
    for name in ("r0.cold", "r0.stored", "r0.migrate", "r0.evaluate"):
        require(all(observed[name][key] == context[key] for key in ("plan", "packet", "proof_bytes")),
                "inconsistent R0 measurement")
    from tools import trust_path_checks
    trust_path_checks.validate(observed)
    from tools import meter_target
    meter_target.validate(observed)
    from tools import meter_stream
    meter_stream.validate(observed)
    from tools.construction_checks import validate_measurement
    validate_measurement(observed)
    from tools import meter_monitor
    meter_monitor.validate(observed)
    from tools import decoder_checks
    decoder_checks.validate_measurement(observed)
    from tools import image_imports
    image_imports.validate(observed)
    from tools import trust_refinement
    trust_refinement.validate(observed)
    require(observed["r0.plan"]["plan"] == context["plan"]
            and observed["m0.cold"]["packet"] == context["packet"]
            and observed["r0.stored"]["manifest_bytes"] == context["manifest_bytes"],
            "baseline inputs changed")
    from tools import gather_numerics
    gather_numerics.validate(observed)
    from tools import workgroup
    workgroup.validate(observed)
    from tools import platform_checks
    platform_checks.validate(observed)
    from tools import graph_checks
    graph_checks.validate(observed)
    from tools import prefix_log
    prefix_log.validate(observed)
    from tools import log_adequacy
    log_adequacy.validate(observed)
    from tools import log_retry
    log_retry.validate(observed)
    from tools import replicated_retry
    replicated_retry.validate(observed)
    from tools import distributed_protocol
    distributed_protocol.validate(observed)
    scaling.validate(observed)
    from tools import d3
    d3.validate(observed)
    from tools import d4
    d4.validate(observed)
    validate_resources(observed)
    from tools import execution_traces, scalar_pairs
    scalar_pairs.validate(observed)
    execution_traces.validate(observed, record["environment"], live=live)
    from tools import relay_contracts
    relay_contracts.validate(observed)
    h1.validate(observed)
    from tools import h2
    h2.validate(observed)
    from tools import h3, h4
    h3.validate(observed)
    h4.validate(observed)
    from tools import measurement_scope
    measurement_scope.validate(observed)
    validate_calibration(record, live=live)


def validate_calibration(record, *, live):
    """Keep calibration validation mandatory and offline CLI output machine-readable."""
    from tools import h5_calibration

    calibration = json.dumps(h5_calibration.report(record), sort_keys=True)
    if live:
        print("H5 calibration " + calibration, flush=True)


def validate_resources(observed):
    for profile in ("d1", "d2"):
        controls, replay = profile + ".controls", profile + ".replay"
        require({controls, replay} <= observed.keys(), f"missing {profile.upper()} resource checks")
        expected = dict(checker=observed[controls]["checker"], entries=observed["a5.replay"]["entries"],
                        subject=observed["f3.replay"]["subject"], image=observed["f3.replay"]["image"])
        require(comparable(observed[replay]) == comparable(expected)
                and expected["subject"] == observed["a5.replay"]["subject"], f"{profile.upper()} measurement scope changed")
    require(observed["d1.controls"]["checker"] != observed["d2.controls"]["checker"],
            "shared identity for different resource checkers")


def _worker():
    """Separate the bounded diagnostic record from stdout and stderr."""
    with TemporaryFile() as stream:
        fd = stream.fileno()
        result = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/native.py"), "sample", str(fd)],
                                cwd=ROOT, pass_fds=(fd,))
        stream.seek(0)
        data = stream.read((1 << 20) + 1)
        require(len(data) <= 1 << 20, "oversized benchmark sample")
        return result, data


def validate_count(count):
    require(type(count) is int and 1 <= count <= MAX_RUNS, f"benchmark runs must be between 1 and {MAX_RUNS}")


def validate_conformance(observed):
    require(observed.get("i6.conformance") == dict(histories=2, proved=6, refuted=2)
            and observed.get("i6.controls") == dict(entries=5)
            and observed.get("i6.mapping") == dict(programs=3, cases=83),
            "missing or incomplete I6 measurement")


def validated_series(count, *, expected_environment=None, required_phases=(), expected_details=None):
    """Fresh process per native suite, including the single pass in make check."""
    validate_count(count)
    required = frozenset(required_phases)
    samples = []
    for index in range(1, count + 1):
        result, data = _worker()
        if data:
            record = json.loads(data, object_pairs_hook=unique_object)
            print("I1 sample " + json.dumps(dict(record, run=index), sort_keys=True), flush=True)
            samples.append(record)
        result.check_returncode()
        require(len(samples) == index, "missing benchmark sample")
        validate_run(record)
        if expected_environment is not None:
            require(comparable(record["environment"]) == comparable(expected_environment),
                    "benchmark environment differs from budget")
        if required:
            require(required <= {row["phase"] for row in record["measurements"]}, "missing budgeted phase")
        if expected_details is not None:
            observed = {row["phase"]: row["details"] for row in record["measurements"]
                        if row["phase"] in expected_details}
            require(comparable(observed) == comparable(expected_details),
                    f"phase details differ from budget in run {index}")
        # Stop on the first change instead of spending the remaining run budget.
        if index > 1:
            summarize([samples[0], record])
    summary = summarize(samples)
    print("I1 summary " + json.dumps(summary, sort_keys=True), flush=True)
    return summary, samples


def series(count, *, expected_environment=None, required_phases=()):
    summary, samples = validated_series(count, expected_environment=expected_environment, required_phases=required_phases)
    return summary, max(row["max_process_rss_kib"] for row in samples)
