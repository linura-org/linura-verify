"""I1 results describe work. They cannot supply any part of an admission decision."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark as bench, budget, native  # noqa: E402


def sample(duration=1):
    rows = [dict(phase=name, details=dict(plan="A"), outcome="completed", wall_ns=duration, cpu_ns=2)
            for name in ("suite", "r0.stored")]
    return dict(format=bench.FORMAT, environment={"workload": "example"}, measurements=rows,
                max_process_rss_kib=1024)


class CalibrationOutput(unittest.TestCase):
    def test_only_live_runs_print_but_all_records_require_calibration(self):
        record = sample()
        for live in (False, True):
            out = StringIO()
            with patch("tools.h5_calibration.report", return_value={"count": 1}) as validate, redirect_stdout(out):
                bench.validate_calibration(record, live=live)
            validate.assert_called_once_with(record)
            self.assertEqual(out.getvalue(), 'H5 calibration {"count": 1}\n' if live else "")
            with patch("tools.h5_calibration.report", side_effect=ValueError("drift")), self.assertRaises(ValueError):
                bench.validate_calibration(record, live=live)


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
        with patch.object(bench, "_worker", return_value=(process, process.stdout)) as run, redirect_stdout(out):
            with patch.object(bench, "validate_run") as validate:
                bench.series(2)
        self.assertEqual(validate.call_count, 2)
        validate.assert_called_with(sample())
        self.assertIs(bench.validate_run.__kwdefaults__["live"], True)
        self.assertEqual(run.call_count, 2)
        self.assertEqual([line.split()[1] for line in out.getvalue().splitlines()], ["sample", "sample", "summary"])
        self.assertEqual(json.loads(out.getvalue().splitlines()[-1][11:])["runs"], 2)

    def test_failed_worker_is_visible_and_stops_series(self):
        process = subprocess.CompletedProcess([], 1, stdout=json.dumps(sample()).encode())
        out = StringIO()
        with patch.object(bench, "_worker", return_value=(process, process.stdout)) as run, redirect_stdout(out):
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

    def test_workload_binds_suite_inputs(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inputs = ("Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "lean-toolchain", "ARCHITECTURE.md",
                      "ROADMAP.md", "docs/qualification.md", "tools/assurance.py", "lean/Admission.lean",
                      "lean/AdmissionTests.lean", "tools/benchmark.py", "tools/scaling.py",
                      "tools/incremental.py", "contracts/vectors/v1/request.json",
                      "crates/example/src/main.rs", "examples/check_design.py", "profiles/a1/threshold.rs",
                      "profiles/a2/available.rs", "profiles/a3/distance.rs", "profiles/buffer_abi/caller.c")
            for name in inputs:
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(b"input")
            before = bench.workload(root)
            for name in inputs:
                with self.subTest(name=name):
                    (root / name).write_bytes(b"changed")
                    other = bench.workload(root)
                    self.assertNotEqual(before, other)
                    with self.assertRaisesRegex(ValueError, "environment changed"):
                        bench.summarize([dict(sample(), environment=dict(workload=key)) for key in (before, other)])
                    (root / name).write_bytes(b"input")
            (root / "target").mkdir()
            (root / "target/results.json").write_bytes(b"ignore")
            self.assertEqual(before, bench.workload(root))

    def test_one_incomplete_run_is_not_a_baseline(self):
        with self.assertRaisesRegex(ValueError, "missing baseline"):
            bench.validate_run(sample())

    def test_worker_capture_is_separate_and_bounded(self):
        def fake(args, *, cwd, pass_fds):
            self.assertEqual((int(args[-1]),), pass_fds)
            bench.os.write(pass_fds[0], data)
            return subprocess.CompletedProcess(args, 0)

        with patch.object(bench.subprocess, "run", side_effect=fake):
            data = b"sample"
            self.assertEqual(bench._worker()[1], data)
            data = bytes((1 << 20) + 1)
            with self.assertRaisesRegex(ValueError, "oversized"):
                bench._worker()

    def test_telemetry_is_absent_from_public_replay(self):
        self.assertNotIn("tools/benchmark.py", native.CONSUMER_INPUTS)
        with patch.object(bench, "_clock", side_effect=AssertionError):
            with bench.phase("inactive"):
                pass


@unittest.skipUnless(sys.platform == "linux", "native build requires Linux")
class Measurement(unittest.TestCase):
    def test_reject_drift_during_a_run(self):
        samples = []
        with patch.object(bench, "workload", return_value="changed"), self.assertRaisesRegex(ValueError, "inputs"):
            bench.sample(lambda: None, {"workload": "before"}, samples.append)
        self.assertEqual(samples[0]["measurements"][0]["outcome"], "failed")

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


class Budget(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "limits.json"
        self.host = dict(workload="example", parallel_runs=1)
        self.limits = dict(format=budget.FORMAT, runs=20, environment=self.host, max_process_rss_kib=1024,
                           phases={"suite": dict(cpu_ns=dict(median=2)), "r0.stored": dict(wall_ns=dict(p95=19))})
        self.path.write_bytes(json.dumps(self.limits).encode())
        self.rows = [dict(sample(i), environment=self.host) for i in range(1, 21)]

    def invoke(self, expected):
        workers = [(subprocess.CompletedProcess([], 0), json.dumps(row).encode()) for row in self.rows]
        out = StringIO()
        with patch.object(bench, "environment", return_value=self.host), patch.object(bench, "_worker", side_effect=workers), \
                redirect_stdout(out), redirect_stderr(StringIO()):
            if expected == 2:
                with self.assertRaises(SystemExit) as exc:
                    budget.main([str(self.path)])
                self.assertEqual(exc.exception.code, 2)
                self.assertNotIn("I1 budget ", out.getvalue())
                return
            self.assertEqual(budget.main([str(self.path)]), expected)
        return json.loads(out.getvalue().splitlines()[-1].removeprefix("I1 budget "))

    @patch.object(bench, "validate_run")
    def test_exact_ceilings_sparse_spike_and_independent_phases(self, validate):
        result = self.invoke(0)
        self.assertEqual(validate.call_count, 20)
        self.assertTrue(result["diagnostic_only"])
        self.assertFalse(result["exceeded"])
        self.assertEqual([r["observed"] for r in result["results"]], [2, 19, 1024])
        self.rows[0]["max_process_rss_kib"] += 1
        self.assertTrue(self.invoke(1)["exceeded"])
        self.rows[0]["max_process_rss_kib"] -= 1
        self.rows[0]["measurements"][1]["wall_ns"] = 20
        self.assertEqual(self.invoke(1)["results"][1]["observed"], 20)
        self.assertNotIn("tools/budget.py", native.CONSUMER_INPUTS)

    def test_missing_live_baseline_is_incomplete(self):
        self.invoke(2)

    @patch.object(bench, "validate_run")
    def test_missing_phase_mixed_context_and_last_timeout_have_no_result(self, _):
        for change in (dict(environment=dict(self.host, parallel_runs=True)),
                       dict(measurements=self.rows[0]["measurements"][:1])):
            original = self.rows[0]
            self.rows[0] = dict(original, **change)
            self.invoke(2)
            self.rows[0] = original
        self.rows[-1]["measurements"][-1]["outcome"] = "timeout"
        self.invoke(2)

    def test_reject_invalid_budgets_before_workers(self):
        changes = [dict(runs=n) for n in (True, 19, 101)]
        changes += [dict(extra=1), dict(format="other"), dict(environment=dict(self.host, workload="other")),
                    dict(max_process_rss_kib=True), dict(max_process_rss_kib=-1), dict(phases={})]
        changes += [dict(phases={"suite": row}) for row in
                    ({}, dict(wall_ms=dict(p95=1)), dict(cpu_ns={}), dict(cpu_ns=dict(max=1)),
                     *(dict(cpu_ns=dict(median=x)) for x in (False, 1.0, -1, 2**63)))]
        data = self.path.read_bytes()
        with patch.object(bench, "environment", return_value=self.host), patch.object(bench, "_worker") as worker:
            for raw in [data[:-1] + b', "runs": 20}', data + b" " * budget.MAX_BYTES,
                        *(json.dumps(self.limits | change).encode() for change in changes)]:
                self.path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    budget.measure(self.path)
            worker.assert_not_called()

    @patch.object(bench, "validate_run")
    def test_exact_half_nanosecond_above_float_precision(self, _):
        ceiling = 2 ** 53
        self.limits["phases"] = {"suite": {"wall_ns": {"median": ceiling}}}
        self.path.write_bytes(json.dumps(self.limits).encode())
        for i, row in enumerate(self.rows):
            row["measurements"][0]["wall_ns"] = ceiling + int(i >= 10)
        result = self.invoke(1)
        self.assertEqual(result["results"][0]["twice_observed"], 2 * ceiling + 1)
        self.rows[10]["measurements"][0]["wall_ns"] -= 1
        self.assertFalse(self.invoke(0)["exceeded"])

    def joint(self):
        self.limits.update(format=budget.JOINT, max_misses=1, phases={
            "suite": {"wall_ns": {"per_run": 19, "p95": 19}},
            "r0.stored": {"wall_ns": {"per_run": 19, "median": 11}}})
        self.path.write_bytes(json.dumps(self.limits).encode())

    @patch.object(bench, "validate_run")
    def test_union_of_misses_preserves_correlations(self, _):
        self.joint()
        result = self.invoke(0)
        self.assertEqual(result["missed_runs"], [20])
        self.assertEqual(result["format"], budget.JOINT)
        self.assertEqual(result["results"][0]["maximum"], 20)
        self.assertEqual(result["results"][2]["missed_runs"], [20])
        # Every marginal statistic stays fixed. Two different runs now miss.
        first, last = (row["measurements"][1] for row in (self.rows[0], self.rows[-1]))
        first["wall_ns"], last["wall_ns"] = last["wall_ns"], first["wall_ns"]
        changed = self.invoke(1)
        self.assertEqual(changed["missed_runs"], [1, 20])
        self.assertEqual(changed["results"][1::2], result["results"][1::2])

    @patch.object(bench, "validate_run")
    def test_per_run_does_not_override_other_ceilings(self, _):
        self.joint()
        self.rows[0][budget.RSS] += 1
        self.assertTrue(self.invoke(1)["exceeded"])
        self.rows[0][budget.RSS] -= 1
        self.rows[1]["measurements"][1]["wall_ns"] = 19
        self.rows[2]["measurements"][1]["wall_ns"] = 19
        self.assertEqual(self.invoke(1)["missed_runs"], [20])
        self.rows[-1]["measurements"][1]["outcome"] = "timeout"
        self.invoke(2)

    @patch.object(bench, "validate_run")
    def test_one_run_and_mixed_metrics(self, _):
        self.joint()
        self.rows = self.rows[:1]
        self.limits.update(runs=1, max_misses=0, phases={"suite": {
            "cpu_ns": {"per_run": 2}, "wall_ns": {"per_run": 1}}})
        self.path.write_bytes(json.dumps(self.limits).encode())
        self.assertEqual(self.invoke(0)["missed_runs"], [])
        self.rows[0]["measurements"][0].update(cpu_ns=3, wall_ns=2)
        self.assertEqual(self.invoke(1)["missed_runs"], [1])

    def test_invalid_joint_allowances_are_rejected_before_launch(self):
        self.joint()
        missing = dict(self.limits)
        del missing["max_misses"]
        invalid = [missing, dict(missing, format=budget.FORMAT), dict(self.limits, format=budget.FORMAT),
                   dict(self.limits, phases={"suite": {"cpu_ns": {"median": 5}}})]
        invalid.extend(dict(self.limits, max_misses=n) for n in (False, None, -1, 20, 2.5))
        invalid.extend(dict(self.limits, phases={"suite": {"wall_ns": {"per_run": n}}})
                       for n in (True, -1, 2**63))
        with patch.object(bench, "_worker") as worker:
            for limits in invalid:
                self.path.write_bytes(json.dumps(limits).encode())
                with self.assertRaises(ValueError):
                    budget.measure(self.path)
            worker.assert_not_called()
