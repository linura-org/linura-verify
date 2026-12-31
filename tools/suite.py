"""Schedule the full suite's independent diagnostic builds on Linux."""

from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
import multiprocessing
import os
from tempfile import TemporaryDirectory

from tools import benchmark, lean_reuse, native
from tools.repository import require

# Declaration order is measurement order. Only these chains share outputs.
GROUPS = (
    "queue", "fifo", "progress", "i4", "i6", "admission", "release", "a1",
    "ownership", "buffer", "parser", "sequences", "borrow", "allocation", "grid",
    "f4", "f5", "stream", "meter", "monitor", "prefix",
)
AFTER = {"release": ("admission",), "f4": ("a1",), "f5": ("f4",)}


def workers():
    """Bound compiler fanout even on hosts advertising many logical CPUs."""
    value = os.environ.get("LINURA_VERIFY_JOBS", "3")
    require(value in ("1", "2", "3"), "LINURA_VERIFY_JOBS must be 1, 2 or 3")
    return min(int(value), len(os.sched_getaffinity(0)))


def schedule(groups, after, capacity, submit):
    """Prioritize longer chains. Never unlock a successor on failure."""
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
    completed = {}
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
            name, rows = future.result()
            require(name == group, "mismatched diagnostic result")
            completed[group] = rows
    return [completed[group] for group in groups]


def _exercise(name, compiler, root, out, env):
    from tools import (a1, assurance, buffer_allocation, f4, f5, field_sequence, fifo_checks,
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

    actions = {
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
    }
    require(tuple(actions) == GROUPS, "diagnostic inventory drift")
    actions[name]()


def _worker(group, compiler, root, out, env):
    with TemporaryDirectory(dir=out) as home:
        local = dict(env, HOME=home, TMPDIR=home, CARGO_HOME=home + "/cargo",
                     CARGO_TARGET_DIR=home + "/target")
        return group, benchmark.collect(_exercise, group, compiler, root, out, local)


def exercise(compiler, root, out, env):
    slots = workers()
    snapshot = lean_reuse.prepare(compiler, root, out)
    # The single-threaded coordinator forks before any worker runs. No object
    # paths or build results are accepted back from the jobs for reuse.
    with lean_reuse.activate(snapshot), ProcessPoolExecutor(
            max_workers=slots, mp_context=multiprocessing.get_context("fork")) as pool:
        groups = schedule(GROUPS, AFTER, slots,
                          lambda group: pool.submit(_worker, group, compiler, root, out, env))
    benchmark.append_groups(groups)
