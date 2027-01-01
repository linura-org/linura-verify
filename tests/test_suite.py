"""Diagnostic scheduling must preserve the whole suite, including failures."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, suite  # noqa: E402


def row(name):
    return dict(phase=name, details={}, outcome="completed", wall_ns=10, cpu_ns=8)


def finished(name):
    result = Future()
    result.set_result((name, [row(name)], b"packet" if name == "foundations" else None, None))
    return result


class Scheduler(unittest.TestCase):
    def test_worker_overlap_excludes_wait_and_does_not_double_count_three_slots(self):
        self.assertEqual(suite.overlap_ns([(1, 4), (4, 6), (7, 9)]), 0)
        self.assertEqual(suite.overlap_ns([(3, 5), (1, 7), (2, 6)]), 4)
        self.assertEqual(suite.overlap_ns([(4, 9), (0, 3), (2, 5)]), 2)
        for invalid in (None, (True, 1), (12, 10), (0, 2), (10, 2**64), b"packet"):
            task = Future()
            task.set_result(("probe", [row("probe")], invalid, None))
            with self.subTest(value=invalid), self.assertRaisesRegex(ValueError, "worker interval"):
                suite.schedule(("probe",), {}, 1, lambda _: task, {}, timed=True)

    def test_inventory_and_dependencies(self):
        order = []

        def submit(name):
            order.append(name)
            return finished(name)

        results = {}
        suite.schedule(suite.JOBS, suite.AFTER, 1, submit, results)
        self.assertEqual(len(order), 34)
        self.assertEqual({name: suite.JOBS[name] for name in ('publication', 'cleanup', 'abi', 'frames', 'lifetime', 'mutable', 'reborrow', 'gather', 'platform', 'f6')},
                         {'publication': 7, 'cleanup': 7, 'abi': 7, 'frames': 7, 'lifetime': 7, 'mutable': 7, 'reborrow': 7, 'gather': 7, 'platform': 6, 'f6': 5})
        self.assertEqual(order[0], "a1")
        self.assertCountEqual(order, suite.JOBS)
        self.assertEqual(set(suite.JOBS.values()), set(range(2, 8)))
        self.assertEqual(set(suite.RESPONSIBILITIES), set(range(1, 9)))
        self.assertEqual(results, {name: ([row(name)], b"packet" if name == "foundations" else None)
                                   for name in suite.JOBS})
        for before, after in (("a1", "f4"), ("f4", "f5"), ("admission", "release")):
            self.assertLess(order.index(before), order.index(after))

    def test_real_overlap_and_deterministic_collection(self):
        barrier = Barrier(2, timeout=5)
        first = Future()

        def run(name):
            barrier.wait()
            if name == "a":
                first.result(timeout=5)
            else:
                first.set_result(True)
            return name, [row(name)], None, None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = {}
            suite.schedule(("a", "b"), {}, 2, lambda name: pool.submit(run, name), result)
        self.assertEqual([result[name][0] for name in ("a", "b")], [[row("a")], [row("b")]])

    def test_invalid_graph_rejected_before_submission(self):
        for groups, prerequisites in ((("a", "a"), {}), (("a",), {"a": ("b",)}),
                                      (("a",), {"b": ()}), (("a", "b"), {"a": ("b",), "b": ("a",)})):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                suite.schedule(groups, prerequisites, 1, self.fail, {})

    def test_failure_does_not_unlock_successors(self):
        for error in (TimeoutError(), RuntimeError("worker died")):
            def submit(name):
                self.assertEqual(name, "parent")
                task = Future()
                task.set_exception(error)
                return task

            with self.assertRaises(type(error)):
                suite.schedule(("child", "parent"), {"child": ("parent",)}, 2, submit, {})
        with self.assertRaisesRegex(ValueError, "mismatched"):
            suite.schedule(("a",), {}, 1, lambda name: finished("b"), {})

    @unittest.skipUnless(sys.platform == "linux", "Linux resource accounting")
    def test_private_measurements(self):
        def measure():
            with benchmark.phase("child"):
                pass

        rows = []
        token = benchmark._active.set(rows)
        try:
            with benchmark.phase("suite"):
                group = []
                with benchmark.collect(group):
                    measure()
                self.assertEqual(len(rows), 1)
                benchmark.append_groups([group])
            self.assertEqual([r["phase"] for r in rows], ["suite", "child"])
            with self.assertRaises(TimeoutError):
                with benchmark.collect([]):
                    raise TimeoutError()
            self.assertIs(benchmark._active.get(), rows)
        finally:
            benchmark._active.reset(token)

    @unittest.skipUnless(sys.platform == "linux", "Linux resource accounting")
    def test_failed_phase_is_reported_and_blocks_dependents(self):
        def timeout(*args):
            with benchmark.phase("probe"):
                raise TimeoutError("probe")

        def submit(name):
            self.assertEqual(name, "a1")
            task = Future()
            with patch.object(suite, "_exercise", timeout), redirect_stdout(StringIO()):
                task.set_result(suite._worker(name, None, None, None, {}))
            return task

        completed = {}
        with self.assertRaisesRegex(TimeoutError, "probe"):
            suite.schedule(("a1", "f4"), {"f4": ("a1",)}, 2, submit, completed)
        self.assertEqual([(r["phase"], r["outcome"]) for r in completed["a1"][0]], [("probe", "timeout")])
        with self.assertRaisesRegex(ValueError, "stale"):
            suite.schedule(("a1", "f4"), {"f4": ("a1",)}, 2, submit, completed)

    @unittest.skipUnless(sys.platform == "linux", "Linux resource accounting")
    def test_mixed_build_modes_do_not_form_a_series(self):
        records = []
        for mode in ("restored", "compiled"):
            benchmark.sample(lambda: benchmark.compilation(mode), {}, records.append)
        with self.assertRaisesRegex(ValueError, "scope or work changed"):
            benchmark.summarize(records)

    def test_bounded_jobs(self):
        with patch.object(suite.os, "sched_getaffinity", return_value={0, 1}, create=True), \
                patch.object(suite.os, "sysconf", return_value=65536, create=True), \
                patch.object(suite, "capacity", side_effect=lambda cpus, *_: cpus):
            for value, expected in (("1", 1), ("2", 2), ("3", 2)):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value):
                    self.assertEqual(suite.workers(), expected)
            for value in ("0", "4", "-1", "", "2.0"):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value), self.assertRaises(ValueError):
                    suite.workers()

    def test_weighted_critical_path_and_bounded_wait(self):
        order = []

        def submit(name):
            order.append(name)
            return finished(name)

        # A long independent job outranks a short chain. The chain's
        # combined cost, not just its first node, outranks the middle job.
        jobs = {"small": 1, "medium": 8, "leaf": 9, "first": 1, "large": 20}
        plan = {"leaf": ("first",)}
        self.assertEqual(suite.longest(jobs, plan, jobs)["first"], 10)
        timing = suite.schedule(jobs, plan, 1, submit, {}, seconds=jobs)
        self.assertEqual(order, ["large", "first", "leaf", "medium", "small"])
        self.assertEqual(list(timing["job_ns"]), list(jobs))
        self.assertLessEqual(timing["critical_path_ns"], timing["elapsed_ns"])
        self.assertLessEqual(timing["occupied_ns"], timing["elapsed_ns"])
        order.clear()
        jobs = {"old": 1, **{str(i): 10 for i in range(20)}}
        suite.schedule(jobs, {}, 1, submit, {}, seconds=jobs)
        self.assertEqual(order.index("old"), suite.MAX_BYPASSES)

    def test_serial_and_parallel_job_inventory_and_ordered_accounting(self):
        def collect(slots):
            completed, submitted = {}, []
            rows = []

            def submit(name):
                self.assertTrue(all(parent in completed for parent in suite.AFTER.get(name, ())))
                self.assertNotIn(name, submitted)
                submitted.append(name)
                return finished(name)

            timing = suite.schedule(suite.JOBS, suite.AFTER, slots, submit, completed, seconds=suite.SECONDS)
            self.assertEqual(submitted[0], "a1")
            self.assertCountEqual(submitted, suite.JOBS)
            self.assertEqual(timing["slots"], slots)
            if slots == 3:
                self.assertEqual(submitted[:3], ["a1", "admission", "foundations"])
            with benchmark.collect(rows):
                benchmark.append_groups(completed[name][0] for name in suite.JOBS)
            self.assertEqual([row["phase"] for row in rows], list(suite.JOBS))
            return rows, completed["foundations"][1]

        serial = collect(1)
        self.assertEqual(serial, collect(2))
        self.assertEqual(serial, collect(3))

    def test_cpu_memory_and_transient_pressure(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            self.assertEqual(suite.capacity(4, 8 << 30, path), 3)
            (path / "cpu.max").write_text("250000 100000")
            self.assertEqual(suite.capacity(4, 8 << 30, path), 2)
            (path / "memory.max").write_text(str(4 << 30))
            self.assertEqual(suite.capacity(4, 8 << 30, path), 1)
            (path / "memory.max").write_text("max")
            (path / "memory.high").write_text("bad")
            self.assertEqual(suite.capacity(4, 8 << 30, path), 1)
        completed = {}

        def submit(name):
            self.assertEqual(len(completed), int(name))
            return finished(name)

        result = suite.schedule(("0", "1", "2"), {}, 3, submit, completed, pressure=lambda: True)
        self.assertEqual(result["pressure_waits"], 2)
        self.assertEqual(list(completed), ["0", "1", "2"])

    def test_bad_capacity_and_duration_inventory_cannot_submit(self):
        for slots in (True, 1.0, 0, -1):
            with self.assertRaises(ValueError):
                suite.schedule(("a",), {}, slots, self.fail, {})
        for times in ({}, {"a": False}, {"a": -1}, {"a": 0}, {"a": 1, "b": 2}):
            with self.assertRaises(ValueError):
                suite.schedule(("a",), {}, 1, self.fail, {}, seconds=times)
        with self.assertRaises(ValueError):
            suite.schedule(("a", "b"), {"b": ("a", "a")}, 1, self.fail, {})

    def test_incomplete_worker_cannot_unlock_successor(self):
        for rows, value in (([], None), ([{}], None), ([row("a"), row("a")], None),
                            ([dict(row("a"), outcome="timeout")], None),
                            ([dict(row("a"), cpu_ns=True)], None), ([row("a")], b"unexpected")):
            def submit(name):
                self.assertEqual(name, "parent")
                task = Future()
                task.set_result((name, rows, value, None))
                return task

            with self.assertRaises(ValueError):
                suite.schedule(("child", "parent"), {"child": ("parent",)}, 2, submit, {})
        for value in (None, b"", b"x" * (suite.native.MAX_PACKET + 1)):
            task = Future()
            task.set_result(("foundations", [row("m0")], value, None))
            with self.assertRaisesRegex(ValueError, "foundational"):
                suite.schedule(("foundations",), {}, 1, lambda _: task, {})

    def test_resource_exhaustion_and_interruption_stop_dependents(self):
        for error in (MemoryError(), KeyboardInterrupt(), OSError("no space")):
            def submit(name):
                self.assertEqual(name, "parent")
                task = Future()
                task.set_result((name, [], None, error))
                return task

            with self.assertRaises(type(error)):
                suite.schedule(("child", "parent"), {"child": ("parent",)}, 2, submit, {})
