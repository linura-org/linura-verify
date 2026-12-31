"""Diagnostic scheduling must preserve the whole suite, including failures."""

from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, suite  # noqa: E402


def finished(name):
    result = Future()
    result.set_result((name, [name]))
    return result


class Scheduler(unittest.TestCase):
    def test_inventory_and_dependencies(self):
        order = []

        def submit(name):
            order.append(name)
            return finished(name)

        results = suite.schedule(suite.GROUPS, suite.AFTER, 1, submit)
        self.assertEqual(len(order), 21)
        self.assertEqual(order[0], "a1")
        self.assertCountEqual(order, suite.GROUPS)
        self.assertEqual(results, [[name] for name in suite.GROUPS])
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
            return name, [name]

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = suite.schedule(("a", "b"), {}, 2, lambda name: pool.submit(run, name))
        self.assertEqual(result, [["a"], ["b"]])

    def test_invalid_graph_rejected_before_submission(self):
        for groups, prerequisites in ((("a", "a"), {}), (("a",), {"a": ("b",)}),
                                      (("a",), {"b": ()}), (("a", "b"), {"a": ("b",), "b": ("a",)})):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                suite.schedule(groups, prerequisites, 1, self.fail)

    def test_failure_does_not_unlock_successors(self):
        for error in (TimeoutError(), RuntimeError("worker died")):
            def submit(name):
                self.assertEqual(name, "parent")
                task = Future()
                task.set_exception(error)
                return task

            with self.assertRaises(type(error)):
                suite.schedule(("child", "parent"), {"child": ("parent",)}, 2, submit)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            suite.schedule(("a",), {}, 1, lambda name: finished("b"))

    def test_private_measurements(self):
        def measure():
            with benchmark.phase("child"):
                pass

        rows = []
        token = benchmark._active.set(rows)
        try:
            with benchmark.phase("suite"):
                group = benchmark.collect(measure)
                self.assertEqual(len(rows), 1)
                benchmark.append_groups([group])
            self.assertEqual([r["phase"] for r in rows], ["suite", "child"])
            with self.assertRaises(TimeoutError):
                benchmark.collect(lambda: (_ for _ in ()).throw(TimeoutError()))
            self.assertIs(benchmark._active.get(), rows)
        finally:
            benchmark._active.reset(token)

    def test_bounded_jobs(self):
        with patch.object(suite.os, "sched_getaffinity", return_value={0, 1}, create=True):
            for value, expected in (("1", 1), ("2", 2), ("3", 2)):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value):
                    self.assertEqual(suite.workers(), expected)
            for value in ("0", "4", "-1", "", "2.0"):
                with patch.dict(suite.os.environ, LINURA_VERIFY_JOBS=value), self.assertRaises(ValueError):
                    suite.workers()
