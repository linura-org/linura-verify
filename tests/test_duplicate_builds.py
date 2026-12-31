"""Adversarial tests for paired fresh-run measurements."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import benchmark, duplicate_builds, native, real_workload  # noqa: E402


def sample(host):
    suite = {"diagnostic_build": "compiled"} if "suite_workers" in host else {}
    return {
        "format": benchmark.FORMAT,
        "run": 1,
        "environment": deepcopy(host),
        "max_process_rss_kib": 100,
        "measurements": [
            {"phase": "suite", "details": suite, "outcome": "completed", "cpu_ns": 100, "wall_ns": 200},
            {"phase": "r0.cold", "details": {"packet": "p"}, "outcome": "completed",
             "cpu_ns": 30, "wall_ns": 40},
        ],
    }


class LiveInventory(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "linux", "I1 host measurements require Linux")
    def test_partial_samples_fail_the_real_gate_even_when_their_environments_match(self):
        record = sample(benchmark.environment(native.lean_pin(), native.rust_pin()))
        second = dict(record, run=2)
        with self.assertRaisesRegex(ValueError, "missing baseline"):
            duplicate_builds.pair(record, second)
        with TemporaryDirectory() as tmp:
            files = [Path(tmp).resolve() / name for name in ("first.json", "second.json")]
            for path, data in zip(files, (record, second), strict=True):
                path.write_text(json.dumps(data))
            result = subprocess.run([sys.executable, "-I", "-B", duplicate_builds.__file__, *files],
                                    capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn(str(files[0]).encode(), result.stderr)


class DuplicateBuilds(unittest.TestCase):
    def setUp(self):
        # Isolate pairing and arithmetic from unrelated native fixtures. Keep
        # I1's real repetition, duration and ordered scope checks throughout.
        self.host = dict(workspace="fresh", parallel_runs=1, workload="test-workload", available_cpus=4,
                         kernel="test", python="3.12", arch="x86_64", physical_pages=100, page_size=4096,
                         lean="lean", lean_archive="archive", rust="rust", os_cache="uncontrolled",
                         archive="cache_required")
        self.base = sample(self.host)
        self.other = deepcopy(self.base)
        self.other["run"] = 2
        for context in (patch.object(benchmark, "environment", return_value=self.host),
                        patch.object(benchmark, "workload", return_value=self.host["workload"])):
            context.start()
            self.addCleanup(context.stop)
        gate = patch.object(real_workload, "summarize")
        self.validate = gate.start()
        self.addCleanup(gate.stop)

    def test_pairs_actual_measurements_and_reports_deltas(self):
        self.other["max_process_rss_kib"] = 110
        self.other["measurements"][1].update(cpu_ns=35, wall_ns=25)
        result = duplicate_builds.pair(self.base, self.other)
        self.assertEqual([call.args[0] for call in self.validate.call_args_list], [self.base, self.other])
        self.assertEqual(result["phases"]["r0.cold"]["cpu_delta_ns"], 5)
        self.assertEqual(result["phases"]["r0.cold"]["wall_delta_ns"], -15)
        self.assertEqual(result["resources"]["peak_rss_delta_kib"], 10)
        self.assertEqual(result["runs"], [1, 2])
        self.assertEqual(len(set(result["sample_sha256"])), 2)
        self.assertFalse(result["independence_claim"])
        self.assertFalse(result["qualification_claim"])

    def test_rejects_scope_environment_and_incomplete_runs(self):
        for change in (dict(details={"packet": "other"}), dict(details={"packet": True}),
                       dict(outcome="timeout"), dict(phase="other"), dict(phase="suite"),
                       dict(extra=False), dict(details=None)):
            changed = deepcopy(self.other)
            changed["measurements"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                duplicate_builds.pair(self.base, changed)
        self.other["environment"]["physical_pages"] += 1
        with self.assertRaisesRegex(ValueError, "environment changed"):
            duplicate_builds.pair(self.base, self.other)

    def test_missing_reordered_or_differently_typed_work_fails(self):
        self.base["measurements"].append(dict(self.base["measurements"][1], phase="m0.cold"))
        self.base["measurements"][1]["details"]["count"] = 1
        for change in ("missing", "reordered", "boolean"):
            other = deepcopy(self.base)
            other["run"] = 2
            rows = other["measurements"]
            if change == "missing":
                rows.pop()
            elif change == "reordered":
                rows[1], rows[2] = rows[2], rows[1]
            else:
                rows[1]["details"]["count"] = True
            with self.subTest(change=change), self.assertRaises(ValueError):
                duplicate_builds.pair(self.base, other)
        self.validate.assert_not_called()

    def test_rejects_environment_drift_phase_drift_and_bad_resources(self):
        for change in (dict(workload="other"), dict(workspace="stale"), dict(lean_archive="other"),
                       dict(rust="other"), dict(lean="other"), dict(unknown="field"), dict(kernel=""),
                       dict(parallel_runs=2), dict(parallel_runs=True), dict(available_cpus=False)):
            wrong = sample(self.host | change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                duplicate_builds.pair(wrong, dict(wrong, run=2))
        for value in (True, -1, 2**63, 1.0, None):
            for key in ("cpu_ns", "wall_ns"):
                for index in (0, 1):
                    changed = deepcopy(self.other)
                    changed["measurements"][index][key] = value
                    with self.assertRaises(ValueError):
                        duplicate_builds.pair(self.base, changed)
        for change in (dict(run=True), dict(run=0), dict(run=101), dict(extra=1),
                       dict(max_process_rss_kib=True), dict(max_process_rss_kib=0), dict(max_process_rss_kib=2**63)):
            with self.assertRaises(ValueError):
                duplicate_builds.pair(self.base, self.other | change)
        for key in ("cpu_ns", "wall_ns"):
            changed = deepcopy(self.other)
            changed["measurements"][1][key] = changed["measurements"][0][key] + 1
            with self.assertRaisesRegex(ValueError, "duration"):
                duplicate_builds.pair(self.base, changed)

    def test_one_run_can_have_multiple_workers_but_cannot_restore_objects(self):
        self.host.update(suite_workers=3, object_cache_enabled=True)
        for mode in ("individual", "compiled", "restored", "other", None):
            record = sample(self.host)
            record["measurements"][0]["details"] = {} if mode is None else dict(diagnostic_build=mode)
            with self.subTest(mode=mode):
                if mode in ("individual", "compiled"):
                    duplicate_builds.pair(record, dict(record, run=2))
                else:
                    with self.assertRaises(ValueError):
                        duplicate_builds.pair(record, dict(record, run=2))
        for change in (dict(suite_workers=True), dict(suite_workers=0), dict(suite_workers=4),
                       dict(suite_workers=3, available_cpus=2), dict(object_cache_enabled=1)):
            wrong = sample(self.host | change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                duplicate_builds.pair(wrong, dict(wrong, run=2))
        with self.assertRaises(ValueError):
            duplicate_builds.pair(self.base, self.other)

    def test_second_run_error_and_changed_checkout_block_comparison(self):
        with patch.object(real_workload, "summarize", side_effect=[None, KeyError("missing")]), \
                self.assertRaisesRegex(ValueError, "malformed"):
            duplicate_builds.pair(self.base, self.other)
        with patch.object(benchmark, "workload", return_value="changed"), \
                self.assertRaisesRegex(ValueError, "checkout changed"):
            duplicate_builds.pair(self.base, self.other)

    def test_cli_reads_two_real_json_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            first, second = root / "first.json", root / "second.json"
            first.write_text(json.dumps(self.base))
            second.write_text(json.dumps(self.other))
            out = StringIO()
            with redirect_stdout(out):
                result = duplicate_builds.main([str(first), str(second)])
            self.assertEqual(result["format"], duplicate_builds.FORMAT)
            self.assertEqual(json.loads(out.getvalue().removeprefix("duplicate-builds ")), result)
            self.assertNotIn(str(first), out.getvalue())
            second.write_text(json.dumps(self.base, indent=2))
            with self.assertRaisesRegex(ValueError, "repeated sample"):
                duplicate_builds.main([first, second])
            with self.assertRaisesRegex(ValueError, "labels"):
                duplicate_builds.pair(self.base, self.other, first_label="second")

    def test_cli_rejects_unbounded_ambiguous_or_malformed_files(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve() / "sample"
            raw = json.dumps(self.base).encode()
            for data in (raw[:-1] + b', "run": 2}', raw.replace(b'"cpu_ns":', b'"cpu_ns": 1, "cpu_ns":', 1),
                         raw.replace(b'"run": 1', b'"run": 1.0'), raw + b" " * real_workload.MAX_SAMPLE,
                         b"[" * 33 + b"]" * 33, b'{"a":NaN}', b"\xff"):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    real_workload.read_sample(path)

    @unittest.skipUnless(os.name == "posix", "requires links and FIFOs")
    def test_input_must_be_a_regular_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "sample"
            (root / "source").write_bytes(b"{}")
            path.symlink_to(root / "source")
            with self.assertRaisesRegex(ValueError, "regular"):
                real_workload.read_sample(path)
            path.unlink()
            os.mkfifo(path)
            with self.assertRaisesRegex(ValueError, "regular"):
                real_workload.read_sample(path)


if __name__ == "__main__":
    unittest.main()
