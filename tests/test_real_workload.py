"""Adversarial tests for real offline workload records."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import real_workload  # noqa: E402


class RealWorkload(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for folder, suffix in (("contracts", ".json"), ("lean", ".lean"),
                               ("crates", ".rs"), ("profiles", ".rs"), ("tools", ".py")):
            directory = self.root / folder
            directory.mkdir()
            (directory / ("input" + suffix)).write_text(folder)
        self.record = {
            "format": "linura-verify.benchmark/v1",
            "environment": {"workload": "b" * 64},
            "max_process_rss_kib": 123,
            "measurements": [
                {"phase": "suite", "outcome": "completed", "cpu_ns": 10,
                 "wall_ns": 20, "details": {"scope": "real"}},
                {"phase": "r0.cold", "outcome": "completed", "cpu_ns": 30,
                 "wall_ns": 40, "details": {"packet": "p"}},
                {"phase": "q14.shared.selective", "outcome": "completed", "cpu_ns": 50,
                 "wall_ns": 60, "details": {"changed": "shared"}},
            ],
        }

    def test_summary_binds_inputs_and_resources(self):
        result = real_workload.summarize(self.record, self.root)
        self.assertEqual(result["workload_kind"], "real")
        self.assertEqual(result["input_count"], 5)
        self.assertEqual(result["resources"]["cpu_ns"], 90)
        self.assertEqual(result["resources"]["wall_ns"], 120)

    def test_missing_cold_or_selective_phase_is_rejected(self):
        for name in ("r0.cold", "q14.shared.selective"):
            record = json.loads(json.dumps(self.record))
            record["measurements"] = [row for row in record["measurements"]
                                     if row["phase"] != name]
            with self.subTest(name=name), self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)

    def test_failures_duplicates_and_invalid_resources_are_rejected(self):
        for change in (
            {"outcome": "timeout"},
            {"phase": "suite"},
            {"cpu_ns": True},
            {"details": None},
        ):
            record = json.loads(json.dumps(self.record))
            record["measurements"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                real_workload.summarize(record, self.root)

    def test_input_changes_and_redirected_inputs_are_detected(self):
        before = real_workload.summarize(self.record, self.root)["source_fingerprint"]
        (self.root / "crates" / "input.rs").write_text("changed")
        after = real_workload.summarize(self.record, self.root)["source_fingerprint"]
        self.assertNotEqual(before, after)
        (self.root / "crates" / "redirect.rs").symlink_to(self.root / "contracts" / "input.json")
        with self.assertRaises(ValueError):
            real_workload.summarize(self.record, self.root)


if __name__ == "__main__":
    unittest.main()
