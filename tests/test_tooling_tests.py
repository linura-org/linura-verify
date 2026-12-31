"""The tooling scheduler must preserve complete unittest discovery and failures."""

from concurrent.futures import Future
from dataclasses import replace
import io
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import suite, tooling_tests as tooling  # noqa: E402


def group():
    class Fixture(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            cls.state = []

        def test_a(self):
            self.state.append(1)

        def test_b(self):
            self.assertEqual(self.state, [1])

    return unittest.defaultTestLoader.loadTestsFromTestCase(Fixture)


class SchedulingTests(unittest.TestCase):
    def test_inventory_preserves_fixtures_and_order(self):
        suite = group()
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        self.assertEqual(tooling.check(expected, [report], io.StringIO()), 0)
        self.assertEqual(len(report.finished), 2)
        self.assertEqual(report.started, expected[0])
        self.assertNotIn("Ran 2 tests in", report.log)

    def test_inventory_rejects_empty_duplicates_and_split_fixtures(self):
        first, second = group()
        for groups in ([], [unittest.TestSuite()], [unittest.TestSuite([first, first])],
                       [unittest.TestSuite([first]), unittest.TestSuite([second])]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                tooling.inventory(groups)

    def test_wrong_missing_extra_failed_and_reordered_reports(self):
        suite = group()
        expected = tooling.inventory([suite])
        good = tooling.exercise(0, suite)
        for reports in ([], [good, good], [replace(good, index=1)], [replace(good, passed=False)],
                        [replace(good, started=good.started[:-1])],
                        [replace(good, finished=good.finished[::-1])],
                        [replace(good, started=good.started * 2)]):
            with self.subTest(reports=reports), self.assertRaises(ValueError):
                tooling.check(expected, reports, io.StringIO())

    def test_worker_failure_is_visible_even_with_complete_inventory(self):
        class Failing(unittest.TestCase):
            def test_error(self):
                raise RuntimeError("retained diagnostic")

            def test_subtest(self):
                with self.subTest(case=1):
                    self.fail("subtest failed")

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Failing)
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        self.assertEqual(report.finished, expected[0])
        stream = io.StringIO()
        with self.assertRaisesRegex(ValueError, "Tooling tests failed"):
            tooling.check(expected, [report], stream)
        self.assertIn("retained diagnostic", stream.getvalue())
        self.assertIn("subtest failed", stream.getvalue())

    def test_setup_error_cannot_pass_as_empty_group(self):
        class Error(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError("setup failed")

            def test_never(self):
                pass

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Error)
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        self.assertFalse(report.finished)
        self.assertIn("setup failed", report.log)
        with self.assertRaises(ValueError):
            tooling.check(expected, [report], io.StringIO())

    def test_skipped_case_remains_reported(self):
        class Conditional(unittest.TestCase):
            @unittest.skip("fixture platform")
            def test_skipped(self):
                pass

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Conditional)
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        self.assertEqual(tooling.check(expected, [report], io.StringIO()), 1)
        self.assertIn("fixture platform", report.log)

    def test_partial_worker_report_without_setup_skip_fails(self):
        suite = group()
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        partial = replace(report, started=report.started[:1], finished=report.finished[:1])
        for bad in (partial, replace(partial, skipped=1)):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                tooling.check(expected, [bad], io.StringIO())

    def test_class_setup_skip_cannot_hide_a_neighbour_or_partial_class(self):
        class Optional(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise unittest.SkipTest("optional tool unavailable")

            def test_one(self):
                self.fail()

            def test_two(self):
                self.fail()

        left, right = group(), group()
        suite = unittest.TestSuite([left, unittest.defaultTestLoader.loadTestsFromTestCase(Optional)])
        # Use another module for the trailing fixture so test ids stay unique.
        for test in right:
            type(test).__module__ = "other_module"
        suite.addTest(right)
        expected = tooling.inventory([suite])
        report = tooling.exercise(0, suite)
        self.assertEqual(tooling.check(expected, [report], io.StringIO()), 1)
        self.assertEqual(report.started, expected[0][:2] + expected[0][4:])
        self.assertIn("optional tool unavailable", report.log)
        ((position, fixture),) = report.setup_skips
        self.assertEqual(position, 2)
        for bad in (replace(report, started=report.started[:-1], finished=report.finished[:-1]),
                    replace(report, skipped=0), replace(report, setup_skips=()),
                    replace(report, setup_skips=((2, "setUpClass (another.Class)"),)),
                    replace(report, setup_skips=((2, fixture.replace("setUpClass", "tearDownClass")),)),
                    replace(report, setup_skips=((2, fixture), (2, fixture)), skipped=2),
                    replace(report, setup_skips=((3, fixture),),
                            started=expected[0][:3] + expected[0][4:], finished=expected[0][:3] + expected[0][4:])):
            with self.assertRaises(ValueError):
                tooling.check(expected, [bad], io.StringIO())

    def test_module_setup_skip_accounts_for_each_class_without_inventing_runs(self):
        module = MagicMock()
        module.setUpModule.side_effect = unittest.SkipTest("optional platform")
        first, second = group(), group()
        for test in (*first, *second):
            type(test).__module__ = "optional_module"
        for test in second:
            type(test).__qualname__ = "OtherFixture"
        optional = unittest.TestSuite([first, second])
        suite = unittest.TestSuite([unittest.TestSuite([optional, group()])])
        stream = io.StringIO()
        with patch.dict(sys.modules, optional_module=module):
            tooling.run(suite, stream)
        module.setUpModule.assert_called_once()
        self.assertIn("optional platform", stream.getvalue())
        self.assertIn("Ran 2 tests in", stream.getvalue())
        self.assertIn("discovered=6, skipped=1", stream.getvalue())

    def test_serial_and_parallel_exercise_the_same_groups(self):
        # Exercise the submission protocol without nesting a second pool
        # inside a worker or overriding the caller's serial resource limit.
        for workers in (1, 3):
            left, right = group(), group()
            for case in right:
                type(case).__module__ = "other_module"
            stream = io.StringIO()
            def submit(worker, index):
                completed = Future()
                completed.set_result(worker(index))
                return completed

            pool = MagicMock()
            pool.return_value.__enter__.return_value.submit.side_effect = submit
            with patch.object(tooling, "capacity", return_value=workers), patch.object(
                    tooling, "ProcessPoolExecutor", pool), patch.object(
                    tooling.multiprocessing, "get_context"), patch.object(
                    tooling, "_groups", (left, right), create=True):
                tooling.run(unittest.TestSuite([left, right]), stream)
            self.assertEqual(pool.call_count, int(workers > 1))
            log = stream.getvalue()
            self.assertIn("Ran 4 tests in", log)
            self.assertLess(log.index("Group 0"), log.index("Group 1"))
            self.assertIn("skipped=0", log)

    def test_limits_and_portability(self):
        for value in ("0", "4", "", "1.5", "-1"):
            with patch.dict(os.environ, LINURA_VERIFY_JOBS=value), self.assertRaises(ValueError):
                tooling.capacity()
        with patch.dict(os.environ, LINURA_VERIFY_JOBS="3"):
            with patch.object(sys, "platform", "win32"):
                self.assertEqual(tooling.capacity(), 1)
            with patch.object(sys, "platform", "linux"), patch.object(
                    os, "sched_getaffinity", create=True, return_value={1, 2}), patch.object(
                    os, "sysconf", create=True, return_value=131072), patch.object(
                    suite, "capacity", side_effect=lambda cpus, *_: cpus):
                self.assertEqual(tooling.capacity(), 2)

    def test_linux_worker_limits(self):
        with TemporaryDirectory() as directory, patch.object(sys, "platform", "linux"), \
                patch.dict(os.environ, LINURA_VERIFY_JOBS="3"), \
                patch.object(os, "sched_getaffinity", create=True, return_value=set(range(8))), \
                patch.object(os, "sysconf", create=True, return_value=131072), \
                patch.object(suite, "Path", return_value=Path(directory)):
            self.assertEqual(tooling.capacity(), 3)
            (Path(directory) / "cpu.max").write_text("200000 100000", encoding="ascii")
            self.assertEqual(tooling.capacity(), 2)
            (Path(directory) / "memory.max").write_text(str(4 << 30), encoding="ascii")
            self.assertEqual(tooling.capacity(), 1)


if __name__ == "__main__":
    unittest.main()
