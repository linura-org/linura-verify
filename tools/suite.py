"""Schedule the full suite's independent diagnostic builds on Linux."""

from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
import json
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
    import resource

    start, cpu = benchmark._clock()
    label = f"Group {number} [{job}] {RESPONSIBILITIES[number]}"
    print(f"{label} started", flush=True)
    outcome = "failed"
    try:
        yield
        outcome = "completed"
    finally:
        end, used = benchmark._clock()
        peak = max(resource.getrusage(who).ru_maxrss for who in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN))
        print(f"{label} {outcome} in {(end - start) / 1e9:.3f}s "
              f"cpu={(used - cpu) / 1e9:.3f}s process_peak_kib={peak}", flush=True)


# Declaration order is measurement order. Only these chains share outputs.
JOBS = {
    "cancellation": 7, "publication": 7, "queue": 7, "fifo": 7, "progress": 7, "i4": 6, "i6": 4, "admission": 6,
    "release": 6, "a1": 4, "cleanup": 7, "ownership": 7, "buffer": 7, "abi": 7, "parser": 7, "frames": 7, "sequences": 7,
    "lifetime": 7, "mutable": 7, "borrow": 7, "reborrow": 7, "allocation": 7, "gather": 7, "grid": 7, "platform": 6, "f4": 5, "f5": 5, "f6": 5, "stream": 7,
    "meter": 7, "monitor": 7, "prefix": 7, "rust": 3, "foundations": 2,
}
AFTER = {"release": ("admission",), "f4": ("a1",), "f5": ("f4",)}


# Upper observed seconds from two complete four-CPU runs, rounded up.
# Only scheduling uses these estimates. See docs/offline-schedule.md.
SECONDS = {
    "cancellation": 4, "publication": 6, "queue": 8, "fifo": 3, "progress": 4,
    "i4": 32, "i6": 57, "admission": 68, "release": 3, "a1": 407,
    "cleanup": 6, "ownership": 4, "buffer": 4, "abi": 5, "parser": 6, "frames": 5,
    "sequences": 5, "lifetime": 11, "mutable": 5, "borrow": 4, "reborrow": 4,
    "allocation": 5, "gather": 6, "grid": 5, "platform": 10, "f4": 14, "f5": 9,
    "f6": 22, "stream": 1, "meter": 2, "monitor": 1, "prefix": 6, "rust": 2, "foundations": 26,
}
SLOT_BYTES = 2 << 30
MAX_BYPASSES = 8


def capacity(cpus, memory, cgroup):
    """Use finite cgroup v2 ceilings when visible. Always permit serial progress."""
    try:
        for name in ("memory.max", "memory.high", "cpu.max"):
            path = cgroup / name
            if not path.exists():
                continue
            fields = path.read_text(encoding="ascii").split()
            if fields[0] == "max":
                continue
            if name == "cpu.max":
                cpus = min(cpus, int(fields[0]) // int(fields[1]))
            else:
                memory = min(memory, int(fields[0]))
    except (OSError, ValueError, IndexError, ZeroDivisionError):
        return 1
    return max(1, min(cpus, (memory - (512 << 20)) // SLOT_BYTES))


def workers():
    """Cap concurrent jobs independently of the compiler thread count."""
    value = os.environ.get("LINURA_VERIFY_JOBS", "3")
    require(value in ("1", "2", "3"), "LINURA_VERIFY_JOBS must be 1, 2 or 3")
    memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    return min(int(value), capacity(len(os.sched_getaffinity(0)), memory, Path("/sys/fs/cgroup")))


def memory_busy():
    """Avoid adding compilers during transient pressure. Never block the first job."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024 < SLOT_BYTES
    except (OSError, ValueError, IndexError):
        pass
    return True


def longest(groups, after, weights):
    """Remaining cost, including the job, along its longest dependency path."""
    pending = set(groups)
    require(pending and len(pending) == len(groups) and set(after) <= pending
            and weights.keys() == pending and all(type(n) is int and n > 0 for n in weights.values()),
            "invalid diagnostic schedule")
    for parents in after.values():
        require(len(set(parents)) == len(parents) and set(parents) <= pending,
                "invalid diagnostic prerequisite")
    cost = {}
    while pending:
        leaves = pending - {parent for child in pending for parent in after.get(child, ())}
        require(leaves, "cyclic diagnostic schedule")
        for group in leaves:
            tail = max((cost[child] for child in cost if group in after.get(child, ())), default=0)
            cost[group] = weights[group] + tail
        pending -= leaves
    return cost


def check_rows(rows, seen):
    """Reject partial or failed work before making prerequisites available."""
    require(type(rows) is list and rows, "missing diagnostic measurements")
    for row in rows:
        require(type(row) is dict and type(row.get("phase")) is str and row["phase"]
                and row["phase"] not in seen and row.get("outcome") == "completed"
                and type(row.get("details")) is dict
                and all(type(row.get(k)) is int and row[k] >= 0 for k in ("wall_ns", "cpu_ns")),
                "invalid diagnostic measurement")
        seen.add(row["phase"])


def overlap_ns(intervals):
    """Elapsed time with at least two active workers. Count each instant once."""
    events = [(tick, change) for start, stop in intervals for tick, change in ((start, 1), (stop, -1))]
    previous = active = overlap = 0
    for tick, change in sorted(events):
        if active >= 2:
            overlap += tick - previous
        active += change
        previous = tick
    return overlap


def schedule(groups, after, capacity, submit, completed, *, seconds=None, pressure=None, timed=False):
    """Dispatch a finite DAG. Never unlock a successor on failure."""
    require(not completed, "stale diagnostic results")
    require(type(capacity) is int and capacity > 0, "invalid diagnostic schedule")
    groups = tuple(groups)
    costs = dict.fromkeys(groups, 1) if seconds is None else seconds
    rank = longest(groups, after, costs)
    queue = list(groups)
    skipped = dict.fromkeys(groups, 0)
    running, durations, intervals = {}, {}, {}
    seen = set()
    started = monotonic_ns()
    backoffs = 0
    while queue or running:
        while queue and len(running) < capacity:
            ready = [name for name in queue if all(p in completed for p in after.get(name, ()))]
            if not ready:
                break
            if running and pressure is not None and pressure():
                backoffs += 1
                break
            # Protect the longest chain, but prefer a lighter companion when
            # two long builds overlap. Oldest waiters eventually take priority.
            busy = sum(costs[name] >= 30 for name, _ in running.values()) >= 2

            def priority(name):
                age = skipped[name] if skipped[name] >= MAX_BYPASSES else 0
                return (age, False, 0) if age else (0, busy and costs[name] < 30, rank[name])

            group = max(ready, key=priority)
            for name in ready:
                skipped[name] += 1
            dispatch = monotonic_ns()
            future = submit(group)
            require(future not in running, "duplicate diagnostic future")
            running[future] = group, dispatch
            queue.remove(group)
        require(running, "stalled diagnostic schedule")
        done, _ = wait(running, return_when=FIRST_COMPLETED)
        for future in [task for task in running if task in done]:
            group, dispatch = running.pop(future)
            name, rows, value, error = future.result()
            require(name == group, "mismatched diagnostic result")
            if error is not None:
                completed[group] = rows, value
                raise error
            check_rows(rows, seen)
            if group == "foundations":
                require(type(value) is bytes and 0 < len(value) <= native.MAX_PACKET, "missing foundational packet")
            elif timed:
                require(type(value) is tuple and len(value) == 2 and all(type(t) is int for t in value)
                        and dispatch <= value[0] <= value[1] <= monotonic_ns(), "invalid worker interval")
                intervals[group] = value
                value = None
            else:
                require(value is None, "unexpected diagnostic result")
            completed[group] = rows, value
            durations[group] = max(1, monotonic_ns() - dispatch)
    elapsed = max(1, monotonic_ns() - started)
    timing = dict(slots=capacity, pressure_waits=backoffs, elapsed_ns=elapsed,
                  critical_path_ns=max(longest(groups, after, durations).values()),
                  occupied_ns=sum(durations.values()), job_ns={name: durations[name] for name in groups})
    if timed:
        require(intervals.keys() == completed.keys(), "missing worker interval")
        timing["overlap_ns"] = overlap_ns(intervals.values())
    return timing


def _exercise(name, compiler, root, out, env):
    from tools import (a1, assurance, buffer_allocation, f4, f5, field_sequence, fifo_cancellation, fifo_checks,
                       fifo_progress, fixed_buffer, i4, i6, length_field, meter, meter_monitor,
                       meter_stream, owned_buffer, prefix_log, queue_schedule, release_checks,
                       shared_views, workgroup)

    from tools import (queue_publication, partial_buffer, buffer_abi, sequence_frames, helper_lifetime,
                       mutable_checks, span_reborrow, gather_numerics, platform_checks, f6)

    def run(*args, limit=None, cwd=root):
        return native.run_tool(args, env=env, cwd=cwd, limit=limit)

    def allocation():
        from tools import allocation_client
        buffer_allocation.exercise(out / "allocation", run, compiler=compiler, root=root)
        allocation_client.exercise(compiler, root, out / "handles", run)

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
        cargo = native.cargo_workspace(root, env, run)
        cargo.execute("fmt")
        cargo.execute("clippy")
        for profile in ("debug", "release"):
            cargo.execute(f"test.{profile}")
            cargo.execute(f"build.{profile}")
            binary = Path(env["CARGO_TARGET_DIR"]) / profile / native.PACKAGE
            native.check_corpus(f"Rust {profile}", run(binary, limit=native.CORPUS_BYTES))
        cargo.complete()

    actions = {
        "cancellation": lambda: fifo_cancellation.exercise(compiler, root, out / "fifo-cancellation", run),
        "publication": lambda: queue_publication.exercise(compiler, root, out / "queue-publication", run),
        "queue": lambda: queue_schedule.exercise(compiler, root, out / "observed-queue", run),
        "fifo": lambda: fifo_checks.exercise(compiler, root, out / "fifo-history"),
        "progress": lambda: fifo_progress.exercise(compiler, root, out / "fifo-progress"),
        "i4": implication, "i6": lambda: i6.exercise(compiler, run, out),
        "admission": admission, "release": release,
        "a1": lambda: a1.exercise(compiler, root, out, run),
        "cleanup": lambda: partial_buffer.exercise(compiler, root, out / "cleanup", run),
        "ownership": lambda: owned_buffer.exercise(compiler, root, out / "ownership", run),
        "buffer": lambda: fixed_buffer.exercise(compiler, root, out / "buffer", run),
        "abi": lambda: buffer_abi.exercise(compiler, root, out / "buffer-abi", run),
        "parser": lambda: length_field.exercise(compiler, root, out / "parser", run),
        "frames": lambda: sequence_frames.exercise(compiler, root, out / "sequence-frames", run),
        "sequences": lambda: field_sequence.exercise(compiler, root, out / "sequences", run, env),
        "lifetime": lambda: helper_lifetime.exercise(compiler, root, out / "lifetime", run),
        "mutable": lambda: mutable_checks.exercise(compiler, root, out / "mutable-views", run, env),
        "borrow": lambda: shared_views.exercise(compiler, root, out / "borrow", run, env),
        "reborrow": lambda: span_reborrow.exercise(compiler, root, out / "subloans", run, env),
        "allocation": allocation,
        "gather": lambda: gather_numerics.exercise(compiler, root, out / "gather-numerics", run),
        "grid": lambda: workgroup.exercise(compiler, root, out / "grid"),
        "platform": lambda: platform_checks.exercise(compiler, root, out),
        "f4": lambda: f4.exercise(compiler, root, out / "a1"),
        "f5": lambda: f5.exercise(compiler, root, out / "a1"),
        "f6": lambda: f6.exercise(compiler, root, out / "f6"),
        "stream": lambda: meter_stream.exercise(root, out / "meter-stream", run),
        "meter": lambda: meter.exercise(root, out / "meter", run),
        "monitor": lambda: meter_monitor.exercise(root, out / "meter-monitor", run),
        "prefix": lambda: prefix_log.exercise(compiler, root, out / "prefix-log", run),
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
            if group == "rust":
                local = dict(env, HOME=home, TMPDIR=home)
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


def prepare_objects(compiler, root, out):
    """Separate verified diagnostic restoration from fresh compilation and cold replay."""
    start, cpu = benchmark._clock()
    with benchmark.phase("diagnostic.objects") as details:
        snapshot = lean_reuse.prepare(compiler, root, out)
        mode = snapshot.origin if snapshot else "individual"
        details.update(mode=mode, objects=len(snapshot.objects) if snapshot else 0,
                       digest=snapshot.digest if snapshot else None)
    end, used = benchmark._clock()
    timing = dict(details, wall_ns=end - start, cpu_ns=used - cpu)
    print("Diagnostic preparation " + json.dumps(timing, sort_keys=True), flush=True)
    return snapshot


def exercise(compiler, root, out, env):
    slots = workers()
    snapshot = prepare_objects(compiler, root, out)
    benchmark.compilation(snapshot.origin if snapshot else "individual")
    completed = {}
    # Only the trusted single-threaded coordinator forks. The foundation
    # worker returns the original packet bytes after separate fresh replay.
    try:
        with lean_reuse.activate(snapshot), ProcessPoolExecutor(
                max_workers=slots, mp_context=multiprocessing.get_context("fork")) as pool:
            timing = schedule(JOBS, AFTER, slots,
                              lambda group: pool.submit(_worker, group, compiler, root, out, env), completed,
                              seconds=SECONDS, pressure=memory_busy)
    finally:
        benchmark.append_groups(completed[name][0] for name in JOBS if name in completed)
    require(completed.keys() == JOBS.keys(), "missing diagnostic result")
    print("Diagnostic schedule " + json.dumps(timing, sort_keys=True), flush=True)
    return completed["foundations"][1]
