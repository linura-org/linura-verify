"""Adversarial tests for paired fresh-run measurements."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import duplicate_builds  # noqa: E402


class DuplicateBuilds(unittest.TestCase):
    def setUp(self):
        self.base = {
            "format": "linura-verify.benchmark/v1",
            "environment": {"workspace": "fresh", "parallel_runs": 1, "workload": "w"},
            "max_process_rss_kib": 100,
            "measurements": [
                {"phase": "suite", "details": {"scope": "x"}, "outcome": "completed",
                 "cpu_ns": 10, "wall_ns": 20},
                {"phase": "r0.cold", "details": {"packet": "p"}, "outcome": "completed",
                 "cpu_ns": 30, "wall_ns": 40},
            ],
        }

    def test_pairs_actual_measurements_and_reports_deltas(self):
        second = json.loads(json.dumps(self.base))
        second["max_process_rss_kib"] = 110
        second["measurements"][1]["cpu_ns"] = 35
        result = duplicate_builds.pair(self.base, second)
        self.assertEqual(result["phases"]["r0.cold"]["cpu_delta_ns"], 5)
        self.assertEqual(result["resources"]["peak_rss_delta_kib"], 10)
        self.assertFalse(result["independence_claim"])

    def test_rejects_scope_environment_and_incomplete_runs(self):
        cases = []
        changed = json.loads(json.dumps(self.base))
        changed["environment"]["parallel_runs"] = 2
        cases.append(changed)
        changed = json.loads(json.dumps(self.base))
        changed["measurements"][1]["details"]["packet"] = "other"
        cases.append(changed)
        changed = json.loads(json.dumps(self.base))
        changed["measurements"][1]["outcome"] = "timeout"
        cases.append(changed)
        for second in cases:
            with self.subTest(second=second), self.assertRaises(ValueError):
                duplicate_builds.pair(self.base, second)

    def test_rejects_environment_drift_phase_drift_and_bad_resources(self):
        changed = json.loads(json.dumps(self.base))
        changed["environment"]["workload"] = "other"
        with self.assertRaises(ValueError):
            duplicate_builds.pair(self.base, changed)
        changed = json.loads(json.dumps(self.base))
        changed["measurements"][1]["phase"] = "other"
        with self.assertRaises(ValueError):
            duplicate_builds.pair(self.base, changed)
        changed = json.loads(json.dumps(self.base))
        changed["measurements"][0]["cpu_ns"] = True
        with self.assertRaises(ValueError):
            duplicate_builds.pair(self.base, changed)

    def test_cli_reads_two_real_json_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / "first.json", root / "second.json"
            first.write_text(json.dumps(self.base))
            second.write_text(json.dumps(self.base))
            result = duplicate_builds.main([str(first), str(second)])
            self.assertEqual(result["format"], duplicate_builds.FORMAT)


if __name__ == "__main__":
    unittest.main()
