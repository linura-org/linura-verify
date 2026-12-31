"""Schedule the full suite's independent diagnostic builds on Linux."""

from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns

from tools import benchmark, lean_reuse, native
from tools.repository import require

RESPONSIBILITIES = {
    1: "Repository consistency, documentation and Python tests",
    2: "Lean foundational proofs",
    3: "Rust compilation, formatting, linting and tests",
    4: "Source correspondence and extraction",
    5: "Compiler lowering and composition",
    6: "Admission, policy and trust verification",
    7: "Parser, buffer, concurrency and persistence experiments",
    8: "Independent replay, recovery and integration checks",
}


@contextmanager
def track(number, job):
    start = monotonic_ns()
    label = f"Group {number} [{job}] {RESPONSIBILITIES[number]}"
    print(f"{label} started", flush=True)
    outcome = "failed"
    try:
        yield
        outcome = "completed"
    finally:
        print(f"{label} {outcome} in {(monotonic_ns() - start) / 1e9:.3f}s", flush=True)


# Declaration order is measurement order. Only these chains share outputs.
JOBS = {
    "cancellation": 7, "queue": 7, "fifo": 7, "progress": 7, "i4": 6, "i6": 4, "admission": 6,
    "release": 6, "a1": 4, "ownership": 7, "buffer": 7, "parser": 7, "sequences": 7,
    "borrow": 7, "allocation": 7, "grid": 7, "f4": 5, "f5": 5, "stream": 7,
    "meter": 7, "monitor": 7, "prefix": 7, "rust": 3, "foundations": 2,
}
AFTER = {"release": ("admission",), "f4": ("a1",), "f5": ("f4",)}


def workers():
    """Bound compiler fanout even on hosts advertising many logical CPUs."""
    value = os.environ.get("LINURA_VERIFY_JOBS", "3")
    require(value in ("1", "2", "3"), "LINURA_VERIFY_JOBS must be 1, 2 or 3")
    return min(int(value), len(os.sched_getaffinity(0)))


def schedule(groups, after, capacity, submit, completed):
    """Prioritize longer chains. Never unlock a successor on failure."""
    require(not completed, "stale diagnostic results")
    groups = tuple(groups)
    pending = set(groups)
    require(capacity > 0 and len(pending) == len(groups) and set(after) <= pending,
            "invalid diagnostic schedule")
    depth = {}
    while pending:
        leaves = pending - {parent for child in pending for parent in after.get(child, ())}
        require(leaves, "cyclic diagnostic schedule")
        for group in leaves:
            require(set(after.get(group, ())) <= set(groups), "unknown diagnostic prerequisite")
            depth[group] = 1 + max((depth[child] for child in depth if group in after.get(child, ())), default=0)
        pending -= leaves
    queue = sorted(groups, key=depth.get, reverse=True)
    running = {}
    while queue or running:
        for group in queue.copy():
            if len(running) >= capacity:
                break
            if all(parent in completed for parent in after.get(group, ())):
                future = submit(group)
                require(future not in running, "duplicate diagnostic future")
                running[future] = group
                queue.remove(group)
        require(running, "stalled diagnostic schedule")
        done, _ = wait(running, return_when=FIRST_COMPLETED)
        for future in done:
            group = running.pop(future)
            name, rows, value, error = future.result()
            require(name == group, "mismatched diagnostic result")
            completed[group] = rows, value
            if error is not None:
                raise error


def _exercise(name, compiler, root, out, env):
    from tools import (a1, assurance, buffer_allocation, f4, f5, field_sequence, fifo_cancellation, fifo_checks,
                       fifo_progress, fixed_buffer, i4, i6, length_field, meter, meter_monitor,
                       meter_stream, owned_buffer, prefix_log, queue_schedule, release_checks,
                       shared_views, workgroup)

    def run(*args, limit=None, cwd=root):
        return native.run_tool(args, env=env, cwd=cwd, limit=limit)

    def implication():
        with benchmark.phase("i4.implication"):
            i4.exercise(compiler)

    def admission():
        with benchmark.phase("j1.admission"):
            assurance.run(compiler, root, out / "assurance", native.run_tool)

    def release():
        with benchmark.phase("s4.coverage"):
            release_checks.exercise(compiler, root, out / "assurance")

    def rust():
        run("cargo", "fmt", "--all", "--", "--check")
        run("cargo", "clippy", "--frozen", "--workspace", "--all-targets", "--", "-D", "warnings")
        for profile in ("debug", "release"):
            flags = ["--release"] if profile == "release" else []
            run("cargo", "test", "--workspace", "--frozen", *flags)
            run("cargo", "build", "--workspace", "--frozen", *flags)
            binary = Path(env["CARGO_TARGET_DIR"]) / profile / native.PACKAGE
            native.check_corpus(f"Rust {profile}", run(binary, limit=native.CORPUS_BYTES))

    actions = {
        "cancellation": lambda: fifo_cancellation.exercise(compiler, root, out / "fifo-cancellation"),
        "queue": lambda: queue_schedule.exercise(compiler, root, out / "observed-queue", run),
        "fifo": lambda: fifo_checks.exercise(compiler, root, out / "fifo-history"),
        "progress": lambda: fifo_progress.exercise(compiler, root, out / "fifo-progress"),
        "i4": implication, "i6": lambda: i6.exercise(compiler, run, out),
        "admission": admission, "release": release,
        "a1": lambda: a1.exercise(compiler, root, out, run),
        "ownership": lambda: owned_buffer.exercise(compiler, root, out / "ownership", run),
        "buffer": lambda: fixed_buffer.exercise(compiler, root, out / "buffer", run),
        "parser": lambda: length_field.exercise(compiler, root, out / "parser", run),
        "sequences": lambda: field_sequence.exercise(compiler, root, out / "sequences", run),
        "borrow": lambda: shared_views.exercise(compiler, root, out / "borrow", run, env),
        "allocation": lambda: buffer_allocation.exercise(out / "allocation", run),
        "grid": lambda: workgroup.exercise(compiler, root, out / "grid"),
        "f4": lambda: f4.exercise(compiler, root, out / "a1"),
        "f5": lambda: f5.exercise(compiler, root, out / "a1"),
        "stream": lambda: meter_stream.exercise(root, out / "meter-stream", run),
        "meter": lambda: meter.exercise(root, out / "meter", run),
        "monitor": lambda: meter_monitor.exercise(root, out / "meter-monitor", run),
        "prefix": lambda: prefix_log.exercise(compiler, root, out / "prefix-log"),
        "rust": rust,
        "foundations": lambda: native.proof_commands(compiler, root / "lean", out, "check"),
    }
    require(tuple(actions) == tuple(JOBS), "diagnostic inventory drift")
    return actions[name]()


def _worker(group, compiler, root, out, env):
    rows = []
    try:
        with benchmark.collect(rows), track(JOBS[group], group), TemporaryDirectory(dir=out) as home:
            local = dict(env, HOME=home, TMPDIR=home, CARGO_HOME=home + "/cargo",
                         CARGO_TARGET_DIR=home + "/target")
            # Producer and replay are outside the diagnostic reuse scope.
            if group == "foundations":
                with lean_reuse.activate(None):
                    data = _exercise(group, compiler, root, out, local)
            else:
                _exercise(group, compiler, root, out, local)
                data = None
        return group, rows, data, None
    except BaseException as error:
        return group, rows, None, error


def exercise(compiler, root, out, env):
    slots = workers()
    snapshot = lean_reuse.prepare(compiler, root, out)
    benchmark.compilation(snapshot.origin if snapshot else "individual")
    completed = {}
    # Only the trusted single-threaded coordinator forks. The foundation
    # worker returns the original packet bytes after separate fresh replay.
    try:
        with lean_reuse.activate(snapshot), ProcessPoolExecutor(
                max_workers=slots, mp_context=multiprocessing.get_context("fork")) as pool:
            schedule(JOBS, AFTER, slots,
                     lambda group: pool.submit(_worker, group, compiler, root, out, env), completed)
    finally:
        benchmark.append_groups(completed[name][0] for name in JOBS if name in completed)
    require(completed.keys() == JOBS.keys(), "missing diagnostic result")
    data = completed["foundations"][1]
    require(type(data) is bytes and 0 < len(data) <= native.MAX_PACKET, "missing foundational packet")
    return data
