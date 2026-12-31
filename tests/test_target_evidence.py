"""Independent target-evidence binding remains diagnostic and fail-closed."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import target_evidence  # noqa: E402


REVISION = "1" * 64
ARTIFACT = "2" * 64
CONTRACT = "3" * 64


def record(target, host, result="ok"):
    return target_evidence.observation(target_id=target, host_id=host, kind="physical",
                                      runtime="linux-test", revision=REVISION, artifact=ARTIFACT,
                                      workload="4" * 64, contract=CONTRACT, result=result)


class TargetEvidence(unittest.TestCase):
    def test_matching_records_require_independent_targets_and_hosts(self):
        result = target_evidence.compare(record("5" * 64, "6" * 64), record("7" * 64, "8" * 64),
                                         revision=REVISION, artifact=ARTIFACT, workload="4" * 64,
                                         contract=CONTRACT)
        self.assertTrue(result["match"])
        self.assertTrue(result["diagnostic_only"])
        self.assertEqual(result["qualification"], "INCONCLUSIVE")
        for same in (("5" * 64, "6" * 64), ("7" * 64, "6" * 64)):
            with self.assertRaisesRegex(ValueError, "identities are not independent"):
                target_evidence.compare(record("5" * 64, "6" * 64), record(*same),
                                        revision=REVISION, artifact=ARTIFACT, workload="4" * 64,
                                        contract=CONTRACT)

    def test_changed_pins_and_result_are_visible(self):
        result = target_evidence.compare(record("5" * 64, "6" * 64), record("7" * 64, "8" * 64, "fault"),
                                         revision=REVISION, artifact=ARTIFACT, workload="4" * 64,
                                         contract=CONTRACT)
        self.assertFalse(result["match"])
        self.assertIn({"field": "result", "first": target_evidence.digest(b"ok"),
                       "second": target_evidence.digest(b"fault")}, result["gaps"])
        with self.assertRaisesRegex(ValueError, "invalid revision identity"):
            target_evidence.compare(record("5" * 64, "6" * 64), record("7" * 64, "8" * 64),
                                    revision="main", artifact=ARTIFACT, workload="4" * 64,
                                    contract=CONTRACT)
        changed = dict(record("7" * 64, "8" * 64), revision="9" * 64)
        result = target_evidence.compare(record("5" * 64, "6" * 64), changed,
                                         revision=REVISION, artifact=ARTIFACT, workload="4" * 64,
                                         contract=CONTRACT)
        self.assertIn({"side": "second", "field": "revision"}, result["gaps"])

    def test_cli_binds_real_repository_workload_and_rejects_bad_record(self):
        workload = ROOT / "lean" / "F6.lean"
        if not workload.is_file():
            self.skipTest("repository fixture unavailable in local scheduled checkout")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            left, right = root / "left.json", root / "right.json"
            left.write_bytes(target_evidence.canonical(record("5" * 64, "6" * 64)))
            right.write_bytes(target_evidence.canonical(record("7" * 64, "8" * 64)))
            command = [sys.executable, "-I", "-B", str(ROOT / "tools/target_evidence.py"), str(left), str(right),
                       "--revision", REVISION, "--artifact", ARTIFACT, "--workload-file", str(workload),
                       "--contract", CONTRACT]
            run = subprocess.run(command, capture_output=True, timeout=15)
            self.assertEqual(run.returncode, 5)
            self.assertIn(b'"qualification":"INCONCLUSIVE"', run.stdout)
            right.write_bytes(b"{}\n")
            bad = subprocess.run(command, capture_output=True, timeout=15)
            self.assertEqual((bad.returncode, bad.stdout), (1, b""))


if __name__ == "__main__":
    unittest.main()
