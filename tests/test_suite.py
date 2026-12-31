"""Diagnostic scheduling must preserve the whole suite, including failures."""

from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, suite  # noqa: E402


def finished(name):
    result = Future()
    result.set_result((name, [name], None, None))
    return result


class Scheduler(unittest.TestCase):
    def test_inventory_and_dependencies(self):
        order = []

        def submit(name):
            order.append(name)
            return finished(name)

        results = {}
        suite.schedule(suite.JOBS, suite.AFTER, 1, submit, results)
        self.assertEqual(len(order), 24)
        self.assertEqual(order[0], "a1")
        self.assertCountEqual(order, suite.JOBS)
        self.assertEqual(set(suite.JOBS.values()), set(range(2, 8)))
        self.assertEqual(set(suite.RESPONSIBILITIES), set(range(1, 9)))
        self.assertEqual(results, {name: ([name], None) for name in suite.JOBS})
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
            return name, [name], None, None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = {}
            suite.schedule(("a", "b"), {}, 2, lambda name: pool.submit(run, name), result)
        self.assertEqual([result[name][0] for name in ("a", "b")], [["a"], ["b"]])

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
        with patch.object(suite.os, "sched_getaffinity", return_value={0, 1}, create=True):
            for value, expected in (("1", 1), ("2", 2), ("3", 2)):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value):
                    self.assertEqual(suite.workers(), expected)
            for value in ("0", "4", "-1", "", "2.0"):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value), self.assertRaises(ValueError):
                    suite.workers()
