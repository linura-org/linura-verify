"""Consumer pins, separate collection contexts and exact scalar streams."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import execution_traces as trace, native, trace_repeat as repeat, trust  # noqa: E402
from tools.evidence import canonical  # noqa: E402


def sample():
    scope, _, expected = repeat.plan()
    records = {name: dict(image=trust.digest(name.encode()), events="\n".join(rows) + "\n")
               for name, rows in expected.items()}
    return dict(format=repeat.FORMAT, run="a" * 64, compiler="c" * 64, scope=scope, records=records,
                host=dict(kernel="6.8", arch="x86_64", python="3.10.1"))


class Repeat(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.left = sample()
        self.right = deepcopy(self.left)
        self.right.update(run="b" * 64)

    def inputs(self, record, name="right", *, kind="physical", site="2"):
        path = self.folder / name
        raw = canonical(record)
        path.write_bytes(raw)
        return [str(path), trust.digest(raw), kind, site * 64]

    def compare(self, **args):
        return repeat.compare(self.inputs(self.left, "left", site="1"), self.inputs(self.right, **args))

    def test_collection_matrix_and_clean_comparison_have_no_authority(self):
        _, jobs, _ = repeat.plan()
        self.assertEqual(set(jobs), {"plain0", "plain3", "early0", "early3", "injected3", "reduced3"})
        self.assertEqual(jobs["plain3"][-2:], ("3", 1105))
        self.assertEqual(jobs["reduced3"][-2:], ("3", 1))
        self.assertNotEqual(jobs["plain3"][1], jobs["injected3"][1])
        self.assertEqual(repeat.inspect(self.left), {})
        result = self.compare()
        self.assertEqual(result["gaps"], [])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")
        self.assertIs(result["diagnostic_only"], True)
        self.assertIs(result["hardware_authenticated"], False)
        self.assertIs(result["portability_established"], False)
        self.assertNotIn("tools/trace_repeat.py", native.CONSUMER_INPUTS)

    def test_missing_simulated_or_same_origin_stays_open(self):
        first = self.inputs(self.left)
        self.assertEqual(repeat.compare(first)["gaps"], ["repeat_unavailable"])
        self.assertIn("repeat_physical_unconfirmed", self.compare(kind="simulation")["gaps"])
        self.assertIn("repeat_physical_unconfirmed", self.compare(kind="unverified")["gaps"])
        self.assertIn("same_site", self.compare(site="1")["gaps"])
        self.right["run"] = self.left["run"]
        self.assertIn("same_run", self.compare()["gaps"])
        with self.assertRaises(ValueError):
            self.compare(kind="confirmed")

    def test_aliasing_two_bad_observations_cannot_mask_an_error(self):
        self.right["records"]["plain3"]["events"] = self.left["records"]["injected3"]["events"]
        result = self.compare()
        self.assertEqual(result["disagreements"]["plain3"]["index"], 592)
        self.assertEqual(result["observations"]["repeat"]["differences"]["plain3"],
                         dict(index=592, expected=trace.FAULT, observed=trace.WRONG))
        self.left["records"]["plain3"] = self.right["records"]["plain3"]
        result = self.compare()
        self.assertFalse(result["disagreements"])
        self.assertEqual(result["gaps"], ["first_oracle_mismatch", "repeat_oracle_mismatch"])

    def test_preserve_truncated_missing_and_extra_calls(self):
        row = self.right["records"]["early0"]
        raw = row["events"]
        for events, first in ((raw[:-1], 1104), ("", 0), (raw + "unused 9\n", 1105)):
            row["events"] = events
            result = self.compare()
            self.assertEqual(result["disagreements"]["early0"]["index"], first)
            self.assertEqual(result["observations"]["repeat"]["differences"]["early0"]["index"], first)

    def test_epoch_of_experiment_and_negative_controls(self):
        self.right["compiler"] = "9" * 64
        self.right["records"]["plain0"]["image"] = "1" * 64
        self.right["records"]["reduced3"]["events"] = trace.FAULT + "\n"
        self.right["records"]["injected3"]["events"] = self.left["records"]["plain0"]["events"]
        result = self.compare()
        self.assertEqual(result["changed_images"], ["plain0"])
        self.assertEqual(set(result["disagreements"]), {"reduced3", "injected3"})
        self.assertIn("compiler_drift", result["gaps"])

    def test_reject_crossed_scope_and_bad_streams(self):
        for field in self.left["scope"]:
            bad = deepcopy(self.left)
            bad["scope"][field] = True
            with self.subTest(field=field), self.assertRaises(ValueError):
                repeat.inspect(bad)
        for changes in (dict(image="no"), dict(events="a" * 129), dict(events="\0"), dict(events=True)):
            bad = deepcopy(self.left)
            bad["records"]["plain3"].update(changes)
            with self.assertRaises(ValueError):
                repeat.inspect(bad)
        del self.left["records"]["reduced3"]
        with self.assertRaises(ValueError):
            repeat.inspect(self.left)

    def test_cli_with_external_pins_and_unreadable_inputs(self):
        first = self.inputs(self.left, "left", site="1")
        second = self.inputs(self.right)
        cmd = [sys.executable, "-I", "-B", str(ROOT / "tools/trace_repeat.py"), "compare"]
        good = subprocess.run(cmd + first + second, capture_output=True, timeout=30)
        self.assertEqual(good.returncode, 5)
        self.assertEqual(json.loads(good.stdout)["gaps"], [])
        for extra in (second[:1], [second[0], first[1], *second[2:]]):
            bad = subprocess.run(cmd + first + extra, capture_output=True, timeout=30)
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
        for raw in (b'{"k":0,"k":1}\n', b'{}', b"a" * (repeat.LIMIT + 1), b"[" * 10):
            Path(first[0]).write_bytes(raw)
            with self.assertRaises(ValueError):
                repeat.read(first[0], trust.digest(raw))

    def test_restricted_capture_preserves_divergence_and_stops_on_tool_failure(self):
        def fake_build(run, folder, *args):
            row = self.left["records"][folder.name]
            return row["events"].encode(), row["image"]

        self.left["records"]["plain0"]["events"] = ""
        with patch.object(native, "rust_tools", return_value="/compiler"), \
                patch.object(trace, "current_host", return_value=self.left["host"]), \
                patch.object(trace, "conditions", return_value=self.left["compiler"]), \
                patch.object(trace, "native_run", side_effect=fake_build) as run:
            record, changes = repeat.capture(self.left["run"])
            self.assertEqual(record, self.left)
            self.assertEqual(changes["plain0"]["index"], 0)
            self.assertEqual(run.call_count, 6)
            run.side_effect = subprocess.TimeoutExpired("rustc", 1)
            with self.assertRaises(subprocess.TimeoutExpired):
                repeat.capture(self.left["run"])
