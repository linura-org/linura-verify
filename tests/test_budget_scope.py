"""V3 pins the observed work before the first worker, including one-run budgets."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, budget  # noqa: E402


class PhaseBudgets(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve() / "limits.json"
        self.host = dict(workload="example", object_cache_enabled=True)
        self.details = {"suite": {"diagnostic_build": "compiled"},
                        "r0.cold": {"plan": "a" * 64, "packet": "b" * 64, "proof_bytes": 1}}
        self.limits = dict(format=budget.SCOPED, environment=self.host, runs=1, max_misses=0,
                           phases={"r0.cold": {"wall_ns": {"per_run": 10}}}, expected_details=self.details)

    def sample(self):
        rows = [dict(phase=name, details=deepcopy(values), outcome="completed", wall_ns=10, cpu_ns=2)
                for name, values in self.details.items()]
        return dict(format=benchmark.FORMAT, environment=self.host, measurements=rows, max_process_rss_kib=100)

    def invoke(self, samples, expected, *, status=0):
        self.path.write_bytes(json.dumps(self.limits).encode())
        results = [(subprocess.CompletedProcess([], status), json.dumps(row).encode()) for row in samples]
        out = StringIO()
        # Use the actual decoder, phase inventory checks and summary arithmetic.
        # Stand in only for the process and the unrelated native fixture inventory.
        with patch.object(benchmark, "environment", return_value=self.host), \
                patch.object(benchmark, "_worker", side_effect=results) as worker, \
                patch.object(benchmark, "validate_run", side_effect=lambda row: benchmark.summarize([row])), \
                redirect_stdout(out), redirect_stderr(StringIO()):
            if expected == 2:
                with self.assertRaises(SystemExit) as caught:
                    budget.main([str(self.path)])
                self.assertEqual(caught.exception.code, 2)
                self.assertNotIn("I1 budget ", out.getvalue())
                self.assertNotIn("I1 summary ", out.getvalue())
            else:
                self.assertEqual(budget.main([str(self.path)]), expected)
            self.assertEqual(worker.call_count, len(samples))
        self.assertEqual(out.getvalue().count("I1 sample "), len(samples))
        if expected != 2:
            return json.loads(out.getvalue().splitlines()[-1].removeprefix("I1 budget "))

    def test_same_environment_and_durations_cannot_substitute_work(self):
        for mode in ("restored", "individual", None):
            trial = self.sample()
            trial["measurements"][0]["details"] = {} if mode is None else dict(diagnostic_build=mode)
            self.invoke([trial], 2)
        result = self.invoke([self.sample()], 0)
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["observed_details"], self.details)
        self.assertEqual(result["budget_sha256"], sha256(self.path.read_bytes()).hexdigest())
        self.assertEqual(result["format"], budget.SCOPED)
        self.assertEqual(result["missed_runs"], [])

    def test_explicit_empty_scope_and_exact_nested_values(self):
        self.details["suite"] = {}
        self.details["control"] = dict(ordered=[1, True, {"limit": 4}], result=None)
        trial = self.sample()
        control = trial["measurements"][-1]
        control["details"] = dict(reversed(list(control["details"].items())))
        self.assertEqual(self.invoke([trial], 0)["observed_details"], self.details)
        for change in ({"ordered": [True, 1, {"limit": 4}]}, {"ordered": [1.0, True, {"limit": 4}]},
                       {"ordered": [1, True, {"limit": 5}]}, {"extra": 0}):
            wrong = self.sample()
            wrong["measurements"][-1]["details"].update(change)
            self.invoke([wrong], 2)
        for change in ("missing", "duplicate", "partial", "timeout"):
            wrong = self.sample()
            rows = wrong["measurements"]
            if change == "missing":
                rows.pop()
            elif change == "duplicate":
                rows.append(rows[-1])
            elif change == "partial":
                del rows[-1]["details"]["result"]
            else:
                rows[-1]["outcome"] = "timeout"
            self.invoke([wrong], 2)

    def test_uniform_wrong_context_stops_at_first_attempt(self):
        self.limits.update(runs=20, max_misses=19)
        for change in (dict(plan="c" * 64), dict(packet="d" * 64), dict(proof_bytes=True)):
            trial = self.sample()
            trial["measurements"][1]["details"].update(change)
            self.invoke([trial], 2)
            self.invoke([self.sample(), trial], 2)
        self.invoke([self.sample()], 2, status=1)

    def test_joint_and_distribution_ceilings_still_apply(self):
        self.limits.update(runs=20, max_misses=1, max_process_rss_kib=100)
        self.limits["phases"]["r0.cold"]["wall_ns"]["p95"] = 10
        samples = [self.sample() for _ in range(20)]
        samples[0]["measurements"][1]["wall_ns"] += 1
        self.assertEqual(self.invoke(samples, 0)["missed_runs"], [1])
        samples[1]["measurements"][1]["wall_ns"] += 1
        self.assertEqual(self.invoke(samples, 1)["missed_runs"], [1, 2])
        self.limits["max_misses"] = 2
        self.assertTrue(self.invoke(samples, 1)["exceeded"])
        samples[1] = self.sample()
        samples[1][budget.RSS] += 1
        self.assertTrue(self.invoke(samples, 1)["exceeded"])

    def test_bad_policies_never_launch_workers(self):
        missing = dict(self.limits)
        del missing["expected_details"]
        invalid = [missing, dict(self.limits, format=budget.JOINT), dict(self.limits, format=budget.FORMAT)]
        for details in (None, {}, [], {"suite": {}}, {"r0.cold": {}}, self.details | {" ": {}},
                        self.details | {"suite": []}, self.details | {"r0.cold": {"x": 1.0}}):
            invalid.append(dict(self.limits, expected_details=details))
        for limits in invalid:
            self.limits = limits
            self.invoke([], 2)

    def test_earlier_budgets_keep_their_original_shape(self):
        del self.limits["expected_details"]
        self.limits["format"] = budget.JOINT
        self.assertNotIn("observed_details", self.invoke([self.sample()], 0))
        del self.limits["max_misses"]
        self.limits.update(format=budget.FORMAT, phases={"suite": {"cpu_ns": {"median": 2}}})
        self.assertNotIn("observed_details", self.invoke([self.sample()], 0))
