"""I1 results describe work. They cannot supply any part of an admission decision."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark as bench, native  # noqa: E402


def sample(duration=1):
    rows = [dict(phase=name, details=dict(plan="A"), outcome="completed", wall_ns=duration, cpu_ns=2)
            for name in ("suite", "r0.stored")]
    return dict(format=bench.FORMAT, environment={"workload": "example"}, measurements=rows,
                max_process_rss_kib=1024)


class Distributions(unittest.TestCase):
    def test_nearest_rank_and_sparse_tail(self):
        for n in (1, 2, 19):
            self.assertIsNone(bench.distribution(range(n))["p95"])
        with self.assertRaises(ValueError):
            bench.summarize([])
        with self.assertRaises(ValueError):
            bench.summarize([sample()] * (bench.MAX_RUNS + 1))
        self.assertEqual(bench.distribution(range(20, 0, -1)), dict(median=10.5, p95=19))
        self.assertEqual(bench.distribution(range(1, 22)), dict(median=11, p95=20))

    def test_summary_groups_by_phase(self):
        samples = [sample(i) for i in range(1, 21)]
        for row in samples:
            row["measurements"][1]["wall_ns"] *= 10
        before = deepcopy(samples)
        report = bench.summarize(samples)
        self.assertEqual(report["phases"]["r0.stored"]["wall_ns"], dict(median=105, p95=190))
        self.assertEqual(report["phases"]["suite"]["wall_ns"]["p95"], 19)
        self.assertEqual(report["max_process_rss_kib"]["median"], 1024)
        self.assertEqual(samples, before)

    def test_no_pooling_across_work_or_environments(self):
        for change in (dict(format="other"), dict(environment={"workload": "new"}),
                       dict(max_process_rss_kib=False), dict(measurements=[])):
            with self.assertRaises(ValueError):
                bench.summarize([sample(), dict(sample(), **change)])
        for change in (dict(details=dict(plan="B")), dict(outcome="timeout"), dict(phase="suite"),
                       dict(wall_ns=True), dict(cpu_ns=-1), dict(phase="different")):
            altered = sample()
            altered["measurements"][1].update(change)
            with self.assertRaises(ValueError):
                bench.summarize([sample(), altered])

    def test_incomplete_or_extra_phases(self):
        partial = sample()
        partial["measurements"].pop()
        for runs in ([partial, sample()], [sample(), partial]):
            with self.assertRaises(ValueError):
                bench.summarize(runs)

    def test_series_emits_raw_then_summary(self):
        process = subprocess.CompletedProcess([], 0, stdout=json.dumps(sample()).encode())
        out = StringIO()
        with patch.object(bench.subprocess, "run", return_value=process) as run, redirect_stdout(out):
            bench.series(2)
        self.assertEqual(run.call_count, 2)
        self.assertEqual([line.split()[1] for line in out.getvalue().splitlines()], ["sample", "sample", "summary"])
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1][11:])["runs"], 2)

    def test_failed_worker_is_visible_and_stops_series(self):
        process = subprocess.CompletedProcess([], 1, stdout=json.dumps(sample()).encode())
        out = StringIO()
        with patch.object(bench.subprocess, "run", return_value=process) as run, redirect_stdout(out):
            with self.assertRaises(subprocess.CalledProcessError):
                bench.series(2)
        self.assertEqual(run.call_count, 1)
        self.assertIn("I1 sample ", out.getvalue())
        self.assertNotIn("I1 summary ", out.getvalue())

    def test_invalid_repetitions_start_no_worker(self):
        with patch.object(bench.subprocess, "run") as run:
            for n in (0, -1, 101):
                with self.assertRaises(ValueError):
                    bench.series(n)
            run.assert_not_called()

    def test_telemetry_is_absent_from_public_replay(self):
        self.assertNotIn("tools/benchmark.py", native.CONSUMER_INPUTS)
        with patch.object(bench, "_clock", side_effect=AssertionError):
            with bench.phase("inactive"):
                pass


@unittest.skipUnless(sys.platform == "linux", "native build requires Linux")
class Measurement(unittest.TestCase):
    def test_nested_work_keeps_its_own_time(self):
        samples = []

        def run():
            with bench.phase("operation", entries=2) as row:
                row.update(proof_bytes=40)

        with patch.object(bench, "_clock", side_effect=[(0, 0), (2, 3), (9, 6), (11, 10)]):
            bench.sample(run, {}, samples.append)
        suite, inside = samples[0]["measurements"]
        self.assertEqual((suite["wall_ns"], suite["cpu_ns"]), (11, 10))
        self.assertEqual((inside["wall_ns"], inside["cpu_ns"]), (7, 3))
        self.assertEqual(inside["details"], dict(entries=2, proof_bytes=40))

    def test_failures_and_interrupts_are_reported_and_propagated(self):
        for exc, expected in ((KeyboardInterrupt(), "interrupted"), (ValueError("private data"), "failed"),
                              (subprocess.TimeoutExpired("cmd", 5), "timeout")):
            samples = []

            def run():
                with bench.phase("inside"):
                    raise exc

            with self.assertRaises(type(exc)) as captured:
                bench.sample(run, {}, samples.append)
            self.assertIs(captured.exception, exc)
            self.assertEqual([r["outcome"] for r in samples[0]["measurements"]], [expected, expected])
            self.assertNotIn("private data", json.dumps(samples))
            self.assertIsNone(bench._active.get())
            with self.assertRaises(ValueError):
                bench.summarize(samples)
