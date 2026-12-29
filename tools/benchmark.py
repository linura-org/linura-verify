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
from time import monotonic_ns, process_time_ns

from tools.repository import ROOT, require, unique_object

FORMAT = "linura-verify.benchmark/v1"
MAX_RUNS = 100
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


def environment(lean, rust):
    # No machine names, absolute paths, credentials or producer output.
    files = ("benchmark", "native", "trust_checks", "a1", "q14", "incremental")
    code = sha256()
    for name in files:
        code.update(sha256((ROOT / "tools" / f"{name}.py").read_bytes()).digest())
    return dict(workload=code.hexdigest(), lean=lean[0], lean_archive=lean[1], rust=rust,
                python=platform.python_version(), kernel=platform.release(), arch=platform.machine(),
                available_cpus=len(os.sched_getaffinity(0)), page_size=os.sysconf("SC_PAGE_SIZE"),
                physical_pages=os.sysconf("SC_PHYS_PAGES"), parallel_runs=1, archive="cached",
                workspace="fresh", os_cache="uncontrolled")


def sample(run, host, emit):
    """Run the same native checks once in a fresh interpreter, including cleanup."""
    import resource

    rows = []
    token = _active.set(rows)
    try:
        with phase("suite"):
            run()
    finally:
        _active.reset(token)
        peak = max(resource.getrusage(who).ru_maxrss for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
        emit(dict(format=FORMAT, environment=host, max_process_rss_kib=peak, measurements=rows))


def distribution(values):
    ordered = sorted(values)
    size = len(ordered)
    # Nearest rank. Below 20 observations the upper tail is too sparse.
    return dict(median=median(ordered), p95=ordered[(95 * size - 1) // 100] if size >= 20 else None)


def summarize(samples):
    """Keep unlike inputs and failures out of latency comparisons."""
    require(0 < len(samples) <= MAX_RUNS, "invalid sample count")
    reference = samples[0]
    phases = {}
    for index, sample_row in enumerate(samples):
        require(sample_row["format"] == FORMAT and sample_row["environment"] == reference["environment"],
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
                require(name in phases and phases[name][0]["details"] == row["details"],
                        "benchmark scope or work changed")
            phases.setdefault(name, []).append(row)
        require(seen == phases.keys(), "incomplete benchmark repetition")
    return dict(format=FORMAT, runs=len(samples),
                max_process_rss_kib=distribution([s["max_process_rss_kib"] for s in samples]),
                phases={name: {key: distribution([r[key] for r in rows]) for key in ("wall_ns", "cpu_ns")}
                        for name, rows in phases.items()})


def series(count):
    """Child stdout carries one diagnostic record. All build logs go to stderr."""
    require(1 <= count <= MAX_RUNS, "benchmark runs must be between 1 and 100")
    samples = []
    for index in range(1, count + 1):
        result = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/native.py"), "sample"],
                                cwd=ROOT, stdout=subprocess.PIPE)
        if result.stdout:
            record = json.loads(result.stdout, object_pairs_hook=unique_object)
            print("I1 sample " + json.dumps(dict(record, run=index), sort_keys=True), flush=True)
            samples.append(record)
        result.check_returncode()
        require(len(samples) == index, "missing benchmark sample")
    print("I1 summary " + json.dumps(summarize(samples), sort_keys=True), flush=True)
